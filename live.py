"""Live mode: talk to Wisp like a phone call, using Gemini Live (speech in, speech out, over one connection).

Classic mode records what you say, turns it into text, asks Claude, then reads the answer out. Live mode
streams your voice to Gemini Live and streams its voice straight back, so it answers in about a second and
you can cut in whenever you like.

Gemini does the talking. Real work - anything on your computer, files, apps, timers, the phone, deeper
research - is handed to Claude Code (the same brain as Classic) in the background, and Gemini tells you the
result when it's ready, without the call going quiet.

Needs a Gemini API key (free from Google AI Studio). Built on the public Gemini Live WebSocket API with no
extra libraries: a small WebSocket client is included below.
"""
import base64
import json
import os
import queue
import re
import secrets
import socket
import ssl
import struct
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import i18n

ROOT = Path(__file__).resolve().parent
URL = ("wss://generativelanguage.googleapis.com/ws/"
       "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")
DEFAULT_MODEL = "gemini-3.8-live"
IN_RATE, OUT_RATE = 16000, 24000
CHUNK = 1600                        # 100 ms of mic audio per message
L = lambda en, zh: zh if i18n.is_zh() else en

VOICES = [("Charon", "Charon - calm, deep (butler)"), ("Orus", "Orus - firm, steady"),
          ("Puck", "Puck - upbeat, friendly"), ("Fenrir", "Fenrir - lively"),
          ("Kore", "Kore - clear, warm"), ("Aoede", "Aoede - bright"), ("Leda", "Leda - youthful"),
          ("Zephyr", "Zephyr - light, airy")]


class LiveError(Exception):
    pass


# ====================================================================== a small WebSocket client
class WebSocket:
    """Just enough of RFC 6455 for one client connection: text/binary messages, ping/pong, close."""

    def __init__(self, url, timeout=15):
        u = urlparse(url)
        secure = u.scheme == "wss"
        host, port = u.hostname, u.port or (443 if secure else 80)
        path = (u.path or "/") + ("?" + u.query if u.query else "")
        sock = self._open(host, port, timeout)
        if secure:
            ctx = ssl.create_default_context()
            try:
                import certifi
                ctx.load_verify_locations(certifi.where())
            except Exception:
                pass
            sock = ctx.wrap_socket(sock, server_hostname=host)
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                      f"User-Agent: Wisp\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            part = sock.recv(4096)
            if not part:
                raise LiveError("The connection closed during setup.")
            head += part
        head, self._buf = head.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0].decode("latin-1")
        if " 101 " not in status + " ":
            body = self._buf
            try:
                sock.settimeout(3)
                while len(body) < 4000:
                    more = sock.recv(4096)
                    if not more:
                        break
                    body += more
            except OSError:
                pass
            raise LiveError(_http_error(status, body.decode("utf-8", "replace")))
        sock.settimeout(None)
        self.sock = sock
        self._send_lock = threading.Lock()
        self.closed = False
        self.close_reason = ""

    @staticmethod
    def _open(host, port, timeout):
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        skip = [x.strip().lstrip(".") for x in (os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or "").split(",")
                if x.strip()]
        local = host in ("localhost", "127.0.0.1", "::1")
        if not proxy or local or "*" in skip or any(host == d or host.endswith("." + d) for d in skip):
            return socket.create_connection((host, port), timeout=timeout)
        p = urlparse(proxy if "://" in proxy else "http://" + proxy)
        sock = socket.create_connection((p.hostname, p.port or 8080), timeout=timeout)
        sock.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
        reply = b""
        while b"\r\n\r\n" not in reply:
            part = sock.recv(4096)
            if not part:
                break
            reply += part
        if b" 200" not in reply.split(b"\r\n", 1)[0]:
            raise LiveError("Your network's proxy refused the connection.")
        return sock

    def send(self, text):
        self._frame(0x1, text.encode("utf-8"))

    def _frame(self, opcode, payload):
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = secrets.token_bytes(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload)) if n < 2048 else _mask_fast(payload, mask)
        with self._send_lock:
            if self.closed:
                raise LiveError("The call has ended.")
            self.sock.sendall(head + mask + masked)

    def _read(self, n):
        while len(self._buf) < n:
            part = self.sock.recv(65536)
            if not part:
                raise ConnectionError("connection closed")
            self._buf += part
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def recv(self):
        """The next whole message (str), or None when the connection closes."""
        parts, kind = [], None
        while True:
            try:
                b1, b2 = self._read(2)
                n = b2 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", self._read(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self._read(8))[0]
                mask = self._read(4) if b2 & 0x80 else None
                data = self._read(n)
            except (ConnectionError, OSError, ValueError):
                self.closed = True
                return None
            if mask:
                data = _mask_fast(data, mask)
            op = b1 & 0x0F
            if op == 0x8:  # close
                code = struct.unpack(">H", data[:2])[0] if len(data) >= 2 else 1000
                self.close_reason = f"{code} {data[2:].decode('utf-8', 'replace')}".strip()
                try:
                    self._frame(0x8, data[:2])
                except Exception:
                    pass
                self.closed = True
                return None
            if op == 0x9:
                try:
                    self._frame(0xA, data)
                except Exception:
                    pass
                continue
            if op == 0xA:
                continue
            if op in (0x1, 0x2):
                kind, parts = op, [data]
            elif op == 0x0:
                parts.append(data)
            if b1 & 0x80 and kind is not None:
                return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        if not self.closed:
            try:
                self._frame(0x8, struct.pack(">H", 1000))
            except Exception:
                pass
        self.closed = True
        try:
            self.sock.close()
        except OSError:
            pass


def _mask_fast(data, mask):
    import numpy as np
    a = np.frombuffer(data, dtype=np.uint8)
    m = np.resize(np.frombuffer(mask, dtype=np.uint8), len(a))
    return (a ^ m).tobytes()


def _http_error(status, body):
    msg = ""
    try:
        msg = json.loads(body).get("error", {}).get("message", "")
    except Exception:
        msg = re.sub(r"\s+", " ", body)[:200]
    if " 400 " in status + " " and "API key" in (msg or body):
        return L("Google rejected the Gemini API key.", "Google 拒绝了这个 Gemini API 密钥。")
    if " 403 " in status + " ":
        return L("Google refused the Gemini API key (it may be wrong, or the Live API isn't enabled for it).",
                 "Google 拒绝了 Gemini API 密钥（可能有误，或未启用 Live API）。")
    if " 429 " in status + " ":
        return L("Gemini's free limit is used up for now. Try again later.", "Gemini 免费额度暂时用完了，请稍后再试。")
    return f"{status} {msg}".strip()


# ====================================================================== the call
class LiveCall:
    """One Gemini Live call. Create, start(), and it runs until it hangs up (idle, "goodbye", Stop)."""

    def __init__(self, assistant, api_key, cfg, on_end=None):
        self.a, self.key, self.cfg = assistant, api_key, cfg
        self.on_end = on_end
        self.model = cfg.get("live_model") or DEFAULT_MODEL
        self.voice = cfg.get("live_voice") or "Charon"
        self.idle_limit = float(cfg.get("live_idle_seconds", 25))
        self.headphones = bool(cfg.get("headphones_mode"))
        self.ws = None
        self.active = False
        self.ended = False
        self.handle = None              # session resumption handle
        self.player = None
        self.mic = None
        self._sendq = queue.Queue()
        self._last_activity = time.time()
        self._last_model_audio = 0.0
        self._echo = 0.0                # how loud Wisp's own voice is at the mic (speakers)
        self._user_text = ""
        self._model_text = ""
        self._tasks = 0                 # Claude jobs still running
        self._speaking = False
        self._heard_user = False

    # ----- lifecycle -----
    def start(self):
        self.active = True
        threading.Thread(target=self._run, daemon=True, name="wisp-live").start()

    def stop(self, reason=""):
        if self.ended:
            return
        self.ended = True
        self.active = False
        if self.mic is not None:
            try:
                self.mic.stop()
                self.mic.close()
            except Exception:
                pass
        if self.player is not None:
            self.player.abort()
        if self.ws is not None:
            self.ws.close()
        self.a.emit("status", "thinking" if self._tasks else "ready")
        if reason:
            print(f"(live call ended: {reason})")
        if self.on_end:
            self.on_end(self)

    def _run(self):
        try:
            self._connect()
        except Exception as exc:
            self.a.emit("error", L(f"Live mode couldn't start: {exc}", f"实时模式无法启动：{exc}"))
            self.stop("couldn't connect")
            return
        try:
            self._open_audio()
        except Exception as exc:
            self.a.emit("error", L(f"Live mode couldn't use the microphone or speakers: {exc}",
                                   f"实时模式无法使用麦克风或扬声器：{exc}"))
            self.stop("no audio")
            return
        self.a.emit("status", "listening")
        threading.Thread(target=self._sender, daemon=True, name="wisp-live-send").start()
        while self.active:
            msg = self.ws.recv()
            if msg is None:
                if self.active and self.handle:          # dropped mid-call: pick up where we left off
                    try:
                        print("(live: reconnecting)")
                        self._connect()
                        continue
                    except Exception as exc:
                        print(f"(live: reconnect failed: {exc})")
                if self.active:
                    reason = self.ws.close_reason
                    self.a.emit("error", L("The Live call dropped" + (f" ({reason})" if reason else "") + ".",
                                           "实时通话断开了" + (f"（{reason}）" if reason else "") + "。"))
                self.stop("connection closed")
                return
            try:
                self._handle(json.loads(msg))
            except Exception as exc:
                print(f"(live: couldn't handle a message: {exc!r})")

    def _connect(self):
        ws = WebSocket(f"{URL}?key={self.key}" if "://" not in self.key else self.key)
        setup = {
            "model": self.model if self.model.startswith("models/") else "models/" + self.model,
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.voice}}},
            },
            "systemInstruction": {"parts": [{"text": self._instructions()}]},
            "tools": [{"functionDeclarations": TOOLS}],
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
            "contextWindowCompression": {"slidingWindow": {}},
            "sessionResumption": {"handle": self.handle} if self.handle else {},
        }
        ws.send(json.dumps({"setup": setup}))
        deadline = time.time() + 15
        while time.time() < deadline:
            msg = ws.recv()
            if msg is None:
                raise LiveError(_close_reason(ws.close_reason))
            data = json.loads(msg)
            if "setupComplete" in data:
                self.ws = ws
                return
        raise LiveError(L("Gemini didn't answer.", "Gemini 没有响应。"))

    # ----- audio -----
    def _open_audio(self):
        import numpy as np
        import sounddevice as sd

        from speech_stream import PcmPlayer
        if self.player is None:
            self.player = PcmPlayer(OUT_RATE)
            self.player.PREBUFFER = 0.06

        def on_mic(data, *_):
            if not self.active:
                return
            pcm = data[:, 0] if data.ndim > 1 else data
            level = float(np.sqrt(np.mean((pcm.astype(np.float32) / 32768.0) ** 2)))
            if not self._let_through(level):
                pcm = np.zeros_like(pcm)       # Wisp's own voice from the speakers: don't send it
            self._sendq.put(("audio", pcm.astype("<i2").tobytes()))
        self.mic = sd.InputStream(samplerate=IN_RATE, channels=1, dtype="int16", blocksize=CHUNK, callback=on_mic)
        self.mic.start()

    def _let_through(self, level):
        """Echo control for speakers: while Wisp is talking, only louder-than-its-own-echo speech gets through
        (that's you cutting in). With headphones there's no echo, so everything goes."""
        talking = self.player is not None and (self.player.buffered() > 0.05 or time.time() - self._last_model_audio < 0.35)
        if self.headphones or not talking:
            return True
        # learn how loud the echo is (it's the quieter, steady part while Wisp talks)
        self._echo = level if self._echo == 0 else (self._echo * 0.95 + level * 0.05 if level < self._echo * 2.5
                                                    else self._echo)
        cut_in = max(float(self.cfg.get("live_cut_in", 0.04)), self._echo * float(self.cfg.get("live_echo_margin", 3.0)))
        return level > cut_in

    def _sender(self):
        """Sends mic audio, keeps the on-screen state right, and hangs up when the call goes quiet."""
        while self.active:
            try:
                kind, payload = self._sendq.get(timeout=0.1)
                if kind == "audio":
                    self._send({"realtimeInput": {"audio": {"data": base64.b64encode(payload).decode(),
                                                            "mimeType": f"audio/pcm;rate={IN_RATE}"}}})
                elif kind == "json":
                    self._send(payload)
            except queue.Empty:
                pass
            except Exception as exc:
                if self.active:
                    print(f"(live: send failed: {exc})")
                    time.sleep(0.2)
            speaking = self.player is not None and self.player.buffered() > 0.02
            if speaking != self._speaking:
                self._speaking = speaking
                self.a.emit("status", "speaking" if speaking else ("thinking" if self._tasks else "listening"))
            if speaking or self._tasks:
                self._last_activity = time.time()
            elif time.time() - self._last_activity > self.idle_limit:
                self.stop("quiet for a while")

    def _send(self, obj):
        if self.ws is not None and not self.ws.closed:
            self.ws.send(json.dumps(obj))

    # ----- messages from Gemini -----
    def _handle(self, data):
        if "serverContent" in data:
            sc = data["serverContent"]
            if sc.get("interrupted"):
                # you cut in: stop talking straight away
                if self.player is not None:
                    self.player.clear()
                self._flush_caption()
            for part in (sc.get("modelTurn") or {}).get("parts", []):
                blob = part.get("inlineData")
                if blob and blob.get("data"):
                    self._show_user_text()
                    import numpy as np
                    pcm = np.frombuffer(base64.b64decode(blob["data"]), dtype="<i2").astype(np.float32) / 32768.0
                    self.player.write(pcm)
                    self._last_model_audio = time.time()
                    self._last_activity = time.time()
            if sc.get("inputTranscription", {}).get("text"):
                self._user_text += sc["inputTranscription"]["text"]
                self._heard_user = True
                self._last_activity = time.time()
                self.a.emit("hearing", self._user_text.strip())
            if sc.get("outputTranscription", {}).get("text"):
                self._model_text += sc["outputTranscription"]["text"]
            if sc.get("turnComplete") or sc.get("generationComplete"):
                self._show_user_text()
                self._flush_caption()
        elif "toolCall" in data:
            for call in data["toolCall"].get("functionCalls", []):
                threading.Thread(target=self._run_tool, args=(call,), daemon=True).start()
        elif "sessionResumptionUpdate" in data:
            upd = data["sessionResumptionUpdate"]
            if upd.get("resumable") and upd.get("newHandle"):
                self.handle = upd["newHandle"]
        elif "goAway" in data:
            print("(live: Gemini will close this connection soon; it will reconnect)")

    def _show_user_text(self):
        if self._user_text.strip():
            self.a.emit("user", self._user_text.strip())
            self._user_text = ""

    def _flush_caption(self):
        text = re.sub(r"\s+", " ", self._model_text).strip()
        if text:
            self.a.emit("say", text)
            self.a.emit("reply", "")
        self._model_text = ""

    # ----- tools -----
    def _run_tool(self, call):
        name, args, cid = call.get("name"), call.get("args") or {}, call.get("id")
        scheduling = "WHEN_IDLE"
        try:
            if name == "ask_wisp":
                self._tasks += 1
                self.a.emit("status", "thinking")
                try:
                    result = self.a.delegate(str(args.get("task", "")))
                finally:
                    self._tasks -= 1
                    self._last_activity = time.time()
            elif name == "look_at_screen":
                import context
                from PIL import Image
                path = context.take_screenshot(max_width=1280)
                img = Image.open(path).convert("RGB")
                from io import BytesIO
                buf = BytesIO()
                img.save(buf, "JPEG", quality=70)
                self._send({"realtimeInput": {"video": {"data": base64.b64encode(buf.getvalue()).decode(),
                                                        "mimeType": "image/jpeg"}}})
                result = "Screenshot sent as the latest video frame. Describe or use what you see."
            elif name == "show":
                result = self._show(args)
                scheduling = "SILENT"
            elif name == "end_call":
                result = "ok"
                threading.Timer(2.5, lambda: self.stop("said goodbye")).start()
                scheduling = "SILENT"
            else:
                result = f"Unknown tool {name}"
        except Exception as exc:
            result = f"That didn't work: {exc}"
        response = {"id": cid, "name": name, "response": {"result": result[:6000]}}
        if self.cfg.get("live_scheduling", True):
            response["scheduling"] = scheduling
        self._sendq.put(("json", {"toolResponse": {"functionResponses": [response]}}))

    def _show(self, args):
        kind = args.get("kind")
        if kind == "chart":
            try:
                spec = json.loads(args.get("data") or "{}")
            except json.JSONDecodeError as exc:
                return f"The chart data wasn't valid JSON: {exc}"
            self.a.emit("show", {"kind": "chart", "id": f"chart-{time.time():.0f}",
                                 "title": str(spec.get("title") or "Chart"), "spec": spec})
        elif kind == "image":
            self.a.emit("show", {"kind": "image", "id": f"image-{time.time():.0f}", "src": args.get("data", ""),
                                 "title": args.get("title") or "Picture"})
        elif kind == "text":
            self.a.emit("reply", args.get("data", ""))
            self.a.emit("show", {"kind": "chat", "id": "chat"})
        else:
            return "kind must be chart, image or text"
        return "Shown on the user's screen."

    # ----- what Gemini is told -----
    def _instructions(self):
        ws = ROOT / "workspace"

        def read(name, limit):
            try:
                return (ws / name).read_text(encoding="utf-8")[:limit]
            except OSError:
                return ""
        name = self.cfg.get("user_name") or ""
        brain_name = "Codex" if self.cfg.get("brain") == "codex" else "Claude"
        lang = "Simplified Chinese (Mandarin)" if i18n.is_zh() else "English"
        return f"""You are Wisp, a voice assistant that lives on the user's computer{f", talking with {name}" if name else ""}. This is a live voice call.

How to talk:
- Speak {lang}. Keep replies short and natural, like a person on a call: one to three sentences, the answer first.
- No lists, markdown, links or reading out symbols. Say numbers the way people say them.
- If you're interrupted, stop and listen; don't repeat yourself.
- Never start with filler like "Sure!" or "Great question".

Your role: you are the voice. Wisp's main brain ({brain_name}, a more careful thinker) gives the real answers.
- Answer by yourself ONLY for small talk, greetings, thanks, and confirming or clarifying what they asked.
- Everything else goes to ask_wisp: any real question (facts, advice, explanations, maths, opinions, plans,
  writing), and anything that needs the computer - apps, files, the screen, typing, timers and reminders, the
  user's phone, their notes and memory, email or calendar, or research.
- Pass it on with a clear, complete instruction that includes everything relevant from the conversation, then
  say one short natural line ("Let me think about that.", "One sec.", "On it.") and wait. When the result
  comes back, say it in your own natural spoken words - keep its meaning and any numbers exactly, and don't
  add facts of your own.
- If they ask something new while one is still running, pass that on too.

Your tools:
- look_at_screen: when they ask about what's on their screen.
- show: put something on screen when seeing beats hearing - a chart (data: JSON with type bar/line/area/pie/donut/scatter, title, x, series [{{name, values}}], unit), a picture (data: a direct image URL), or text to copy (links, code, addresses, drafts).
- end_call: when the user says goodbye or that's all.

About you and the user:
{read("PERSONALITY.md", 2500)}
{read("MEMORY.md", 4000)}
"""


def _close_reason(reason):
    if not reason:
        return L("Gemini closed the connection.", "Gemini 关闭了连接。")
    if "API key" in reason or "1007" in reason[:5] and "key" in reason.lower():
        return L("Google rejected the Gemini API key.", "Google 拒绝了 Gemini API 密钥。")
    if "model" in reason.lower() and ("not found" in reason.lower() or "not supported" in reason.lower()):
        return L(f"That Gemini Live model isn't available ({reason}).", f"这个 Gemini Live 模型不可用（{reason}）。")
    if "quota" in reason.lower() or "1011" in reason[:5]:
        return L(f"Gemini's limit is used up for now ({reason}).", f"Gemini 额度暂时用完了（{reason}）。")
    return reason


TOOLS = [
    {"name": "ask_wisp", "behavior": "NON_BLOCKING",
     "description": "Ask Wisp's main brain. Use it for every real question and every task: it answers "
                    "carefully and can use the user's computer (apps, files, screen, typing, clicking), timers and "
                    "reminders, their phone, their notes and memory, and the web. Runs in the background; the "
                    "answer comes back when it's ready.",
     "parameters": {"type": "OBJECT", "properties": {
         "task": {"type": "STRING", "description": "A clear, complete instruction, with everything the agent "
                                                   "needs to know from the conversation."}},
         "required": ["task"]}},
    {"name": "look_at_screen", "description": "Take a screenshot of the user's screen and look at it.",
     "parameters": {"type": "OBJECT", "properties": {}}},
    {"name": "show", "description": "Show something on the user's screen: a chart, a picture, or text to copy.",
     "parameters": {"type": "OBJECT", "properties": {
         "kind": {"type": "STRING", "enum": ["chart", "image", "text"]},
         "data": {"type": "STRING", "description": "chart: JSON {type, title, x, series:[{name, values}], unit}; "
                                                   "image: a direct image URL; text: the text"},
         "title": {"type": "STRING"}},
         "required": ["kind", "data"]}},
    {"name": "end_call", "description": "Hang up, when the user says goodbye or that's all.",
     "parameters": {"type": "OBJECT", "properties": {}}},
]
