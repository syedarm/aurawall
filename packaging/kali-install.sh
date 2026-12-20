#!/usr/bin/env bash
set -euo pipefail

# Safe User-Space Installer for Kali Linux, Linux Mint, and Ubuntu
# Installs only under ~/.local/ and ~/.config/ without touching Kali system configs.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
INSTALL_DIR="$HOME/.local/share/aurawall"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
AUTOSTART_DIR="$HOME/.config/autostart"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

echo "=== NOVA Wallpaper (AuraWall) — Kali / Linux User Installer ==="
"$SCRIPT_DIR/kali-dependency-check.sh" || true

echo ""
read -r -p "Install missing apt runtime packages (requires sudo, never modifies apt sources)? [y/N]: " ans
if [[ "${ans:-N}" =~ ^[Yy]$ ]]; then
  sudo apt-get update
  sudo apt-get install -y \
    python3 python3-venv python3-pip \
    x11-utils wmctrl ffmpeg libxss1 xprintidle \
    libpulse0 pulseaudio-utils libasound2-plugins gstreamer1.0-libav gstreamer1.0-plugins-good \
    libxcb-cursor0 libgl1 libegl1 libxkbcommon-x11-0 libnss3 libdbus-1-3
fi

echo "[1/4] Backing up existing XFCE desktop backdrop settings (if XFCE)..."
if command -v xfconf-query >/dev/null 2>&1; then
  mkdir -p "$HOME/.config/aurawall"
  if [ ! -f "$HOME/.config/aurawall/xfce_backup.txt" ]; then
    xfconf-query -c xfce4-desktop -l 2>/dev/null | grep "/last-image" | while read -r prop; do
      val="$(xfconf-query -c xfce4-desktop -p "$prop" 2>/dev/null || true)"
      echo "$prop=$val" >> "$HOME/.config/aurawall/xfce_backup.txt"
    done
  fi
fi

echo "[2/4] Copying files to $INSTALL_DIR..."
if [ -x "$INSTALL_DIR/.venv/bin/python" ] && [ -f "$INSTALL_DIR/main.py" ]; then
  "$INSTALL_DIR/.venv/bin/python" "$INSTALL_DIR/main.py" --quit >/dev/null 2>&1 || true
  sleep 0.4
fi
mkdir -p "$INSTALL_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$AUTOSTART_DIR" "$ICON_DIR"
cp -r "$REPO_ROOT/aurawall" "$INSTALL_DIR/"
cp "$REPO_ROOT/main.py" "$REPO_ROOT/requirements.txt" "$INSTALL_DIR/"
cp "$SCRIPT_DIR/aurawall.svg" "$ICON_DIR/aurawall.svg"
cp "$SCRIPT_DIR/aurawall.svg" "$ICON_DIR/nova-wallpaper.svg"

echo "[3/4] Setting up isolated Python virtualenv..."
python3 -m venv "$INSTALL_DIR/.venv"
"$INSTALL_DIR/.venv/bin/pip" install --upgrade pip
"$INSTALL_DIR/.venv/bin/pip" install -r "$INSTALL_DIR/requirements.txt"

echo "[4/4] Installing detached launchers & Applications Menu entry ('NOVA Wallpaper')..."
cp "$SCRIPT_DIR/kali-launch.sh" "$BIN_DIR/aurawall"
chmod +x "$BIN_DIR/aurawall"
ln -sf "$BIN_DIR/aurawall" "$BIN_DIR/nova-wallpaper"

cat > "$DESKTOP_DIR/aurawall.desktop" <<EOF
[Desktop Entry]
Version=1.0
Name=NOVA Wallpaper
GenericName=Live Wallpaper Engine
Comment=Next-generation 3D & live wallpaper engine for Linux
Exec=$BIN_DIR/aurawall
Icon=$ICON_DIR/aurawall.svg
Terminal=false
Type=Application
Categories=Utility;DesktopSettings;Settings;
Keywords=wallpaper;live;3d;background;nova;aurawall;lively;
StartupNotify=false
StartupWMClass=main.py
EOF
chmod 755 "$DESKTOP_DIR/aurawall.desktop"

cat > "$AUTOSTART_DIR/aurawall.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=NOVA Wallpaper
Comment=NOVA Wallpaper Background Engine
Exec=$INSTALL_DIR/.venv/bin/python $INSTALL_DIR/main.py --minimized
Icon=$ICON_DIR/aurawall.svg
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
chmod 755 "$AUTOSTART_DIR/aurawall.desktop"

update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true

echo ""
echo "Installation complete!"
echo "  - App Menu Entry installed: Search 'NOVA Wallpaper' in your Applications Menu!"
echo "Make sure ~/.local/bin is on your PATH, then run:  nova-wallpaper   (or: aurawall)"
echo "To run system audit:  $SCRIPT_DIR/kali-system-diagnostic.sh"
