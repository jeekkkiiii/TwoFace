"""How busy this PC's CPU and GPU are, in percent, for the control panel's bars.

No extra packages: it asks the operating system directly.
  CPU  Windows: GetSystemTimes.  Linux: /proc/stat.
  GPU  Windows: the same "GPU Engine" counters Task Manager reads, so it works for NVIDIA, AMD and Intel.
       Otherwise (or if those counters are missing): NVIDIA's own driver library (NVML), or on Linux
       an AMD card's gpu_busy_percent.
Anything that can't be read comes back as None, and the panel shows "n/a" for it.
"""

from __future__ import annotations

import ctypes
import logging
import re
import sys
from pathlib import Path

log = logging.getLogger("twoface.sysstats")


def _pct(v: float) -> float:
    return round(min(100.0, max(0.0, v)), 1)


# ---------------------------------------------------------------- CPU

def cpu_busy(prev: tuple[int, int] | None, now: tuple[int, int] | None) -> float | None:
    """Percent busy between two (idle, total) readings."""
    if prev is None or now is None:
        return None
    idle, total = now[0] - prev[0], now[1] - prev[1]
    if total <= 0:
        return None
    return _pct(100.0 * (total - idle) / total)


def parse_proc_stat(text: str) -> tuple[int, int] | None:
    """(idle, total) from Linux's /proc/stat: the first line adds up every core."""
    for line in text.splitlines():
        if line.startswith("cpu "):
            nums = [int(x) for x in line.split()[1:]]
            idle = nums[3] + (nums[4] if len(nums) > 4 else 0)  # idle + iowait
            return idle, sum(nums[:8])  # guest time is already inside user time
    return None


def _cpu_times() -> tuple[int, int] | None:
    try:
        if sys.platform == "win32":
            from ctypes import wintypes
            idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
            if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                return None
            as_int = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime  # noqa: E731
            return as_int(idle), as_int(kernel) + as_int(user)  # kernel time includes idle time
        return parse_proc_stat(Path("/proc/stat").read_text())
    except Exception:
        return None


# ---------------------------------------------------------------- GPU: Windows "GPU Engine" counters

_ENGINE = re.compile(r"luid_(0x[0-9a-f]+_0x[0-9a-f]+)_phys_(\d+)_eng_(\d+)", re.I)


def busiest_engine(items) -> float | None:
    """Task Manager's GPU number: each GPU engine's use added up over every program, then the busiest one.
    items: (counter instance name, percent) pairs, for example
    ("pid_1234_luid_0x00000000_0x0000D1A5_phys_0_eng_0_engtype_3D", 37.5)."""
    per_engine: dict[tuple[str, ...], float] = {}
    for name, value in items:
        m = _ENGINE.search(name)
        if m:
            key = (m.group(1).lower(), m.group(2), m.group(3))
            per_engine[key] = per_engine.get(key, 0.0) + value
    if not per_engine:
        return None
    return _pct(max(per_engine.values()))


class _WinGpuCounters:
    """Reads \\GPU Engine(*)\\Utilization Percentage through Windows' PDH, like Task Manager."""

    PDH_MORE_DATA = 0x800007D2
    PDH_FMT_DOUBLE = 0x00000200
    PDH_FMT_NOCAP100 = 0x00008000

    def __init__(self):
        from ctypes import wintypes

        class Value(ctypes.Structure):
            _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

        class Item(ctypes.Structure):
            _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", Value)]

        self.Item = Item
        self.pdh = ctypes.WinDLL("pdh.dll")
        self.pdh.PdhGetFormattedCounterArrayW.argtypes = [
            ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p]
        self.query, self.counter = ctypes.c_void_p(), ctypes.c_void_p()
        if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)):
            raise OSError("PdhOpenQuery failed")
        if self.pdh.PdhAddEnglishCounterW(self.query, r"\GPU Engine(*)\Utilization Percentage", None,
                                          ctypes.byref(self.counter)):
            self.close()
            raise OSError("this Windows has no GPU Engine counters")
        self.pdh.PdhCollectQueryData(self.query)  # a rate needs two readings: this is the first

    def read(self) -> float | None:
        from ctypes import wintypes
        if self.pdh.PdhCollectQueryData(self.query):
            return None
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        r = self.pdh.PdhGetFormattedCounterArrayW(self.counter, self.PDH_FMT_DOUBLE | self.PDH_FMT_NOCAP100,
                                                  ctypes.byref(size), ctypes.byref(count), None)
        if r & 0xFFFFFFFF != self.PDH_MORE_DATA or not size.value:
            return None
        buf = (ctypes.c_byte * size.value)()
        if self.pdh.PdhGetFormattedCounterArrayW(self.counter, self.PDH_FMT_DOUBLE | self.PDH_FMT_NOCAP100,
                                                 ctypes.byref(size), ctypes.byref(count), buf):
            return None
        items = ctypes.cast(buf, ctypes.POINTER(self.Item))
        return busiest_engine((items[i].szName or "", items[i].FmtValue.doubleValue)
                              for i in range(count.value) if items[i].FmtValue.CStatus in (0, 1))

    def close(self) -> None:
        if self.query:
            self.pdh.PdhCloseQuery(self.query)
            self.query = ctypes.c_void_p()


# ---------------------------------------------------------------- GPU: NVIDIA's driver library

class _Nvml:
    def __init__(self):
        names = (["nvml.dll", r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll"] if sys.platform == "win32"
                 else ["libnvidia-ml.so.1", "libnvidia-ml.so"])
        lib = None
        for n in names:
            try:
                lib = ctypes.CDLL(n)
                break
            except OSError:
                pass
        if lib is None:
            raise OSError("no NVIDIA driver library")
        if lib.nvmlInit_v2():
            raise OSError("NVML wouldn't start")
        self.lib = lib
        count = ctypes.c_uint(0)
        lib.nvmlDeviceGetCount_v2(ctypes.byref(count))
        self.devices = []
        for i in range(count.value):
            h = ctypes.c_void_p()
            if not lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)):
                self.devices.append(h)
        if not self.devices:
            self.close()
            raise OSError("no NVIDIA GPU")

    def read(self) -> float | None:
        class Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]
        best = None
        for h in self.devices:
            u = Util()
            if not self.lib.nvmlDeviceGetUtilizationRates(h, ctypes.byref(u)):
                best = max(best or 0, u.gpu)
        return None if best is None else _pct(best)

    def close(self) -> None:
        try:
            self.lib.nvmlShutdown()
        except Exception:
            pass


# ---------------------------------------------------------------- GPU: AMD on Linux

class _AmdSysfs:
    def __init__(self):
        self.files = sorted(Path("/sys/class/drm").glob("card*/device/gpu_busy_percent"))
        if not self.files:
            raise OSError("no AMD GPU")

    def read(self) -> float | None:
        vals = []
        for f in self.files:
            try:
                vals.append(float(f.read_text().strip()))
            except (OSError, ValueError):
                pass
        return _pct(max(vals)) if vals else None

    def close(self) -> None:
        pass


def _open_gpu():
    kinds = [_WinGpuCounters, _Nvml] if sys.platform == "win32" else [_Nvml, _AmdSysfs]
    for kind in kinds:
        try:
            return kind()
        except Exception as e:
            log.debug("GPU usage: %s not available (%s)", kind.__name__, e)
    return None


# ---------------------------------------------------------------- together

class SystemStats:
    """Call sample() about once a second (from a worker thread: the GPU counters can take a moment)."""

    def __init__(self):
        self._cpu_prev = _cpu_times()
        self._gpu = _open_gpu()  # opened now, so the first sample() already has a reading to compare with

    def sample(self) -> dict:
        now = _cpu_times()
        cpu = cpu_busy(self._cpu_prev, now)
        self._cpu_prev = now
        gpu = None
        if self._gpu is not None:
            try:
                gpu = self._gpu.read()
            except Exception as e:
                log.debug("GPU usage stopped working: %s", e)
                self.close()
        return {"type": "perf", "cpu": cpu, "gpu": gpu}

    def close(self) -> None:
        if self._gpu is not None:
            try:
                self._gpu.close()
            except Exception:
                pass
            self._gpu = None
