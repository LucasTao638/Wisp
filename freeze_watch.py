"""Freeze detector. If Wisp's window stops responding for more than a few seconds, this writes exactly
what the window thread was stuck on to wisp.log - so a "Python is not responding" report can be fixed
instead of guessed at. Costs nothing while things are fine (one tiny timer every half second)."""
import sys
import threading
import time
import traceback

STUCK_AFTER = 3.0          # seconds without a heartbeat before it counts as frozen

_main_id = threading.main_thread().ident
_last_beat = time.monotonic()
_started = False


def _beat(root):
    global _last_beat
    _last_beat = time.monotonic()
    try:
        root.after(500, _beat, root)
    except Exception:
        pass                # the window has closed


def _stack_of(thread_id):
    frame = sys._current_frames().get(thread_id)
    return "".join(traceback.format_stack(frame)) if frame else "(no stack)"


def _watch():
    frozen_since = None
    while True:
        time.sleep(1)
        gap = time.monotonic() - _last_beat
        if gap > STUCK_AFTER and frozen_since is None:
            frozen_since = _last_beat
            print(f"\n[{time.strftime('%H:%M:%S')}] FREEZE: the window hasn't responded for {gap:.1f}s. "
                  f"It is stuck here:\n{_stack_of(_main_id)}", flush=True)
        elif gap <= STUCK_AFTER and frozen_since is not None:
            print(f"[{time.strftime('%H:%M:%S')}] window responding again after "
                  f"{time.monotonic() - frozen_since:.1f}s", flush=True)
            frozen_since = None


def start(root):
    """Call once with the main Tk window."""
    global _started, _last_beat
    _last_beat = time.monotonic()
    root.after(500, _beat, root)
    if not _started:
        _started = True
        threading.Thread(target=_watch, daemon=True, name="wisp-watchdog").start()
