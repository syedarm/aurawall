#!/usr/bin/env bash
set -u

echo "Checking NOVA Wallpaper dependencies on $(uname -s)..."

check_bin() {
  local bin="$1"
  local pkg="$2"
  if command -v "$bin" >/dev/null 2>&1; then
    echo "  [OK]      $bin"
  else
    echo "  [MISSING] $bin (apt package: $pkg)"
  fi
}

check_bin python3 "python3"
check_bin xprop "x11-utils"
check_bin wmctrl "wmctrl"
check_bin xrandr "x11-xserver-utils"
check_bin ffmpeg "ffmpeg"
check_bin ffprobe "ffmpeg"
check_bin glxinfo "mesa-utils"
check_bin gst-inspect-1.0 "gstreamer1.0-tools"
check_bin pactl "pulseaudio-utils"
check_bin xprintidle "xprintidle"

echo ""
echo "Checking Python venv module:"
if python3 -m venv --help >/dev/null 2>&1; then
  echo "  [OK]      python3-venv"
else
  echo "  [MISSING] python3-venv"
fi
