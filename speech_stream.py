"""Streaming speech: Wisp starts talking while the voice is still being made, instead of waiting for whole
audio files. Also smooths the joins between sentences so it sounds like one person talking, not a string of
clips: the silence each clip starts and ends with is trimmed and replaced with natural, short pauses.

Pieces:
  TextStream     - text arriving bit by bit (Claude's spoken line, sentence by sentence as it's written)
  Mp3Decoder     - mp3 bytes as they download -> audio samples
  AIVoiceStream  - Wisp's "AI" voice effect, one block at a time (same sound as voice.ai_voice_effect)
  Joiner         - trims each sentence's silence and adds natural pauses between them
  PcmPlayer      - plays samples as they arrive (sounddevice)
  speakable()    - tidies text for the ear ("e.g." -> "for example", no markdown, no links)
"""
import queue
import re
import threading
import time

import numpy as np

# pauses between pieces, in seconds (people pause briefly at commas, a little longer between sentences)
PAUSE_SENTENCE = 0.20
PAUSE_CLAUSE = 0.09
EDGE_KEEP = 0.035          # silence kept at the start/end of each clip, so words aren't clipped
SILENCE = 0.006            # below this level counts as silence


# ---------------------------------------------------------------- text
class TextStream:
    """Text that arrives in pieces. Iterate over it to get each piece as it comes; ends after close()."""

    def __init__(self, first=None):
        self._q = queue.Queue()
        self.text = ""
        self.closed = False
        if first:
            self.add(first)

    def add(self, piece):
        piece = (piece or "").strip()
        if piece and not self.closed:
            self.text = (self.text + " " + piece).strip()
            self._q.put(piece)

    def close(self):
        if not self.closed:
            self.closed = True
            self._q.put(None)

    def __iter__(self):
        waited = 0.0
        while True:
            try:
                piece = self._q.get(timeout=0.25)
            except queue.Empty:
                waited += 0.25
                if waited > 60:
                    return
                continue
            waited = 0.0
            if piece is None:
                return
            yield piece


_REPLACE = [
    (r"\be\.g\.,?", "for example"), (r"\bi\.e\.,?", "that is"), (r"\betc\.", "and so on"),
    (r"\bvs\.?\s", "versus "), (r"\bapprox\.\s", "about "), (r"\bw/\s", "with "),
    (r"\s&\s", " and "), (r"\s->\s", " to "), (r"\s→\s", " to "), (r"(\d)\s?°C\b", r"\1 degrees"),
    (r"(\d)\s?°F\b", r"\1 degrees"), (r"(\d)\s?°", r"\1 degrees"),
]


def speakable(text):
    """Tidy text for the ear: no markdown, links or emoji, and common abbreviations said in full."""
    t = text or ""
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)                 # [label](link) -> label
    t = re.sub(r"(?:https?://|www\.)[^\s,;)]+", "the link", t)
    t = re.sub(r"[*_`#>|~]+", "", t)
    t = re.sub("[\U0001F300-\U0001FAFF☀-➿️‍]", "", t)
    for pattern, repl in _REPLACE:
        t = re.sub(pattern, repl, t, flags=re.IGNORECASE)
    t = re.sub(r"\s*\n+\s*", ". ", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def split_ready(text, first=False):
    """Split text that's still being written into (pieces ready to speak, rest still growing).
    A piece is a finished sentence; the very first piece may also end at a comma once it's long enough,
    so Wisp can start talking sooner."""
    pieces = []
    while True:
        m = re.search(r"[.!?…](?=[\s\"'”’)])|[。！？]", text)
        if m:
            end = m.end()
            # don't split "Mr. Smith", "3.5", "e.g."
            before = text[:m.start()].split()[-1:] if m.group() == "." else []
            if before and (before[0].lower() in ("mr", "mrs", "ms", "dr", "st", "e.g", "i.e", "vs", "approx")
                           or len(before[0]) == 1):
                m2 = re.search(r"[.!?…](?=[\s\"'”’)])|[。！？]", text[end:])
                if not m2:
                    break
                end += m2.end()
            piece, text = text[:end].strip(), text[end:].lstrip()
            if piece:
                pieces.append(piece)
            continue
        if first and not pieces and len(text) >= 40:
            c = re.search(r"^(.{25,90}?[,;:，；])\s", text)
            if c:
                pieces.append(c.group(1).strip())
                text = text[c.end():]
        break
    return pieces, text


# ---------------------------------------------------------------- audio in
class Mp3Decoder:
    """Feed mp3 bytes as they arrive; get mono float32 samples back."""

    def __init__(self):
        import av
        self._codec = av.CodecContext.create("mp3", "r")
        self.rate = None

    def feed(self, data):
        out = []
        for packet in self._codec.parse(data):
            out += self._frames(packet)
        return np.concatenate(out) if out else np.zeros(0, np.float32)

    def flush(self):
        try:
            out = self._frames(None)
        except Exception:
            out = []
        return np.concatenate(out) if out else np.zeros(0, np.float32)

    def _frames(self, packet):
        out = []
        for frame in self._codec.decode(packet):
            a = frame.to_ndarray()
            self.rate = frame.sample_rate or self.rate
            if a.dtype.kind == "i":
                a = a.astype(np.float32) / 32768.0
            a = a.astype(np.float32)
            if a.ndim > 1:
                # planar: (channels, n); packed: (1, n * channels)
                channels = len(frame.layout.channels) if frame.layout else 1
                a = a.mean(axis=0) if a.shape[0] > 1 else a.reshape(-1)
                if a.shape[0] > 1 and channels > 1 and frame.format.is_packed:
                    a = a.reshape(-1, channels).mean(axis=1)
            out.append(a.reshape(-1))
        return out


def resample(x, src, dst):
    if src == dst or not len(x):
        return x
    n = max(1, int(round(len(x) * dst / src)))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


# ---------------------------------------------------------------- the AI effect, streamed
class AIVoiceStream:
    """voice.ai_voice_effect, a block at a time (keeps the last bit of sound between blocks).
    Instead of scaling the whole clip to a peak (impossible when streaming) it uses a fixed gain and a gentle
    limiter, which sounds the same on the neural voices."""

    TAPS = ((0.0048, 0.22), (0.017, 0.13), (0.029, 0.10), (0.043, 0.075), (0.061, 0.055), (0.083, 0.04))

    def __init__(self, sr, gain=0.68):
        self.sr, self.gain = sr, gain
        self.hp_n = max(1, int(sr / 110))
        self.delays = [(int(sr * s), g) for s, g in self.TAPS]
        self.hist = max(d for d, _ in self.delays) + self.hp_n + 1
        self.x_prev = np.zeros(self.hist, np.float32)       # raw input history (for the high-pass)
        self.h_prev = np.zeros(self.hist, np.float32)       # high-passed history (for the echoes)
        self.fd = int(sr * 0.047)
        self.y_prev = np.zeros(self.fd, np.float32)          # dry+echo output history (feedback comb)
        self.fb_prev = np.zeros(self.fd, np.float32)

    def process(self, x):
        x = np.asarray(x, np.float32)
        if not len(x):
            return x
        n = self.hp_n
        full = np.concatenate([self.x_prev, x])
        csum = np.cumsum(np.concatenate([[0.0], full.astype(np.float64)]))
        start = len(self.x_prev)
        idx = np.arange(start, start + len(x))
        avg = (csum[idx + 1] - csum[idx + 1 - n]) / n
        h = (x - avg).astype(np.float32)
        hfull = np.concatenate([self.h_prev, h])
        y = h.copy()
        for d, g in self.delays:
            y += hfull[len(self.h_prev) - d: len(self.h_prev) - d + len(h)] * g
        # feedback comb, block by block of the comb's own delay
        ys = np.concatenate([self.y_prev, y])
        fbs = np.concatenate([self.fb_prev, np.zeros(len(y), np.float32)])
        d = self.fd
        for s in range(d, len(ys), d):
            e = min(s + d, len(ys))
            fbs[s:e] = ys[s - d:e - d] * 0.05 + fbs[s - d:e - d] * 0.45
        out = y + fbs[d:]
        self.x_prev = full[-self.hist:]
        self.h_prev = hfull[-self.hist:]
        self.y_prev = ys[-d:]
        self.fb_prev = fbs[-d:]
        return np.tanh(out * self.gain * 1.25).astype(np.float32) * 0.8

    def tail(self, seconds=0.25):
        return self.process(np.zeros(int(self.sr * seconds), np.float32))


# ---------------------------------------------------------------- joining clips naturally
class Joiner:
    """Takes each clip's samples as they decode; drops the silence at its start, holds back the end until the
    clip is finished (so trailing silence can be trimmed), then adds a natural pause."""

    def __init__(self, sr, out):
        self.sr, self.out = sr, out          # out(samples)
        self.keep = int(sr * EDGE_KEEP)
        self._started = False
        self._held = np.zeros(0, np.float32)
        self._first_clip = True

    def begin_clip(self):
        self._started = False
        self._held = np.zeros(0, np.float32)

    def feed(self, x):
        if not len(x):
            return
        if not self._started:
            loud = np.flatnonzero(np.abs(x) > SILENCE)
            if not len(loud):
                self._lead = getattr(self, "_lead", np.zeros(0, np.float32))
                self._lead = np.concatenate([self._lead, x])[-self.keep:]
                return
            lead = np.concatenate([getattr(self, "_lead", np.zeros(0, np.float32)), x[:loud[0]]])[-self.keep:]
            x = np.concatenate([lead, x[loud[0]:]])
            self._lead = np.zeros(0, np.float32)
            self._started = True
        # pass speech straight through; only hold back the quiet stretch after the last sound
        # (it may be the clip's trailing silence, which gets trimmed)
        loud = np.flatnonzero(np.abs(x) > SILENCE)
        if len(loud):
            self.out(np.concatenate([self._held, x[: loud[-1] + 1]]))
            self._held = x[loud[-1] + 1:]
        else:
            self._held = np.concatenate([self._held, x])

    def end_clip(self, pause):
        if len(self._held):
            self.out(self._held[: self.keep])     # a breath of the clip's own ending
        self._held = np.zeros(0, np.float32)
        self._lead = np.zeros(0, np.float32)
        self._started = False
        if pause > 0:
            self.out(np.zeros(int(self.sr * pause), np.float32))


def pause_after(piece):
    p = piece.rstrip()
    if p.endswith((",", ";", ":", "，", "；", "：", "—", "-")):
        return PAUSE_CLAUSE
    return PAUSE_SENTENCE


# ---------------------------------------------------------------- audio out
class PcmPlayer:
    """Plays mono float32 samples as they're written. Starts as soon as there's a little audio buffered."""

    PREBUFFER = 0.12     # seconds of audio buffered before starting, so it doesn't stutter

    def __init__(self, sr):
        import sounddevice as sd
        self.sr = sr
        self._buf = np.zeros(0, np.float32)
        self._lock = threading.Lock()
        self._finished = False
        self._aborted = False
        self._playing = False
        self.started_at = None
        self.on_start = None
        self.level = 0.0
        self._done = threading.Event()
        try:
            self._stream = sd.OutputStream(samplerate=sr, channels=1, dtype="float32", callback=self._callback,
                                           blocksize=int(sr * 0.02), latency="low")
        except Exception:
            # the sound device won't take this sample rate: use its own and convert
            rate = int(sd.query_devices(kind="output")["default_samplerate"])
            self._convert_from, self.sr = sr, rate
            self._stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", callback=self._callback,
                                           blocksize=int(rate * 0.02), latency="low")
        self._stream.start()

    def write(self, x):
        if self._aborted or not len(x):
            return
        if getattr(self, "_convert_from", None):
            x = resample(x, self._convert_from, self.sr)
        with self._lock:
            self._buf = np.concatenate([self._buf, x])

    def buffered(self):
        with self._lock:
            return len(self._buf) / self.sr

    def finish(self):
        self._finished = True

    def clear(self):
        """Drop everything not yet played (someone cut in), but keep the speaker open for what comes next."""
        with self._lock:
            self._buf = np.zeros(0, np.float32)

    def _callback(self, outdata, frames, _time, _status):
        with self._lock:
            if not self._playing:
                if self._finished or len(self._buf) >= self.sr * self.PREBUFFER:
                    self._playing = True
                else:
                    outdata.fill(0)
                    return
            n = min(frames, len(self._buf))
            outdata[:n, 0] = self._buf[:n]
            outdata[n:, 0] = 0
            self._buf = self._buf[n:]
            self.level = float(np.abs(outdata[:, 0]).mean()) if n else 0.0
            if n and self.started_at is None:
                self.started_at = time.time()
                if self.on_start:
                    threading.Thread(target=self.on_start, daemon=True).start()
            if self._finished and not len(self._buf):
                self._done.set()

    def wait(self, should_stop):
        """Wait until everything written has played (True), or should_stop() (False)."""
        while not self._done.wait(0.03):
            if should_stop():
                self.abort()
                return False
        time.sleep(0.05)   # let the last block leave the speakers
        self.close()
        return True

    def abort(self):
        self._aborted = True
        with self._lock:
            self._buf = np.zeros(0, np.float32)
        self._done.set()
        self.close()

    def close(self):
        try:
            self._stream.abort() if self._aborted else self._stream.stop()
            self._stream.close()
        except Exception:
            pass


def available():
    """Can this computer stream speech? (needs PyAV and a working sound output)"""
    try:
        import av  # noqa: F401
        import sounddevice as sd
        sd.query_devices(kind="output")
        return True
    except Exception:
        return False
