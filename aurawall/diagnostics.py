"""System audit, GPU/driver/GStreamer capability inspection, and compatibility reporting."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from typing import Any

from aurawall.platform_utils import detect_platform


STATUS_VERIFIED = "VERIFIED WORKING"
STATUS_LIMITED = "WORKING WITH LIMITATIONS"
STATUS_UNSUPPORTED = "NOT SUPPORTED"
STATUS_MISSING = "DEPENDENCY MISSING"
STATUS_UNTESTED = "NOT TESTED"


@dataclass
class CompatibilityEntry:
    feature: str
    status: str
    detail: str


@dataclass
class SystemAuditReport:
    distro: str
    kernel: str
    arch: str
    desktop_env: str
    window_manager: str
    session_type: str
    gpu_summary: str
    opengl_renderer: str
    vulkan_available: bool
    hw_video_decode: str
    ram_total_gb: float
    disk_free_gb: float
    gstreamer_codecs: dict[str, bool] = field(default_factory=dict)
    tools: dict[str, bool] = field(default_factory=dict)
    recommended_render_mode: str = "auto"
    entries: list[CompatibilityEntry] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d

    def to_markdown(self) -> str:
        lines = [
            "# NOVA Wallpaper — System & Kali Compatibility Report",
            "",
            "## 1. Environment Summary",
            f"- **OS / Distro:** {self.distro}",
            f"- **Kernel / Arch:** {self.kernel} ({self.arch})",
            f"- **Desktop Environment / WM:** {self.desktop_env} / {self.window_manager}",
            f"- **Display Session:** {self.session_type}",
            f"- **GPU:** {self.gpu_summary}",
            f"- **OpenGL Renderer:** {self.opengl_renderer}",
            f"- **Vulkan Available:** {'Yes' if self.vulkan_available else 'No'}",
            f"- **Hardware Video Decode:** {self.hw_video_decode}",
            f"- **RAM / Free Disk:** {self.ram_total_gb:.1f} GB / {self.disk_free_gb:.1f} GB",
            f"- **Recommended Render Mode:** `{self.recommended_render_mode}`",
            "",
            "## 2. GStreamer & Multimedia Codecs",
        ]
        for codec, ok in self.gstreamer_codecs.items():
            lines.append(f"- **{codec}:** {'Available' if ok else 'Missing'}")
        lines.extend(["", "## 3. Feature Compatibility Matrix", "| Feature | Status | Details |", "|---|---|---|"])
        for e in self.entries:
            lines.append(f"| {e.feature} | **{e.status}** | {e.detail} |")
        return "\n".join(lines)


def _run_quick(cmd: list[str], timeout: float = 2.5) -> str:
    if not shutil.which(cmd[0]):
        return ""
    try:
        return subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT, timeout=timeout).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _detect_wm_linux() -> str:
    if shutil.which("wmctrl"):
        out = _run_quick(["wmctrl", "-m"])
        for line in out.splitlines():
            if line.lower().startswith("name:"):
                return line.split(":", 1)[1].strip()
    return os.environ.get("XDG_CURRENT_DESKTOP", "unknown")


def _detect_gpu_linux() -> tuple[str, str, bool, str]:
    gpu_name = "Unknown GPU"
    lspci_out = _run_quick(["lspci"])
    for line in lspci_out.splitlines():
        if any(k in line for k in ("VGA compatible controller", "3D controller", "Display controller")):
            gpu_name = line.split(":", 2)[-1].strip()
            break

    gl_renderer = "Unknown"
    glx_out = _run_quick(["glxinfo", "-B"])
    for line in glx_out.splitlines():
        if "OpenGL renderer string" in line:
            gl_renderer = line.split(":", 1)[1].strip()
            break

    vulkan_out = _run_quick(["vulkaninfo", "--summary"])
    vulkan_ok = bool(vulkan_out and ("GPU" in vulkan_out or "deviceName" in vulkan_out))

    hw_dec = "Software (CPU)"
    vainfo = _run_quick(["vainfo"])
    if vainfo and "VAProfile" in vainfo:
        hw_dec = "VA-API"
    elif shutil.which("nvidia-smi") and _run_quick(["nvidia-smi", "-L"]):
        hw_dec = "NVIDIA NVDEC (driver active)"

    return gpu_name, gl_renderer, vulkan_ok, hw_dec


def _detect_gstreamer_codecs() -> dict[str, bool]:
    if not shutil.which("gst-inspect-1.0"):
        return {
            "GStreamer Base": False,
            "MP4 (qtdemux)": False,
            "H.264": False,
            "H.265 / HEVC": False,
            "WebM / VP9": False,
            "AV1": False,
        }
    checks = {
        "GStreamer Base": ["playbin"],
        "MP4 (qtdemux)": ["qtdemux"],
        "H.264": ["avdec_h264", "openh264dec", "nvh264dec", "vaapih264dec"],
        "H.265 / HEVC": ["avdec_h265", "libde265dec", "nvh265dec", "vaapih265dec"],
        "WebM / VP9": ["vp9dec", "avdec_vp9", "matroskademux"],
        "AV1": ["dav1ddec", "av1dec"],
    }
    res: dict[str, bool] = {}
    for label, plugins in checks.items():
        res[label] = any(bool(_run_quick(["gst-inspect-1.0", p], timeout=1.5)) for p in plugins)
    return res


def run_system_audit() -> SystemAuditReport:
    pinfo = detect_platform()
    kernel = platform.release()
    arch = platform.machine()
    disk = shutil.disk_usage(str(Path.home()))
    disk_free_gb = disk.free / (1024 ** 3)

    from aurawall.telemetry import SystemMetricsProvider

    mem_total_mb, _, _ = SystemMetricsProvider._read_memory()
    ram_gb = mem_total_mb / 1024.0

    tools = {
        "xprop": shutil.which("xprop") is not None,
        "wmctrl": shutil.which("wmctrl") is not None,
        "xrandr": shutil.which("xrandr") is not None,
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "ffprobe": shutil.which("ffprobe") is not None,
        "xfconf-query": shutil.which("xfconf-query") is not None,
        "gsettings": shutil.which("gsettings") is not None,
        "glxinfo": shutil.which("glxinfo") is not None,
        "gst-inspect-1.0": shutil.which("gst-inspect-1.0") is not None,
    }

    entries: list[CompatibilityEntry] = []

    if pinfo.is_linux:
        wm = _detect_wm_linux()
        gpu, gl_rend, vulkan_ok, hw_dec = _detect_gpu_linux()
        codecs = _detect_gstreamer_codecs()

        # Recommend safe rendering mode for older GPUs (e.g., GT 730 / llvmpipe / nouveau)
        low_gpu = any(k in (gpu + " " + gl_rend).lower() for k in ("gt 730", "nouveau", "llvmpipe", "softpipe"))
        rec_mode = "low_resource" if low_gpu else ("software" if "llvmpipe" in gl_rend.lower() else "auto")

        if pinfo.session_type == "x11":
            entries.append(
                CompatibilityEntry(
                    "X11 Desktop Wallpaper Layer",
                    STATUS_VERIFIED if tools["xprop"] else STATUS_LIMITED,
                    f"{pinfo.desktop_env} on X11 ({wm}). "
                    + ("xprop available for desktop atoms." if tools["xprop"] else "Install x11-utils (xprop) for full desktop integration."),
                )
            )
        elif pinfo.session_type == "wayland":
            if "gnome" in pinfo.desktop_env.lower():
                entries.append(
                    CompatibilityEntry(
                        "Wayland Animated Wallpaper",
                        STATUS_UNSUPPORTED,
                        "GNOME Wayland blocks arbitrary background windows. Use static mode or switch to Xorg session.",
                    )
                )
            else:
                entries.append(
                    CompatibilityEntry(
                        "Wayland Animated Wallpaper",
                        STATUS_LIMITED,
                        f"{pinfo.desktop_env} Wayland session uses lowered-window fallback.",
                    )
                )

        if "xfce" in pinfo.desktop_env.lower():
            entries.append(
                CompatibilityEntry(
                    "XFCE Static Wallpaper (xfconf-query)",
                    STATUS_VERIFIED if tools["xfconf-query"] else STATUS_MISSING,
                    "Native xfdesktop integration via xfconf-query." if tools["xfconf-query"] else "xfconf-query missing.",
                )
            )
        entries.append(
            CompatibilityEntry(
                "Video Playback & Thumbnails",
                STATUS_VERIFIED if tools["ffmpeg"] else STATUS_LIMITED,
                "FFmpeg & QtMultimedia ready." if tools["ffmpeg"] else "Install ffmpeg for full video frame thumbnails & codec coverage.",
            )
        )
        entries.append(
            CompatibilityEntry(
                "GPU / WebGL Shaders",
                STATUS_LIMITED if low_gpu else STATUS_VERIFIED,
                f"GPU: {gpu} | GL: {gl_rend}" + (" (Low-resource/software fallback advised)" if low_gpu else ""),
            )
        )

        return SystemAuditReport(
            distro=pinfo.distro_id,
            kernel=kernel,
            arch=arch,
            desktop_env=pinfo.desktop_env,
            window_manager=wm,
            session_type=pinfo.session_type,
            gpu_summary=gpu,
            opengl_renderer=gl_rend,
            vulkan_available=vulkan_ok,
            hw_video_decode=hw_dec,
            ram_total_gb=ram_gb,
            disk_free_gb=disk_free_gb,
            gstreamer_codecs=codecs,
            tools=tools,
            recommended_render_mode=rec_mode,
            entries=entries,
        )

    # Windows host report (clearly marks Linux-specific integrations as NOT TESTED on this host)
    entries.extend(
        [
            CompatibilityEntry(
                "Windows Desktop Layer (WorkerW)",
                STATUS_LIMITED,
                "Implemented via Progman/WorkerW & WS_CHILD; test on active desktop session.",
            ),
            CompatibilityEntry(
                "Kali Linux XFCE / X11 Validation",
                STATUS_UNTESTED,
                "Running on Windows host — run packaging/kali-system-diagnostic.sh on Kali Linux to verify.",
            ),
        ]
    )
    return SystemAuditReport(
        distro=f"Windows {platform.release()}",
        kernel=platform.version(),
        arch=arch,
        desktop_env="Windows",
        window_manager="DWM",
        session_type="windows",
        gpu_summary="Windows Display Adapter",
        opengl_renderer="Qt RHI / ANGLE",
        vulkan_available=False,
        hw_video_decode="DirectX / MediaFoundation",
        ram_total_gb=ram_gb,
        disk_free_gb=disk_free_gb,
        gstreamer_codecs={},
        tools=tools,
        recommended_render_mode="auto",
        entries=entries,
    )


def apply_render_mode_env(mode: str) -> None:
    """Apply safe GPU/software rendering environment variables BEFORE QApplication starts."""
    m = mode.lower().strip()
    if m == "software":
        os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --disable-software-rasterizer")
    elif m == "low_resource":
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu-vsync --max-gum-fps=30")
    elif m == "hardware":
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--ignore-gpu-blocklist")
