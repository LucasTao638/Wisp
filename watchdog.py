"""Finds out why Wisp freezes or crashes, and writes it down.

- wisp-crash.log: if Python itself dies (a hard crash), the stack of every thread is saved here.
- wisp.log: if the window stops responding for more than 4 seconds, the exact line it is stuck on is
  logged, once per freeze, then "recovered" when it carries on.
Both are small, stay on this computer, and are never sent anywhere.
"""
import faulthandler
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
_beat = time.monotonic()
_crash_file = None


def heartbeat():
    """Called by the window every few tenths of a second while it is alive."""
    global _beat
    _beat = time.monotonic()


def start(limit=4.0):
    global _crash_file
    try:
        _crash_file = open(ROOT / "wisp-crash.log", "a", buffering=1)
        _crash_file.write(f"\n===== Wisp started {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
        faulthandler.enable(file=_crash_file, all_threads=True)
    except Exception:
        pass
    main_id = threading.main_thread().ident

    def watch():
        frozen = False
        while True:
            time.sleep(1.0)
            stuck = time.monotonic() - _beat
            if stuck > limit and not frozen:
                frozen = True
                try:
                    frame = sys._current_frames().get(main_id)
                    import traceback
                    where = "".join(traceback.format_stack(frame)[-6:]) if frame else "(unknown)"
                    print(f"\n[{time.strftime('%H:%M:%S')}] window not responding for {stuck:.0f}s. Stuck at:\n{where}")
                except Exception:
                    pass
            elif stuck <= limit and frozen:
                frozen = False
                print(f"[{time.strftime('%H:%M:%S')}] window responding again")
    threading.Thread(target=watch, daemon=True, name="watchdog").start()
