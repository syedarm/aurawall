#!/usr/bin/env bash
set -u

# Non-destructive Kali Linux / Linux System Audit for NOVA Wallpaper (AuraWall)
# Never modifies system files or installs packages.
REPORT="${1:-kali-compatibility-report.md}"

has() { command -v "$1" >/dev/null 2>&1; }

{
  echo "# NOVA Wallpaper — Kali / Linux System Diagnostic Report"
  echo ""
  echo "Generated: $(date -Iseconds 2>/dev/null || date)"
  echo ""
  echo "## 1. OS & Desktop Environment"
  echo '```'
  [ -f /etc/os-release ] && cat /etc/os-release || echo "No /etc/os-release"
  uname -a
  echo "XDG_CURRENT_DESKTOP=${XDG_CURRENT_DESKTOP:-unset}"
  echo "XDG_SESSION_TYPE=${XDG_SESSION_TYPE:-unset}"
  echo "DISPLAY=${DISPLAY:-unset}"
  echo "WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-unset}"
  has wmctrl && wmctrl -m 2>/dev/null || true
  has loginctl && loginctl session-status 2>/dev/null | head -n 15 || true
  echo '```'
  echo ""
  echo "## 2. Displays & Multi-Monitor"
  echo '```'
  if [ "${XDG_SESSION_TYPE:-}" = "x11" ] || [ -n "${DISPLAY:-}" ]; then
    has xrandr && xrandr --query 2>/dev/null || echo "xrandr not installed"
  else
    echo "Non-X11 session (${XDG_SESSION_TYPE:-unknown})"
  fi
  echo '```'
  echo ""
  echo "## 3. GPU, Drivers, OpenGL & Vulkan"
  echo '```'
  has lspci && lspci | grep -iE "vga|3d|display" || echo "lspci not available"
  has lsmod && lsmod | grep -iE "nvidia|nouveau|i915|amdgpu|radeon" || echo "no GPU kernel modules matched"
  has nvidia-smi && nvidia-smi -L 2>/dev/null || echo "nvidia-smi not active"
  has glxinfo && glxinfo -B 2>/dev/null || echo "glxinfo not installed (mesa-utils)"
  has vulkaninfo && vulkaninfo --summary 2>/dev/null | head -n 30 || echo "vulkaninfo not installed"
  echo '```'
  echo ""
  echo "## 4. XFCE / Desktop Wallpaper State"
  echo '```'
  pgrep -a xfdesktop 2>/dev/null || echo "xfdesktop not running"
  if has xfconf-query; then
    xfconf-query -c xfce4-desktop -l 2>/dev/null | grep -E "last-image|image-style" | head -n 20 || true
  fi
  echo '```'
  echo ""
  echo "## 5. GStreamer Codecs & Multimedia"
  echo '```'
  has ffmpeg && ffmpeg -version | head -n 2 || echo "ffmpeg missing"
  if has gst-inspect-1.0; then
    for plug in playbin qtdemux matroskademux avdec_h264 avdec_h265 vp9dec dav1ddec; do
      if gst-inspect-1.0 "$plug" >/dev/null 2>&1; then
        echo "[OK] gst plugin: $plug"
      else
        echo "[MISSING] gst plugin: $plug"
      fi
    done
  else
    echo "gst-inspect-1.0 not installed"
  fi
  echo '```'
  echo ""
  echo "## 6. Memory & Disk"
  echo '```'
  free -h
  df -h "$HOME"
  echo '```'
} > "$REPORT"

echo "Audit saved to: $REPORT"
