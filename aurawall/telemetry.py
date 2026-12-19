"""Cross-platform system metrics, battery detection, and audio spectrum provider."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import math
import os
from pathlib import Path
import platform
import struct
import sys
import time
from typing import Any


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", wintypes.BYTE),
        ("BatteryFlag", wintypes.BYTE),
        ("BatteryLifePercent", wintypes.BYTE),
        ("SystemStatusFlag", wintypes.BYTE),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", wintypes.DWORD),
        ("dwHighDateTime", wintypes.DWORD),
    ]


def is_on_battery() -> bool:
    """Return True if the system is currently running on battery power."""
    if sys.platform == "win32":
        try:
            status = _SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
                # ACLineStatus: 0 = offline (battery), 1 = online, 255 = unknown
                # BatteryFlag: 128 = no system battery
                if status.BatteryFlag == 128 or status.ACLineStatus == 255:
                    return False
                return status.ACLineStatus == 0
        except Exception:
            return False

    if sys.platform.startswith("linux"):
        ps_dir = Path("/sys/class/power_supply")
        if ps_dir.exists():
            try:
                for entry in ps_dir.iterdir():
                    status_file = entry / "status"
                    if status_file.exists():
                        val = status_file.read_text(encoding="utf-8", errors="ignore").strip().lower()
                        if val == "discharging":
                            return True
            except OSError:
                pass
    return False


class SystemMetricsProvider:
    """Collects cross-platform CPU, memory, and network stats matching Lively's schema."""

    def __init__(self) -> None:
        self._prev_cpu: tuple[int, int] | None = None
        self._prev_net: tuple[float, int, int] | None = None
        self._cpu_name = self._detect_cpu_name()

    @staticmethod
    def _detect_cpu_name() -> str:
        if sys.platform.startswith("linux"):
            cpuinfo = Path("/proc/cpuinfo")
            if cpuinfo.exists():
                for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.lower().startswith("model name"):
                        return line.split(":", 1)[1].strip()
        return platform.processor() or platform.machine() or "CPU"

    def _read_cpu_percent(self) -> float:
        if sys.platform == "win32":
            try:
                idle_ft, kernel_ft, user_ft = _FILETIME(), _FILETIME(), _FILETIME()
                ok = ctypes.windll.kernel32.GetSystemTimes(
                    ctypes.byref(idle_ft), ctypes.byref(kernel_ft), ctypes.byref(user_ft)
                )
                if not ok:
                    return 0.0
                idle = (idle_ft.dwHighDateTime << 32) | idle_ft.dwLowDateTime
                kernel = (kernel_ft.dwHighDateTime << 32) | kernel_ft.dwLowDateTime
                user = (user_ft.dwHighDateTime << 32) | user_ft.dwLowDateTime
                total = kernel + user
                if self._prev_cpu is None:
                    self._prev_cpu = (idle, total)
                    return 0.0
                prev_idle, prev_total = self._prev_cpu
                self._prev_cpu = (idle, total)
                dt_total = total - prev_total
                dt_idle = idle - prev_idle
                if dt_total <= 0:
                    return 0.0
                return round(max(0.0, min(100.0, (dt_total - dt_idle) * 100.0 / dt_total)), 1)
            except Exception:
                return 0.0

        if sys.platform.startswith("linux"):
            stat_file = Path("/proc/stat")
            if stat_file.exists():
                try:
                    line = stat_file.read_text(encoding="utf-8").splitlines()[0]
                    parts = [int(x) for x in line.split()[1:8]]
                    idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
                    total = sum(parts)
                    if self._prev_cpu is None:
                        self._prev_cpu = (idle, total)
                        return 0.0
                    prev_idle, prev_total = self._prev_cpu
                    self._prev_cpu = (idle, total)
                    dt_total = total - prev_total
                    dt_idle = idle - prev_idle
                    if dt_total <= 0:
                        return 0.0
                    return round(max(0.0, min(100.0, (dt_total - dt_idle) * 100.0 / dt_total)), 1)
                except (OSError, ValueError, IndexError):
                    return 0.0
        return 0.0

    @staticmethod
    def _read_memory() -> tuple[int, int, float]:
        """Return (total_mb, avail_mb, used_percent)."""
        if sys.platform == "win32":
            try:
                mem = _MEMORYSTATUSEX()
                mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                    total_mb = int(mem.ullTotalPhys // (1024 * 1024))
                    avail_mb = int(mem.ullAvailPhys // (1024 * 1024))
                    return total_mb, avail_mb, float(mem.dwMemoryLoad)
            except Exception:
                pass
            return 0, 0, 0.0

        if sys.platform.startswith("linux"):
            meminfo = Path("/proc/meminfo")
            if meminfo.exists():
                try:
                    vals: dict[str, int] = {}
                    for line in meminfo.read_text(encoding="utf-8").splitlines():
                        if ":" in line:
                            k, v = line.split(":", 1)
                            vals[k.strip()] = int(v.strip().split()[0])
                    total_kb = vals.get("MemTotal", 0)
                    avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
                    if total_kb > 0:
                        pct = round((total_kb - avail_kb) * 100.0 / total_kb, 1)
                        return total_kb // 1024, avail_kb // 1024, pct
                except (OSError, ValueError):
                    pass
        return 0, 0, 0.0

    def _read_network_bps(self) -> tuple[float, float]:
        """Return (down_bytes_per_sec, up_bytes_per_sec) on Linux (/proc/net/dev)."""
        if not sys.platform.startswith("linux"):
            return 0.0, 0.0
        net_dev = Path("/proc/net/dev")
        if not net_dev.exists():
            return 0.0, 0.0
        try:
            rx_total = 0
            tx_total = 0
            for line in net_dev.read_text(encoding="utf-8").splitlines()[2:]:
                if ":" not in line:
                    continue
                iface, rest = line.split(":", 1)
                if iface.strip() == "lo":
                    continue
                cols = rest.split()
                if len(cols) >= 10:
                    rx_total += int(cols[0])
                    tx_total += int(cols[8])
            now = time.monotonic()
            if self._prev_net is None:
                self._prev_net = (now, rx_total, tx_total)
                return 0.0, 0.0
            prev_t, prev_rx, prev_tx = self._prev_net
            self._prev_net = (now, rx_total, tx_total)
            dt = max(0.05, now - prev_t)
            return round(max(0.0, (rx_total - prev_rx) / dt), 1), round(max(0.0, (tx_total - prev_tx) / dt), 1)
        except (OSError, ValueError):
            return 0.0, 0.0

    def snapshot(self) -> dict[str, Any]:
        total_mb, avail_mb, mem_pct = self._read_memory()
        net_down, net_up = self._read_network_bps()
        return {
            "NameCpu": self._cpu_name,
            "CurrentCpu": self._read_cpu_percent(),
            "NameGpu": "System GPU",
            "CurrentGpu3D": 0.0,
            "TotalMemory": total_mb,
            "MemoryAvailable": avail_mb,
            "CurrentMemory": mem_pct,
            "CurrentNetDown": net_down,
            "CurrentNetUp": net_up,
            "Battery": is_on_battery(),
            "Os": os.name,
        }


class AudioSpectrumProvider:
    """Produces a 128-bin Lively-compatible audio spectrum (0.0 .. 1.0)."""

    BINS = 128

    def __init__(self) -> None:
        self._audio_source = None
        self._io_device = None
        self._smoothed = [0.0] * self.BINS
        self._loopback_name = ""
        self._init_loopback()

    def _init_loopback(self) -> None:
        """Open a loopback/monitor audio device if available (never opens regular mic unprompted)."""
        try:
            from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices

            keywords = ("monitor", "stereo mix", "loopback", "cable output", "what u hear")
            chosen = None
            for dev in QMediaDevices.audioInputs():
                desc = dev.description().lower()
                if any(k in desc for k in keywords):
                    chosen = dev
                    break

            if chosen is None:
                return

            fmt = QAudioFormat()
            fmt.setSampleRate(22050)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not chosen.isFormatSupported(fmt):
                fmt = chosen.preferredFormat()
            if fmt.sampleFormat() != QAudioFormat.SampleFormat.Int16:
                return

            self._loopback_name = chosen.description()
            self._audio_source = QAudioSource(chosen, fmt)
            self._io_device = self._audio_source.start()
        except Exception:
            self._audio_source = None
            self._io_device = None

    @property
    def loopback_device_name(self) -> str:
        return self._loopback_name

    def read_spectrum(self) -> list[float]:
        """Return 128 normalized spectrum bins in [0.0, 1.0]."""
        raw_bins = [0.0] * self.BINS

        if self._io_device is not None:
            try:
                data = bytes(self._io_device.readAll())
                if len(data) >= 512:
                    # Take latest 256 Int16 samples
                    chunk = data[-512:]
                    samples = [s / 32768.0 for s in struct.unpack("<256h", chunk)]
                    # Compute 16 Goertzel frequency bands, interpolate cleanly to 128 bins
                    n = len(samples)
                    bands = []
                    for b in range(16):
                        freq_bin = 1 + int((b / 15.0) ** 1.5 * (n // 2 - 2))
                        omega = 2.0 * math.pi * freq_bin / n
                        coeff = 2.0 * math.cos(omega)
                        q1 = 0.0
                        q2 = 0.0
                        for x in samples:
                            q0 = coeff * q1 - q2 + x
                            q2 = q1
                            q1 = q0
                        mag = math.sqrt(max(0.0, q1 * q1 + q2 * q2 - q1 * q2 * coeff)) / (n * 0.25)
                        bands.append(min(1.0, mag))

                    for i in range(self.BINS):
                        pos = (i / (self.BINS - 1)) * 15.0
                        lo = int(pos)
                        hi = min(15, lo + 1)
                        frac = pos - lo
                        raw_bins[i] = bands[lo] * (1.0 - frac) + bands[hi] * frac
            except Exception:
                pass

        for i in range(self.BINS):
            self._smoothed[i] = self._smoothed[i] * 0.65 + raw_bins[i] * 0.35
        return [round(v, 4) for v in self._smoothed]

    def stop(self) -> None:
        if self._audio_source is not None:
            try:
                self._audio_source.stop()
            except Exception:
                pass
            self._audio_source = None
            self._io_device = None
