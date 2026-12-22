#!/usr/bin/env bash
set -euo pipefail

# Installer for Kali Linux (XFCE), Ubuntu (GNOME), and Linux Mint (Cinnamon)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
INSTALL_DIR="$HOME/.local/share/aurawall"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
AUTOSTART_DIR="$HOME/.config/autostart"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

echo "[1/5] Installing Linux system dependencies (requires sudo)..."
sudo apt-get update
sudo apt-get install -y \
  python3 python3-venv python3-pip \
  x11-utils wmctrl ffmpeg libxss1 xprintidle \
  libpulse0 pulseaudio-utils libasound2-plugins gstreamer1.0-libav gstreamer1.0-plugins-good \
  libxcb-cursor0 libgl1 libegl1 libxkbcommon-x11-0 libnss3 libdbus-1-3

echo "[2/5] Copying AuraWall to $INSTALL_DIR..."
if [ -x "$INSTALL_DIR/.venv/bin/python" ] && [ -f "$INSTALL_DIR/main.py" ]; then
  "$INSTALL_DIR/.venv/bin/python" "$INSTALL_DIR/main.py" --quit >/dev/null 2>&1 || true
  sleep 0.4
fi
mkdir -p "$INSTALL_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$AUTOSTART_DIR" "$ICON_DIR"
cp -r "$REPO_ROOT/aurawall" "$INSTALL_DIR/"
cp "$REPO_ROOT/main.py" "$REPO_ROOT/requirements.txt" "$INSTALL_DIR/"
cp "$SCRIPT_DIR/aurawall.svg" "$ICON_DIR/aurawall.svg"

echo "[3/5] Setting up Python virtual environment..."
python3 -m venv "$INSTALL_DIR/.venv"
"$INSTALL_DIR/.venv/bin/pip" install --upgrade pip
"$INSTALL_DIR/.venv/bin/pip" install -r "$INSTALL_DIR/requirements.txt"

echo "[4/5] Creating detached background launcher and desktop entry..."
cat > "$BIN_DIR/aurawall" <<EOF
#!/usr/bin/env bash
PY="$INSTALL_DIR/.venv/bin/python"
ENTRY="$INSTALL_DIR/main.py"
for arg in "\$@"; do
  case "\$arg" in
    --foreground|-h|--help|--stop|--quit|--pause|--resume|--on|--off|--screensaver|--apply|--setprop|--restart)
      exec "\$PY" "\$ENTRY" "\$@"
      ;;
  esac
done
# Detach cleanly so closing the terminal keeps live wallpaper running in background
nohup "\$PY" "\$ENTRY" "\$@" >/dev/null 2>&1 </dev/null &
disown 2>/dev/null || true
EOF
chmod +x "$BIN_DIR/aurawall"

cat > "$DESKTOP_DIR/aurawall.desktop" <<EOF
[Desktop Entry]
Version=1.0
Name=NOVA Wallpaper
Comment=Lively-compatible 3D & live wallpaper engine for Linux
Exec=$BIN_DIR/aurawall
Icon=$ICON_DIR/aurawall.svg
Terminal=false
Type=Application
Categories=Utility;DesktopSettings;Settings;
Keywords=wallpaper;live;3d;background;nova;aurawall;
StartupNotify=false
EOF
chmod 755 "$DESKTOP_DIR/aurawall.desktop"

echo "[5/5] Enabling background startup on login & refreshing desktop menu..."
cat > "$AUTOSTART_DIR/aurawall.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=NOVA Wallpaper
Comment=NOVA Wallpaper Background Wallpaper Engine
Exec=$INSTALL_DIR/.venv/bin/python $INSTALL_DIR/main.py --minimized
Icon=$ICON_DIR/aurawall.svg
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
chmod 755 "$AUTOSTART_DIR/aurawall.desktop"
update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true

echo "AuraWall installed! Run 'aurawall' (closing the window or terminal keeps your wallpaper running in background)."
