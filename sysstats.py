"""CPU, memory and battery readings for the System widget. Readings are taken on a background thread
(on a Mac they run small commands that can take a moment), so reading them never pauses the window."""
import re
import sys
import threading
import time


class SystemStats:
    def __init__(self):
        self.cpu = self.mem = self.battery = None
        self.charging = False
        self._last_times = None

    def _update_mac(self):
        _mac_stats(self)

    def update(self):
        """Cheap to call from the window thread: the readings are taken on a background thread
        (on a Mac they run small commands that can take a moment)."""
        if time.time() - getattr(self, "_at", 0) < 2 or getattr(self, "_busy", False):
            return
        self._at, self._busy = time.time(), True

        def work():
            try:
                self._read()
            except Exception:
                pass
            finally:
                self._busy = False
        threading.Thread(target=work, daemon=True, name="wisp-stats").start()

    def _read(self):
        if sys.platform == "darwin":
            self._update_mac()
            return
        if sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        try:  # CPU: compare busy vs idle time since the last reading
            idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
            k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
            to_int = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime
            now = (to_int(idle), to_int(kern), to_int(user))
            if self._last_times:
                d_idle, d_kern, d_user = (a - b for a, b in zip(now, self._last_times, strict=True))
                total = d_kern + d_user
                if total > 0:
                    self.cpu = max(0.0, min(100.0, (total - d_idle) * 100 / total))
            self._last_times = now
        except Exception:
            pass
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + \
                           [(n, ctypes.c_ulonglong) for n in ("a", "b", "c", "d", "e", "f", "g")]
            m = MEMORYSTATUSEX()
            m.dwLength = ctypes.sizeof(m)
            k32.GlobalMemoryStatusEx(ctypes.byref(m))
            self.mem = float(m.dwMemoryLoad)
        except Exception:
            pass
        try:
            class SYSTEM_POWER_STATUS(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                            ("BatteryLifePercent", ctypes.c_ubyte), ("Reserved1", ctypes.c_byte),
                            ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]
            p = SYSTEM_POWER_STATUS()
            k32.GetSystemPowerStatus(ctypes.byref(p))
            self.battery = None if p.BatteryLifePercent == 255 or p.BatteryFlag & 128 else float(p.BatteryLifePercent)
            self.charging = p.ACLineStatus == 1
        except Exception:
            pass


def _run(cmd):
    import subprocess
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout
    except Exception:
        return ""


def _mac_stats(stats):
    import os
    import re
    try:  # CPU: load average vs number of cores (a good, cheap approximation)
        stats.cpu = min(100.0, os.getloadavg()[0] / (os.cpu_count() or 1) * 100)
    except OSError:
        pass
    vm = _run(["vm_stat"])
    total = _run(["sysctl", "-n", "hw.memsize"]).strip()
    page = re.search(r"page size of (\d+)", vm)
    if vm and total.isdigit() and page:
        pages = {k.strip().lower(): int(v.strip().rstrip(".")) for k, v in
                 (line.split(":", 1) for line in vm.splitlines()[1:] if ":" in line) if v.strip().rstrip(".").isdigit()}
        used = (pages.get("pages active", 0) + pages.get("pages wired down", 0)
                + pages.get("pages occupied by compressor", 0)) * int(page.group(1))
        stats.mem = min(100.0, used * 100 / int(total))
    batt = _run(["pmset", "-g", "batt"])
    m = re.search(r"(\d+)%", batt)
    stats.battery = float(m.group(1)) if m else None
    stats.charging = "AC Power" in batt or bool(re.search(r"(?<!dis)charging", batt))
