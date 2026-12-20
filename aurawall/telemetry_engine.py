"""Cross-platform asynchronous read-only system telemetry engine for Windows & Linux."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from aurawall.telemetry import _FILETIME, _MEMORYSTATUSEX, _SYSTEM_POWER_STATUS, is_on_battery

logger = logging.getLogger(__name__)


def metric_entry(
    value: Any,
    unit: str,
    source: str,
    available: bool = True,
    ts: float | None = None,
) -> dict[str, Any]:
    """Return a normalized telemetry datum; never fabricates unavailable metrics."""
    return {
        "value": value if available else None,
        "unit": unit,
        "source": source,
        "available": bool(available and value is not None),
        "timestamp": ts if ts is not None else time.time(),
    }


# ---------------------------------------------------------------------------
# Win32 Ctypes Structures (only instantiated on sys.platform == "win32")
# ---------------------------------------------------------------------------

class _SYS_PROC_PERF_INFO(ctypes.Structure):
    _fields_ = [
        ("IdleTime", ctypes.c_int64),
        ("KernelTime", ctypes.c_int64),
        ("UserTime", ctypes.c_int64),
        ("DpcTime", ctypes.c_int64),
        ("InterruptTime", ctypes.c_int64),
        ("InterruptCount", wintypes.DWORD),
    ]


class _PROC_POWER_INFO(ctypes.Structure):
    _fields_ = [
        ("Number", wintypes.ULONG),
        ("MaxMhz", wintypes.ULONG),
        ("CurrentMhz", wintypes.ULONG),
        ("MhzLimit", wintypes.ULONG),
        ("MaxIdleState", wintypes.ULONG),
        ("CurrentIdleState", wintypes.ULONG),
    ]


class _PERFORMANCE_INFO(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("CommitTotal", ctypes.c_size_t),
        ("CommitLimit", ctypes.c_size_t),
        ("CommitPeak", ctypes.c_size_t),
        ("PhysicalTotal", ctypes.c_size_t),
        ("PhysicalAvailable", ctypes.c_size_t),
        ("SystemCache", ctypes.c_size_t),
        ("KernelTotal", ctypes.c_size_t),
        ("KernelPaged", ctypes.c_size_t),
        ("KernelNonpaged", ctypes.c_size_t),
        ("PageSize", ctypes.c_size_t),
        ("HandleCount", wintypes.DWORD),
        ("ProcessCount", wintypes.DWORD),
        ("ThreadCount", wintypes.DWORD),
    ]


class _SYS_PERF_INFO(ctypes.Structure):
    _fields_ = [
        ("IdleProcessTime", ctypes.c_int64),
        ("IoReadTransferCount", ctypes.c_int64),
        ("IoWriteTransferCount", ctypes.c_int64),
        ("IoOtherTransferCount", ctypes.c_int64),
        ("IoReadOperationCount", wintypes.ULONG),
        ("IoWriteOperationCount", wintypes.ULONG),
        ("IoOtherOperationCount", wintypes.ULONG),
        ("AvailablePages", wintypes.ULONG),
        ("CommittedPages", wintypes.ULONG),
        ("CommitLimit", wintypes.ULONG),
        ("PeakCommitment", wintypes.ULONG),
        ("PageFaultCount", wintypes.ULONG),
        ("CopyOnWriteCount", wintypes.ULONG),
        ("TransitionCount", wintypes.ULONG),
        ("CacheTransitionCount", wintypes.ULONG),
        ("DemandZeroCount", wintypes.ULONG),
        ("PageReadCount", wintypes.ULONG),
        ("PageReadIoCount", wintypes.ULONG),
        ("CacheReadCount", wintypes.ULONG),
        ("CacheIoCount", wintypes.ULONG),
        ("DirtyPagesWriteCount", wintypes.ULONG),
        ("DirtyWriteIoCount", wintypes.ULONG),
        ("MappedPagesWriteCount", wintypes.ULONG),
        ("MappedWriteIoCount", wintypes.ULONG),
        ("PagedPoolPages", wintypes.ULONG),
        ("NonPagedPoolPages", wintypes.ULONG),
        ("PagedPoolAllocs", wintypes.ULONG),
        ("PagedPoolFrees", wintypes.ULONG),
        ("NonPagedPoolAllocs", wintypes.ULONG),
        ("NonPagedPoolFrees", wintypes.ULONG),
        ("FreeSystemPtes", wintypes.ULONG),
        ("ResidentSystemCodePage", wintypes.ULONG),
        ("TotalSystemDriverPages", wintypes.ULONG),
        ("TotalSystemCodePages", wintypes.ULONG),
        ("NonPagedPoolLookasideHits", wintypes.ULONG),
        ("PagedPoolLookasideHits", wintypes.ULONG),
        ("AvailablePagedPoolPages", wintypes.ULONG),
        ("ResidentSystemCachePage", wintypes.ULONG),
        ("ResidentPagedPoolPage", wintypes.ULONG),
        ("ResidentSystemDriverPage", wintypes.ULONG),
        ("CcFastReadNoWait", wintypes.ULONG),
        ("CcFastReadWait", wintypes.ULONG),
        ("CcFastReadResourceMiss", wintypes.ULONG),
        ("CcFastReadNotPossible", wintypes.ULONG),
        ("CcFastMdlReadNoWait", wintypes.ULONG),
        ("CcFastMdlReadWait", wintypes.ULONG),
        ("CcFastMdlReadResourceMiss", wintypes.ULONG),
        ("CcFastMdlReadNotPossible", wintypes.ULONG),
        ("CcMapDataNoWait", wintypes.ULONG),
        ("CcMapDataWait", wintypes.ULONG),
        ("CcMapDataNoWaitMiss", wintypes.ULONG),
        ("CcMapDataWaitMiss", wintypes.ULONG),
        ("CcPinMappedDataCount", wintypes.ULONG),
        ("CcPinReadCount", wintypes.ULONG),
        ("CcMdlReadCount", wintypes.ULONG),
        ("CcLazyWriteHotCount", wintypes.ULONG),
        ("CcLazyWriteIos", wintypes.ULONG),
        ("CcLazyWritePages", wintypes.ULONG),
        ("CcDataFlushes", wintypes.ULONG),
        ("CcDataPages", wintypes.ULONG),
        ("ContextSwitches", wintypes.ULONG),
        ("FirstLevelTbFills", wintypes.ULONG),
        ("SecondLevelTbFills", wintypes.ULONG),
        ("SystemCalls", wintypes.ULONG),
    ]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", wintypes.BYTE * 8),
    ]


class _MIB_IF_ROW2(ctypes.Structure):
    _fields_ = [
        ("InterfaceLuid", ctypes.c_uint64),
        ("InterfaceIndex", wintypes.DWORD),
        ("InterfaceGuid", _GUID),
        ("Alias", wintypes.WCHAR * 257),
        ("Description", wintypes.WCHAR * 257),
        ("PhysicalAddressLength", wintypes.DWORD),
        ("PhysicalAddress", wintypes.BYTE * 32),
        ("PermanentPhysicalAddress", wintypes.BYTE * 32),
        ("Mtu", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("TunnelType", wintypes.DWORD),
        ("MediaType", wintypes.DWORD),
        ("PhysicalMediumType", wintypes.DWORD),
        ("AccessType", wintypes.DWORD),
        ("DirectionType", wintypes.DWORD),
        ("InterfaceAndOperStatusFlags", wintypes.BYTE),
        ("OperStatus", wintypes.DWORD),
        ("AdminStatus", wintypes.DWORD),
        ("MediaConnectState", wintypes.DWORD),
        ("NetworkGuid", _GUID),
        ("ConnectionType", wintypes.DWORD),
        ("TransmitLinkSpeed", ctypes.c_uint64),
        ("ReceiveLinkSpeed", ctypes.c_uint64),
        ("InOctets", ctypes.c_uint64),
        ("InUcastPkts", ctypes.c_uint64),
        ("InNUcastPkts", ctypes.c_uint64),
        ("InDiscards", ctypes.c_uint64),
        ("InErrors", ctypes.c_uint64),
        ("InUnknownProtos", ctypes.c_uint64),
        ("InUcastOctets", ctypes.c_uint64),
        ("InMulticastOctets", ctypes.c_uint64),
        ("InBroadcastOctets", ctypes.c_uint64),
        ("OutOctets", ctypes.c_uint64),
        ("OutUcastPkts", ctypes.c_uint64),
        ("OutNUcastPkts", ctypes.c_uint64),
        ("OutDiscards", ctypes.c_uint64),
        ("OutErrors", ctypes.c_uint64),
        ("OutUcastOctets", ctypes.c_uint64),
        ("OutMulticastOctets", ctypes.c_uint64),
        ("OutBroadcastOctets", ctypes.c_uint64),
        ("OutQLen", ctypes.c_uint64),
    ]


class _MIB_IF_TABLE2(ctypes.Structure):
    _fields_ = [("NumEntries", wintypes.DWORD), ("Table", _MIB_IF_ROW2 * 1)]


class _MIB_TCPSTATS(ctypes.Structure):
    _fields_ = [
        ("dwRtoAlgorithm", wintypes.DWORD),
        ("dwRtoMin", wintypes.DWORD),
        ("dwRtoMax", wintypes.DWORD),
        ("dwMaxConn", wintypes.DWORD),
        ("dwActiveOpens", wintypes.DWORD),
        ("dwPassiveOpens", wintypes.DWORD),
        ("dwAttemptFails", wintypes.DWORD),
        ("dwEstabResets", wintypes.DWORD),
        ("dwCurrEstab", wintypes.DWORD),
        ("dwInSegs", wintypes.DWORD),
        ("dwOutSegs", wintypes.DWORD),
        ("dwRetransSegs", wintypes.DWORD),
        ("dwInErrs", wintypes.DWORD),
        ("dwOutRsts", wintypes.DWORD),
        ("dwNumConns", wintypes.DWORD),
    ]


class _DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("DeviceName", wintypes.WCHAR * 32),
        ("DeviceString", wintypes.WCHAR * 128),
        ("StateFlags", wintypes.DWORD),
        ("DeviceID", wintypes.WCHAR * 128),
        ("DeviceKey", wintypes.WCHAR * 128),
    ]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(wintypes.ULONG)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


# ---------------------------------------------------------------------------
# Modular Collectors
# ---------------------------------------------------------------------------

class CpuCollector:
    """Collects overall CPU %, per-core %, frequencies, load average, temps, threads, and uptime."""

    def __init__(self, linux_proc: Path = Path("/proc"), linux_sys: Path = Path("/sys")) -> None:
        self._proc = linux_proc
        self._sys = linux_sys
        self._prev_overall: tuple[int, int] | None = None
        self._prev_cores: dict[int, tuple[int, int]] = {}
        self._cpu_name = self._detect_cpu_name()
        self._core_count = os.cpu_count() or 1

    def _detect_cpu_name(self) -> str:
        cpuinfo = self._proc / "cpuinfo"
        if cpuinfo.exists():
            try:
                for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.lower().startswith("model name"):
                        return line.split(":", 1)[1].strip()
            except OSError:
                pass
        return platform.processor() or platform.machine() or "CPU"

    @staticmethod
    def _delta_pct(prev: tuple[int, int] | None, cur: tuple[int, int]) -> float:
        if prev is None:
            return 0.0
        dt_idle = cur[0] - prev[0]
        dt_total = cur[1] - prev[1]
        if dt_total <= 0:
            return 0.0
        return round(max(0.0, min(100.0, (dt_total - dt_idle) * 100.0 / dt_total)), 1)

    def _read_linux(self, ts: float) -> dict[str, Any]:
        stat_path = self._proc / "stat"
        overall_pct = 0.0
        cores_pct: list[float] = []
        ctxt_switches: int | None = None

        if stat_path.exists():
            try:
                lines = stat_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                for line in lines:
                    if line.startswith("cpu "):
                        parts = [int(x) for x in line.split()[1:9]]
                        idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
                        total = sum(parts)
                        overall_pct = self._delta_pct(self._prev_overall, (idle, total))
                        self._prev_overall = (idle, total)
                    elif line.startswith("cpu") and len(line) > 3 and line[3].isdigit():
                        idx = int(line.split()[0][3:])
                        parts = [int(x) for x in line.split()[1:9]]
                        idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
                        total = sum(parts)
                        cores_pct.append(self._delta_pct(self._prev_cores.get(idx), (idle, total)))
                        self._prev_cores[idx] = (idle, total)
                    elif line.startswith("ctxt "):
                        ctxt_switches = int(line.split()[1])
            except (OSError, ValueError, IndexError):
                pass

        # Per-core frequencies
        freqs: list[float] = []
        cpudir = self._sys / "devices" / "system" / "cpu"
        if cpudir.exists():
            for idx in range(max(len(cores_pct), self._core_count)):
                f = cpudir / f"cpu{idx}" / "cpufreq" / "scaling_cur_freq"
                if f.exists():
                    try:
                        freqs.append(round(int(f.read_text().strip()) / 1000.0, 0))
                    except (OSError, ValueError):
                        pass
        avg_freq = round(sum(freqs) / len(freqs), 0) if freqs else None

        # Temperature (hwmon or thermal_zone)
        temp_c: float | None = None
        temp_src = "linux-sensor-unavailable"
        hwmon_root = self._sys / "class" / "hwmon"
        if hwmon_root.exists():
            for hw in sorted(hwmon_root.iterdir()):
                name_f = hw / "name"
                name = name_f.read_text(errors="ignore").strip().lower() if name_f.exists() else ""
                if any(tag in name for tag in ("coretemp", "k10temp", "zenpower", "cpu_thermal")):
                    t1 = hw / "temp1_input"
                    if t1.exists():
                        try:
                            temp_c = round(int(t1.read_text().strip()) / 1000.0, 1)
                            temp_src = f"hwmon:{name}"
                            break
                        except (OSError, ValueError):
                            pass
        if temp_c is None:
            tz_root = self._sys / "class" / "thermal"
            if tz_root.exists():
                for tz in sorted(tz_root.glob("thermal_zone*")):
                    tfile = tz / "temp"
                    ztype = (tz / "type").read_text(errors="ignore").strip().lower() if (tz / "type").exists() else ""
                    if tfile.exists() and ("pkg" in ztype or "cpu" in ztype or "acpitz" in ztype):
                        try:
                            temp_c = round(int(tfile.read_text().strip()) / 1000.0, 1)
                            temp_src = f"thermal:{ztype or tz.name}"
                            break
                        except (OSError, ValueError):
                            pass

        # Load average + uptime
        load_1 = load_5 = load_15 = None
        threads_total = None
        la_file = self._proc / "loadavg"
        if la_file.exists():
            try:
                toks = la_file.read_text().split()
                load_1, load_5, load_15 = float(toks[0]), float(toks[1]), float(toks[2])
                if "/" in toks[3]:
                    threads_total = int(toks[3].split("/")[1])
            except (OSError, ValueError, IndexError):
                pass

        uptime_sec: float | None = None
        up_file = self._proc / "uptime"
        if up_file.exists():
            try:
                uptime_sec = round(float(up_file.read_text().split()[0]), 1)
            except (OSError, ValueError, IndexError):
                pass

        return {
            "name": self._cpu_name,
            "cores": len(cores_pct) or self._core_count,
            "utilization": metric_entry(overall_pct, "%", "/proc/stat", True, ts),
            "per_core": metric_entry(cores_pct, "%", "/proc/stat", bool(cores_pct), ts),
            "frequency_mhz": metric_entry(avg_freq, "MHz", "sysfs/cpufreq", avg_freq is not None, ts),
            "temperature_c": metric_entry(temp_c, "C", temp_src, temp_c is not None, ts),
            "load_avg": metric_entry(
                [load_1, load_5, load_15] if load_1 is not None else None,
                "load",
                "/proc/loadavg",
                load_1 is not None,
                ts,
            ),
            "threads": metric_entry(threads_total, "count", "/proc/loadavg", threads_total is not None, ts),
            "context_switches": metric_entry(ctxt_switches, "count", "/proc/stat", ctxt_switches is not None, ts),
            "uptime_sec": metric_entry(uptime_sec, "s", "/proc/uptime", uptime_sec is not None, ts),
        }

    def _read_windows(self, ts: float, perf_info: tuple[int | None, int | None, int | None]) -> dict[str, Any]:
        overall_pct = 0.0
        cores_pct: list[float] = []
        freqs_mhz: list[int] = []
        proc_count, thread_count, ctx_switches = perf_info

        # Per-core usage via NtQuerySystemInformation(8)
        n = max(1, self._core_count)
        arr = (_SYS_PROC_PERF_INFO * n)()
        ret_len = ctypes.c_ulong(0)
        try:
            st = ctypes.windll.ntdll.NtQuerySystemInformation(
                8, arr, ctypes.sizeof(arr), ctypes.byref(ret_len)
            )
            actual_cores = ret_len.value // ctypes.sizeof(_SYS_PROC_PERF_INFO)
            if st == 0 and actual_cores > 0:
                for idx in range(actual_cores):
                    item = arr[idx]
                    # KernelTime on Win32 includes IdleTime
                    total = int(item.KernelTime + item.UserTime)
                    idle = int(item.IdleTime)
                    cores_pct.append(self._delta_pct(self._prev_cores.get(idx), (idle, total)))
                    self._prev_cores[idx] = (idle, total)
        except Exception:
            pass

        # Overall CPU via GetSystemTimes
        try:
            idle_ft, kernel_ft, user_ft = _FILETIME(), _FILETIME(), _FILETIME()
            if ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle_ft), ctypes.byref(kernel_ft), ctypes.byref(user_ft)
            ):
                idle = (idle_ft.dwHighDateTime << 32) | idle_ft.dwLowDateTime
                kernel = (kernel_ft.dwHighDateTime << 32) | kernel_ft.dwLowDateTime
                user = (user_ft.dwHighDateTime << 32) | user_ft.dwLowDateTime
                overall_pct = self._delta_pct(self._prev_overall, (idle, kernel + user))
                self._prev_overall = (idle, kernel + user)
        except Exception:
            if cores_pct:
                overall_pct = round(sum(cores_pct) / len(cores_pct), 1)

        # Frequency via CallNtPowerInformation(11)
        try:
            p_arr = (_PROC_POWER_INFO * n)()
            if ctypes.windll.powrprof.CallNtPowerInformation(
                11, None, 0, p_arr, ctypes.sizeof(p_arr)
            ) == 0:
                freqs_mhz = [int(p_arr[i].CurrentMhz) for i in range(n) if p_arr[i].CurrentMhz > 0]
        except Exception:
            pass
        avg_freq = round(sum(freqs_mhz) / len(freqs_mhz), 0) if freqs_mhz else None

        uptime_sec: float | None = None
        try:
            uptime_sec = round(ctypes.windll.kernel32.GetTickCount64() / 1000.0, 1)
        except Exception:
            pass

        return {
            "name": self._cpu_name,
            "cores": len(cores_pct) or self._core_count,
            "utilization": metric_entry(overall_pct, "%", "win32:GetSystemTimes", True, ts),
            "per_core": metric_entry(cores_pct, "%", "ntdll:NtQuerySystemInformation(8)", bool(cores_pct), ts),
            "frequency_mhz": metric_entry(avg_freq, "MHz", "powrprof:ProcessorPower", avg_freq is not None, ts),
            "temperature_c": metric_entry(None, "C", "win32-unprivileged-unavailable", False, ts),
            "load_avg": metric_entry(None, "load", "win32-unavailable", False, ts),
            "processes": metric_entry(proc_count, "count", "psapi:GetPerformanceInfo", proc_count is not None, ts),
            "threads": metric_entry(thread_count, "count", "psapi:GetPerformanceInfo", thread_count is not None, ts),
            "context_switches": metric_entry(ctx_switches, "count", "ntdll:NtQuerySystemInformation(2)", ctx_switches is not None, ts),
            "uptime_sec": metric_entry(uptime_sec, "s", "kernel32:GetTickCount64", uptime_sec is not None, ts),
        }

    def collect(self, ts: float, perf_info: tuple[int | None, int | None, int | None] = (None, None, None)) -> dict[str, Any]:
        if sys.platform == "win32":
            return self._read_windows(ts, perf_info)
        return self._read_linux(ts)


class GpuCollector:
    """Collects GPU utilization, VRAM, temperature, clocks, fan, driver without fabricating unavailable fields."""

    def __init__(self, linux_sys: Path = Path("/sys")) -> None:
        self._sys = linux_sys
        self._smi_path = self._find_nvidia_smi()
        self._last_smi_ts = 0.0
        self._cached_gpu: dict[str, Any] | None = None

    @staticmethod
    def _find_nvidia_smi() -> str | None:
        found = shutil.which("nvidia-smi")
        if found:
            return found
        if sys.platform == "win32":
            for candidate in (
                r"C:\Windows\System32\nvidia-smi.exe",
                r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",
            ):
                if Path(candidate).exists():
                    return candidate
        return None

    @staticmethod
    def _parse_smi_num(raw: str) -> float | None:
        clean = raw.strip().lower()
        if not clean or "n/a" in clean or "not supported" in clean or clean == "[unknown error]":
            return None
        try:
            return float(clean)
        except ValueError:
            return None

    def _query_nvidia_smi(self, ts: float) -> dict[str, Any] | None:
        if not self._smi_path:
            return None
        try:
            flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            out = subprocess.check_output(
                [
                    self._smi_path,
                    "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,clocks.current.graphics,clocks.current.memory,fan.speed,power.draw,driver_version",
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                creationflags=flags,
            )
            line = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
            if not line:
                return None
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 10:
                return None
            name = parts[0] or "NVIDIA GPU"
            util = self._parse_smi_num(parts[1])
            mem_used = self._parse_smi_num(parts[2])
            mem_tot = self._parse_smi_num(parts[3])
            temp = self._parse_smi_num(parts[4])
            clk_gfx = self._parse_smi_num(parts[5])
            clk_mem = self._parse_smi_num(parts[6])
            fan = self._parse_smi_num(parts[7])
            power = self._parse_smi_num(parts[8])
            drv = parts[9] if parts[9] and "n/a" not in parts[9].lower() else None
            src = "nvidia-smi"
            return {
                "name": name,
                "driver": metric_entry(drv, "", src, drv is not None, ts),
                "utilization": metric_entry(util, "%", src, util is not None, ts),
                "vram_used_mb": metric_entry(mem_used, "MB", src, mem_used is not None, ts),
                "vram_total_mb": metric_entry(mem_tot, "MB", src, mem_tot is not None, ts),
                "temperature_c": metric_entry(temp, "C", src, temp is not None, ts),
                "clock_mhz": metric_entry(clk_gfx, "MHz", src, clk_gfx is not None, ts),
                "mem_clock_mhz": metric_entry(clk_mem, "MHz", src, clk_mem is not None, ts),
                "fan_pct": metric_entry(fan, "%", src, fan is not None, ts),
                "power_w": metric_entry(power, "W", src, power is not None, ts),
            }
        except (OSError, subprocess.SubprocessError):
            return None

    def _query_linux_drm(self, ts: float) -> dict[str, Any] | None:
        drm = self._sys / "class" / "drm"
        if not drm.exists():
            return None
        for card in sorted(drm.glob("card[0-9]")):
            dev = card / "device"
            if not dev.exists():
                continue
            driver_name = "drm"
            uevent = dev / "uevent"
            if uevent.exists():
                for line in uevent.read_text(errors="ignore").splitlines():
                    if line.startswith("DRIVER="):
                        driver_name = line.split("=", 1)[1].strip()
                        break

            busy = dev / "gpu_busy_percent"
            util = self._parse_smi_num(busy.read_text()) if busy.exists() else None

            v_used_f = dev / "mem_info_vram_used"
            v_tot_f = dev / "mem_info_vram_total"
            v_used = round(int(v_used_f.read_text()) / (1024 * 1024), 1) if v_used_f.exists() else None
            v_tot = round(int(v_tot_f.read_text()) / (1024 * 1024), 1) if v_tot_f.exists() else None

            temp_c = None
            hwmon = dev / "hwmon"
            if hwmon.exists():
                for tfile in sorted(hwmon.glob("hwmon*/temp1_input")):
                    try:
                        temp_c = round(int(tfile.read_text().strip()) / 1000.0, 1)
                        break
                    except (OSError, ValueError):
                        pass

            src = f"sysfs/drm:{driver_name}"
            return {
                "name": f"Linux DRM ({driver_name})",
                "driver": metric_entry(driver_name, "", src, True, ts),
                "utilization": metric_entry(util, "%", src, util is not None, ts),
                "vram_used_mb": metric_entry(v_used, "MB", src, v_used is not None, ts),
                "vram_total_mb": metric_entry(v_tot, "MB", src, v_tot is not None, ts),
                "temperature_c": metric_entry(temp_c, "C", src, temp_c is not None, ts),
                "clock_mhz": metric_entry(None, "MHz", src, False, ts),
                "mem_clock_mhz": metric_entry(None, "MHz", src, False, ts),
                "fan_pct": metric_entry(None, "%", src, False, ts),
                "power_w": metric_entry(None, "W", src, False, ts),
            }
        return None

    @staticmethod
    def _query_windows_display_name() -> str:
        try:
            dev = _DISPLAY_DEVICEW()
            dev.cb = ctypes.sizeof(_DISPLAY_DEVICEW)
            i = 0
            while ctypes.windll.user32.EnumDisplayDevicesW(None, i, ctypes.byref(dev), 0):
                if dev.StateFlags & 0x1:  # DISPLAY_DEVICE_ATTACHED_TO_DESKTOP
                    if dev.DeviceString.strip():
                        return dev.DeviceString.strip()
                i += 1
        except Exception:
            pass
        return "System GPU"

    def collect(self, ts: float) -> dict[str, Any]:
        # Refresh nvidia-smi at most every 2 seconds to stay light on low-end GPUs
        if self._cached_gpu is not None and (ts - self._last_smi_ts) < 2.0:
            return self._cached_gpu

        data = self._query_nvidia_smi(ts)
        if data is None and sys.platform.startswith("linux"):
            data = self._query_linux_drm(ts)
        if data is None:
            name = self._query_windows_display_name() if sys.platform == "win32" else "System GPU"
            src = "win32:EnumDisplayDevicesW" if sys.platform == "win32" else "unavailable"
            data = {
                "name": name,
                "driver": metric_entry(None, "", src, False, ts),
                "utilization": metric_entry(None, "%", src, False, ts),
                "vram_used_mb": metric_entry(None, "MB", src, False, ts),
                "vram_total_mb": metric_entry(None, "MB", src, False, ts),
                "temperature_c": metric_entry(None, "C", src, False, ts),
                "clock_mhz": metric_entry(None, "MHz", src, False, ts),
                "mem_clock_mhz": metric_entry(None, "MHz", src, False, ts),
                "fan_pct": metric_entry(None, "%", src, False, ts),
                "power_w": metric_entry(None, "W", src, False, ts),
            }
        self._last_smi_ts = ts
        self._cached_gpu = data
        return data


class MemoryCollector:
    """Collects physical RAM, cache, buffers, swap, and memory pressure."""

    def __init__(self, linux_proc: Path = Path("/proc")) -> None:
        self._proc = linux_proc

    def collect(self, ts: float, cache_mb_win: int | None = None) -> dict[str, Any]:
        if sys.platform == "win32":
            mem = _MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                tot = int(mem.ullTotalPhys // (1024 * 1024))
                avail = int(mem.ullAvailPhys // (1024 * 1024))
                used = max(0, tot - avail)
                pct = float(mem.dwMemoryLoad)
                pf_tot = int(mem.ullTotalPageFile // (1024 * 1024))
                pf_avail = int(mem.ullAvailPageFile // (1024 * 1024))
                swap_used = max(0, pf_tot - pf_avail)
                src = "win32:GlobalMemoryStatusEx"
                return {
                    "total_mb": metric_entry(tot, "MB", src, True, ts),
                    "used_mb": metric_entry(used, "MB", src, True, ts),
                    "available_mb": metric_entry(avail, "MB", src, True, ts),
                    "percent": metric_entry(pct, "%", src, True, ts),
                    "cached_mb": metric_entry(cache_mb_win, "MB", "psapi:GetPerformanceInfo", cache_mb_win is not None, ts),
                    "buffers_mb": metric_entry(None, "MB", "win32-unavailable", False, ts),
                    "swap_total_mb": metric_entry(pf_tot, "MB", src, pf_tot > 0, ts),
                    "swap_used_mb": metric_entry(swap_used, "MB", src, pf_tot > 0, ts),
                    "pressure_pct": metric_entry(pct, "%", src, True, ts),
                }

        meminfo = self._proc / "meminfo"
        if meminfo.exists():
            try:
                vals: dict[str, int] = {}
                for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        vals[k.strip()] = int(v.strip().split()[0])
                tot = vals.get("MemTotal", 0) // 1024
                avail = vals.get("MemAvailable", vals.get("MemFree", 0)) // 1024
                used = max(0, tot - avail)
                pct = round(used * 100.0 / max(1, tot), 1)
                cached = vals.get("Cached", 0) // 1024
                buf = vals.get("Buffers", 0) // 1024
                sw_tot = vals.get("SwapTotal", 0) // 1024
                sw_free = vals.get("SwapFree", 0) // 1024
                sw_used = max(0, sw_tot - sw_free)

                pressure = None
                psi = self._proc / "pressure" / "memory"
                if psi.exists():
                    for pline in psi.read_text(errors="ignore").splitlines():
                        if pline.startswith("some ") and "avg10=" in pline:
                            pressure = float(pline.split("avg10=")[1].split()[0])
                            break
                src = "/proc/meminfo"
                return {
                    "total_mb": metric_entry(tot, "MB", src, tot > 0, ts),
                    "used_mb": metric_entry(used, "MB", src, tot > 0, ts),
                    "available_mb": metric_entry(avail, "MB", src, tot > 0, ts),
                    "percent": metric_entry(pct, "%", src, tot > 0, ts),
                    "cached_mb": metric_entry(cached, "MB", src, True, ts),
                    "buffers_mb": metric_entry(buf, "MB", src, True, ts),
                    "swap_total_mb": metric_entry(sw_tot, "MB", src, sw_tot > 0, ts),
                    "swap_used_mb": metric_entry(sw_used, "MB", src, sw_tot > 0, ts),
                    "pressure_pct": metric_entry(
                        pressure if pressure is not None else pct,
                        "%",
                        "/proc/pressure/memory" if pressure is not None else src,
                        True,
                        ts,
                    ),
                }
            except (OSError, ValueError):
                pass

        return {
            "total_mb": metric_entry(None, "MB", "unavailable", False, ts),
            "used_mb": metric_entry(None, "MB", "unavailable", False, ts),
            "available_mb": metric_entry(None, "MB", "unavailable", False, ts),
            "percent": metric_entry(0.0, "%", "unavailable", False, ts),
            "cached_mb": metric_entry(None, "MB", "unavailable", False, ts),
            "buffers_mb": metric_entry(None, "MB", "unavailable", False, ts),
            "swap_total_mb": metric_entry(None, "MB", "unavailable", False, ts),
            "swap_used_mb": metric_entry(None, "MB", "unavailable", False, ts),
            "pressure_pct": metric_entry(None, "%", "unavailable", False, ts),
        }


class NetworkCollector:
    """Collects network RX/TX speed, byte totals, interfaces, TCP connections, and Wi-Fi signal."""

    def __init__(self, linux_proc: Path = Path("/proc"), linux_sys: Path = Path("/sys")) -> None:
        self._proc = linux_proc
        self._sys = linux_sys
        self._prev: tuple[float, int, int] | None = None

    def collect(self, ts: float) -> dict[str, Any]:
        rx_total = 0
        tx_total = 0
        ifaces: list[str] = []
        tcp_estab: int | None = None
        wifi_dbm: int | None = None
        source = "unavailable"
        available = False

        if sys.platform == "win32":
            try:
                tbl_ptr = ctypes.c_void_p()
                if ctypes.windll.iphlpapi.GetIfTable2(ctypes.byref(tbl_ptr)) == 0 and tbl_ptr.value:
                    try:
                        hdr = _MIB_IF_TABLE2.from_address(tbl_ptr.value)
                        rows = (_MIB_IF_ROW2 * hdr.NumEntries).from_address(
                            tbl_ptr.value + _MIB_IF_TABLE2.Table.offset
                        )
                        for r in rows:
                            if (r.InterfaceAndOperStatusFlags & 0x01) and r.Type != 24:
                                rx_total += int(r.InOctets)
                                tx_total += int(r.OutOctets)
                                if r.OperStatus == 1 and r.Alias:
                                    ifaces.append(str(r.Alias))
                        available = True
                        source = "iphlpapi:GetIfTable2"
                    finally:
                        ctypes.windll.iphlpapi.FreeMibTable(tbl_ptr)
            except Exception:
                pass
            try:
                stats = _MIB_TCPSTATS()
                if ctypes.windll.iphlpapi.GetTcpStatistics(ctypes.byref(stats)) == 0:
                    tcp_estab = int(stats.dwCurrEstab)
            except Exception:
                pass

        else:
            net_dev = self._proc / "net" / "dev"
            if net_dev.exists():
                try:
                    for line in net_dev.read_text(encoding="utf-8", errors="ignore").splitlines()[2:]:
                        if ":" not in line:
                            continue
                        iface, rest = line.split(":", 1)
                        iface = iface.strip()
                        if iface == "lo":
                            continue
                        cols = rest.split()
                        if len(cols) >= 10:
                            rx_total += int(cols[0])
                            tx_total += int(cols[8])
                            op_file = self._sys / "class" / "net" / iface / "operstate"
                            if op_file.exists() and op_file.read_text(errors="ignore").strip() == "up":
                                ifaces.append(iface)
                    available = True
                    source = "/proc/net/dev"
                except (OSError, ValueError):
                    pass

            estab = 0
            tcp_found = False
            for fname in ("tcp", "tcp6"):
                tf = self._proc / "net" / fname
                if tf.exists():
                    tcp_found = True
                    for line in tf.read_text(errors="ignore").splitlines()[1:]:
                        cols = line.split()
                        if len(cols) >= 4 and cols[3] == "01":  # TCP_ESTABLISHED
                            estab += 1
            if tcp_found:
                tcp_estab = estab

            wireless = self._proc / "net" / "wireless"
            if wireless.exists():
                for line in wireless.read_text(errors="ignore").splitlines()[2:]:
                    if ":" in line:
                        cols = line.split(":", 1)[1].split()
                        if len(cols) >= 3:
                            try:
                                wifi_dbm = int(float(cols[2].rstrip(".")))
                                break
                            except ValueError:
                                pass

        down_bps = up_bps = 0.0
        now = time.monotonic()
        if available:
            if self._prev is not None:
                prev_t, prev_rx, prev_tx = self._prev
                dt = max(0.05, now - prev_t)
                down_bps = round(max(0.0, (rx_total - prev_rx) / dt), 1)
                up_bps = round(max(0.0, (tx_total - prev_tx) / dt), 1)
            self._prev = (now, rx_total, tx_total)

        return {
            "down_bps": metric_entry(down_bps, "B/s", source, available, ts),
            "up_bps": metric_entry(up_bps, "B/s", source, available, ts),
            "total_down_bytes": metric_entry(rx_total, "B", source, available, ts),
            "total_up_bytes": metric_entry(tx_total, "B", source, available, ts),
            "interfaces": metric_entry(ifaces, "list", source, available, ts),
            "tcp_connections": metric_entry(tcp_estab, "count", source, tcp_estab is not None, ts),
            "wifi_signal_dbm": metric_entry(wifi_dbm, "dBm", "/proc/net/wireless", wifi_dbm is not None, ts),
        }


class StorageCollector:
    """Collects disk capacities and system-wide disk read/write throughput."""

    def __init__(self, linux_proc: Path = Path("/proc")) -> None:
        self._proc = linux_proc
        self._prev_io: tuple[float, int, int] | None = None

    def _collect_volumes(self) -> list[dict[str, Any]]:
        volumes: list[dict[str, Any]] = []
        if sys.platform == "win32":
            buf = ctypes.create_unicode_buffer(1024)
            n = ctypes.windll.kernel32.GetLogicalDriveStringsW(1024, buf)
            if n:
                raw = ctypes.wstring_at(buf, n)
                for drv in [d for d in raw.split("\x00") if d]:
                    if ctypes.windll.kernel32.GetDriveTypeW(drv) == 3:  # DRIVE_FIXED
                        try:
                            usage = shutil.disk_usage(drv)
                            volumes.append(
                                {
                                    "mount": drv,
                                    "total_gb": round(usage.total / (1024**3), 1),
                                    "used_gb": round(usage.used / (1024**3), 1),
                                    "free_gb": round(usage.free / (1024**3), 1),
                                    "percent": round(usage.used * 100.0 / max(1, usage.total), 1),
                                }
                            )
                        except OSError:
                            pass
        else:
            seen_dev: set[str] = set()
            mounts_file = self._proc / "mounts"
            real_fs = {"ext4", "ext3", "btrfs", "xfs", "zfs", "f2fs", "ntfs3", "fuseblk", "vfat"}
            if mounts_file.exists():
                for line in mounts_file.read_text(errors="ignore").splitlines():
                    cols = line.split()
                    if len(cols) >= 3:
                        dev, mnt, fstype = cols[0], cols[1], cols[2]
                        if fstype in real_fs and dev not in seen_dev and not mnt.startswith("/snap"):
                            seen_dev.add(dev)
                            try:
                                usage = shutil.disk_usage(mnt)
                                volumes.append(
                                    {
                                        "mount": mnt,
                                        "total_gb": round(usage.total / (1024**3), 1),
                                        "used_gb": round(usage.used / (1024**3), 1),
                                        "free_gb": round(usage.free / (1024**3), 1),
                                        "percent": round(usage.used * 100.0 / max(1, usage.total), 1),
                                    }
                                )
                            except OSError:
                                pass
        return volumes

    def collect(
        self,
        ts: float,
        win_io_bytes: tuple[int | None, int | None] = (None, None),
    ) -> dict[str, Any]:
        volumes = self._collect_volumes()
        r_bytes: int | None = None
        w_bytes: int | None = None
        src = "unavailable"

        if sys.platform == "win32" and win_io_bytes[0] is not None:
            r_bytes, w_bytes = win_io_bytes
            src = "ntdll:NtQuerySystemInformation(2)"
        elif sys.platform.startswith("linux"):
            ds = self._proc / "diskstats"
            if ds.exists():
                tot_r = tot_w = 0
                for line in ds.read_text(errors="ignore").splitlines():
                    cols = line.split()
                    if len(cols) >= 10:
                        name = cols[2]
                        if name.startswith(("sd", "nvme", "vd", "hd")) and (
                            not name[-1].isdigit() or "nvme" in name and "p" not in name.split("n", 1)[-1]
                        ):
                            tot_r += int(cols[5]) * 512
                            tot_w += int(cols[9]) * 512
                r_bytes, w_bytes = tot_r, tot_w
                src = "/proc/diskstats"

        r_bps = w_bps = 0.0
        io_avail = r_bytes is not None and w_bytes is not None
        now = time.monotonic()
        if io_avail and r_bytes is not None and w_bytes is not None:
            if self._prev_io is not None:
                pt, pr, pw = self._prev_io
                dt = max(0.05, now - pt)
                r_bps = round(max(0.0, (r_bytes - pr) / dt), 1)
                w_bps = round(max(0.0, (w_bytes - pw) / dt), 1)
            self._prev_io = (now, r_bytes, w_bytes)

        return {
            "volumes": metric_entry(volumes, "list", "disk_usage", bool(volumes), ts),
            "read_bps": metric_entry(r_bps, "B/s", src, io_avail, ts),
            "write_bps": metric_entry(w_bps, "B/s", src, io_avail, ts),
        }


class ProcessAndHealthCollector:
    """Collects top CPU/RAM processes, battery/AC state, and OS runtime health (read-only)."""

    def __init__(self, linux_proc: Path = Path("/proc")) -> None:
        self._proc = linux_proc
        self._prev_proc_cpu: dict[int, int] = {}
        self._prev_ts = 0.0
        self._last_top_ts = 0.0
        self._cached_top: dict[str, Any] | None = None
        self._core_count = max(1, os.cpu_count() or 1)

    def _collect_battery(self, ts: float) -> tuple[dict[str, Any], dict[str, Any]]:
        on_bat = is_on_battery()
        pct: int | None = None
        if sys.platform == "win32":
            st = _SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
                if st.BatteryFlag != 128 and st.BatteryLifePercent <= 100:
                    pct = int(st.BatteryLifePercent)
        else:
            ps_dir = Path("/sys/class/power_supply")
            if ps_dir.exists():
                for entry in ps_dir.iterdir():
                    cap = entry / "capacity"
                    if cap.exists():
                        try:
                            pct = int(cap.read_text().strip())
                            break
                        except (OSError, ValueError):
                            pass
        return (
            metric_entry(pct, "%", "power_supply", pct is not None, ts),
            metric_entry(on_bat, "bool", "power_supply", True, ts),
        )

    def _collect_top_windows(self, now: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        snap = ctypes.windll.kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
        if snap == -1 or snap == ctypes.c_void_p(-1).value:
            return [], []

        entries: list[dict[str, Any]] = []
        new_cpu: dict[int, int] = {}
        dt_100ns = max(1.0, (now - self._prev_ts) * 10_000_000.0 * self._core_count) if self._prev_ts else 0.0

        try:
            pe = _PROCESSENTRY32W()
            pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = ctypes.windll.kernel32.Process32FirstW(snap, ctypes.byref(pe))
            while ok:
                pid = int(pe.th32ProcessID)
                if pid > 4:
                    hproc = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
                    if hproc:
                        try:
                            ram_mb = 0.0
                            pmc = _PROCESS_MEMORY_COUNTERS()
                            pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
                            if ctypes.windll.psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), pmc.cb):
                                ram_mb = round(pmc.WorkingSetSize / (1024 * 1024), 1)
                            cft, eft, kft, uft = _FILETIME(), _FILETIME(), _FILETIME(), _FILETIME()
                            cpu_pct = 0.0
                            if ctypes.windll.kernel32.GetProcessTimes(
                                hproc, ctypes.byref(cft), ctypes.byref(eft), ctypes.byref(kft), ctypes.byref(uft)
                            ):
                                ticks = ((kft.dwHighDateTime << 32) | kft.dwLowDateTime) + (
                                    (uft.dwHighDateTime << 32) | uft.dwLowDateTime
                                )
                                new_cpu[pid] = ticks
                                if dt_100ns > 0 and pid in self._prev_proc_cpu:
                                    cpu_pct = round(max(0.0, (ticks - self._prev_proc_cpu[pid]) * 100.0 / dt_100ns), 1)
                            entries.append({"pid": pid, "name": str(pe.szExeFile), "cpu_pct": cpu_pct, "ram_mb": ram_mb})
                        finally:
                            ctypes.windll.kernel32.CloseHandle(hproc)
                ok = ctypes.windll.kernel32.Process32NextW(snap, ctypes.byref(pe))
        finally:
            ctypes.windll.kernel32.CloseHandle(snap)

        self._prev_proc_cpu = new_cpu
        self._prev_ts = now
        top_cpu = sorted(entries, key=lambda x: x["cpu_pct"], reverse=True)[:5]
        top_ram = sorted(entries, key=lambda x: x["ram_mb"], reverse=True)[:5]
        return top_cpu, top_ram

    def _collect_top_linux(self, now: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
        entries: list[dict[str, Any]] = []
        new_cpu: dict[int, int] = {}
        clk_tck = os.sysconf(os.sysconf_names["SC_CLK_TCK"]) if hasattr(os, "sysconf") else 100
        dt_jiffies = max(1.0, (now - self._prev_ts) * clk_tck * self._core_count) if self._prev_ts else 0.0
        total_procs = 0
        zombies = 0

        if self._proc.exists():
            for d in self._proc.iterdir():
                if not d.name.isdigit():
                    continue
                total_procs += 1
                pid = int(d.name)
                try:
                    stat_txt = (d / "stat").read_text(errors="ignore")
                    rp = stat_txt.rfind(")")
                    if rp == -1:
                        continue
                    name = stat_txt[stat_txt.find("(") + 1 : rp]
                    after = stat_txt[rp + 2 :].split()
                    if len(after) > 21:
                        if after[0] == "Z":
                            zombies += 1
                        ticks = int(after[11]) + int(after[12])
                        rss_pages = int(after[21])
                        ram_mb = round((rss_pages * 4096) / (1024 * 1024), 1)
                        new_cpu[pid] = ticks
                        cpu_pct = 0.0
                        if dt_jiffies > 0 and pid in self._prev_proc_cpu:
                            cpu_pct = round(max(0.0, (ticks - self._prev_proc_cpu[pid]) * 100.0 / dt_jiffies), 1)
                        entries.append({"pid": pid, "name": name, "cpu_pct": cpu_pct, "ram_mb": ram_mb})
                except OSError:
                    continue

        self._prev_proc_cpu = new_cpu
        self._prev_ts = now
        top_cpu = sorted(entries, key=lambda x: x["cpu_pct"], reverse=True)[:5]
        top_ram = sorted(entries, key=lambda x: x["ram_mb"], reverse=True)[:5]
        return top_cpu, top_ram, total_procs, zombies

    def collect(self, ts: float, process_count_hint: int | None = None) -> dict[str, Any]:
        bat_pct, on_bat = self._collect_battery(ts)
        now = time.monotonic()

        if self._cached_top is None or (ts - self._last_top_ts) >= 2.0:
            if sys.platform == "win32":
                t_cpu, t_ram = self._collect_top_windows(now)
                p_count = process_count_hint
                zombies = None
            else:
                t_cpu, t_ram, p_count, zombies = self._collect_top_linux(now)
            self._cached_top = {
                "top_cpu": t_cpu,
                "top_ram": t_ram,
                "process_count": p_count,
                "zombies": zombies,
            }
            self._last_top_ts = ts

        assert self._cached_top is not None
        if not hasattr(self, "_identity"):
            os_pretty = f"{platform.system()} {platform.release()}"
            if sys.platform.startswith("linux"):
                try:
                    for ln in Path("/etc/os-release").read_text(encoding="utf-8", errors="ignore").splitlines():
                        if ln.startswith("PRETTY_NAME="):
                            os_pretty = ln.split("=", 1)[1].strip().strip('"')
                            break
                except OSError:
                    pass
            de = os.environ.get("XDG_CURRENT_DESKTOP") or ("Windows Shell" if sys.platform == "win32" else "Linux Desktop")
            sess = os.environ.get("XDG_SESSION_TYPE") or ("win32" if sys.platform == "win32" else "x11")
            self._identity = {
                "hostname": platform.node() or os.environ.get("COMPUTERNAME") or "localhost",
                "user": os.environ.get("USERNAME") or os.environ.get("USER") or "user",
                "os_pretty": os_pretty,
                "desktop_env": de,
                "session_type": sess,
                "arch": platform.machine(),
                "kernel": platform.release(),
            }
        return {
            "battery_pct": bat_pct,
            "on_battery": on_bat,
            "os": self._identity["os_pretty"],
            "hostname": self._identity["hostname"],
            "user": self._identity["user"],
            "desktop_env": self._identity["desktop_env"],
            "session_type": self._identity["session_type"],
            "arch": self._identity["arch"],
            "kernel": self._identity["kernel"],
            "top_cpu": self._cached_top["top_cpu"],
            "top_ram": self._cached_top["top_ram"],
            "process_count": metric_entry(
                self._cached_top["process_count"],
                "count",
                "proc" if sys.platform != "win32" else "psapi:GetPerformanceInfo",
                self._cached_top["process_count"] is not None,
                ts,
            ),
            "zombie_processes": metric_entry(
                self._cached_top["zombies"],
                "count",
                "/proc",
                self._cached_top["zombies"] is not None,
                ts,
            ),
        }


# ---------------------------------------------------------------------------
# Engine + Async Runner
# ---------------------------------------------------------------------------

class _TelemetryRunnable(QRunnable):
    def __init__(self, engine: "TelemetryEngine") -> None:
        super().__init__()
        self._engine = engine

    def run(self) -> None:
        try:
            snap = self._engine.collect_once()
            self._engine._deliver_async(snap)
        except Exception as exc:
            logger.debug("Telemetry worker error: %s", exc)
        finally:
            self._engine._mark_idle()


class TelemetryEngine(QObject):
    """Independent asynchronous telemetry collector with thread-safe snapshots."""

    snapshot_ready = Signal(dict)

    def __init__(
        self,
        linux_proc: Path = Path("/proc"),
        linux_sys: Path = Path("/sys"),
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._cpu = CpuCollector(linux_proc, linux_sys)
        self._gpu = GpuCollector(linux_sys)
        self._mem = MemoryCollector(linux_proc)
        self._net = NetworkCollector(linux_proc, linux_sys)
        self._storage = StorageCollector(linux_proc)
        self._health = ProcessAndHealthCollector(linux_proc)
        self._lock = threading.Lock()
        self._busy = False
        self._latest: dict[str, Any] | None = None
        self._pool = QThreadPool.globalInstance()

    @staticmethod
    def _win32_system_counters() -> tuple[int | None, int | None, int | None, int | None, int | None, int | None]:
        """Return (proc_count, thread_count, cache_mb, ctx_switches, io_read_bytes, io_write_bytes)."""
        if sys.platform != "win32":
            return None, None, None, None, None, None
        p_cnt = t_cnt = cache_mb = ctx_sw = io_r = io_w = None
        try:
            pi = _PERFORMANCE_INFO()
            pi.cb = ctypes.sizeof(pi)
            if ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(pi), pi.cb):
                p_cnt = int(pi.ProcessCount)
                t_cnt = int(pi.ThreadCount)
                cache_mb = int((pi.SystemCache * pi.PageSize) // (1024 * 1024))
        except Exception:
            pass
        try:
            buf = ctypes.create_string_buffer(512)
            ret = ctypes.c_ulong(0)
            if ctypes.windll.ntdll.NtQuerySystemInformation(2, buf, 512, ctypes.byref(ret)) == 0:
                spi = _SYS_PERF_INFO.from_buffer_copy(buf[: ctypes.sizeof(_SYS_PERF_INFO)])
                ctx_sw = int(spi.ContextSwitches)
                io_r = int(spi.IoReadTransferCount)
                io_w = int(spi.IoWriteTransferCount)
        except Exception:
            pass
        return p_cnt, t_cnt, cache_mb, ctx_sw, io_r, io_w

    def collect_once(self) -> dict[str, Any]:
        """Synchronously collect one complete telemetry snapshot."""
        ts = time.time()
        with self._lock:
            p_cnt, t_cnt, cache_mb, ctx_sw, io_r, io_w = self._win32_system_counters()
            snap = {
                "timestamp": ts,
                "cpu": self._cpu.collect(ts, (p_cnt, t_cnt, ctx_sw)),
                "gpu": self._gpu.collect(ts),
                "memory": self._mem.collect(ts, cache_mb),
                "network": self._net.collect(ts),
                "storage": self._storage.collect(ts, (io_r, io_w)),
                "system": self._health.collect(ts, p_cnt),
            }
            self._latest = snap
            return snap

    def request_async(self) -> None:
        """Dispatch non-blocking collection on QThreadPool (drops overlapping triggers)."""
        if self._busy:
            return
        self._busy = True
        self._pool.start(_TelemetryRunnable(self))

    def _mark_idle(self) -> None:
        self._busy = False

    def _deliver_async(self, snap: dict[str, Any]) -> None:
        self.snapshot_ready.emit(snap)

    def latest(self) -> dict[str, Any] | None:
        return self._latest

    @staticmethod
    def to_lively_snapshot(snap: dict[str, Any]) -> dict[str, Any]:
        """Convert rich NOVA snapshot into Lively-compatible flat telemetry dictionary."""
        cpu = snap["cpu"]
        gpu = snap["gpu"]
        mem = snap["memory"]
        net = snap["network"]
        sys_info = snap["system"]
        return {
            "NameCpu": cpu["name"],
            "CurrentCpu": float(cpu["utilization"]["value"] or 0.0),
            "NameGpu": gpu["name"],
            "CurrentGpu3D": float(gpu["utilization"]["value"] or 0.0),
            "TotalMemory": int(mem["total_mb"]["value"] or 0),
            "MemoryAvailable": int(mem["available_mb"]["value"] or 0),
            "CurrentMemory": float(mem["percent"]["value"] or 0.0),
            "CurrentNetDown": float(net["down_bps"]["value"] or 0.0),
            "CurrentNetUp": float(net["up_bps"]["value"] or 0.0),
            "Battery": bool(sys_info["on_battery"]["value"]),
            "Os": os.name,
        }
