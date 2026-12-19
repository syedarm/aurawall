#!/usr/bin/env bash
set -euo pipefail

# Installer for Kali Linux (XFCE), Ubuntu (GNOME), and Linux Mint (Cinnamon)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
INSTALL_DIR="$HOME/.local/share/aurawall"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

echo "[1/4] Installing Linux system dependencies (requires sudo)..."
sudo apt-get update
sudo apt-get install -y \
  python3 python3-venv python3-pip \
  x11-utils wmctrl ffmpeg \
  libxcb-cursor0 libgl1 libegl1 libxkbcommon-x11-0 libnss3 libdbus-1-3

echo "[2/4] Copying AuraWall to $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR"
cp -r "$REPO_ROOT/aurawall" "$INSTALL_DIR/"
cp "$REPO_ROOT/main.py" "$REPO_ROOT/requirements.txt" "$INSTALL_DIR/"
cp "$SCRIPT_DIR/aurawall.svg" "$ICON_DIR/aurawall.svg"

echo "[3/4] Setting up Python virtual environment..."
python3 -m venv "$INSTALL_DIR/.venv"
"$INSTALL_DIR/.venv/bin/pip" install --upgrade pip
"$INSTALL_DIR/.venv/bin/pip" install -r "$INSTALL_DIR/requirements.txt"

echo "[4/4] Creating launcher and desktop entry..."
cat > "$BIN_DIR/aurawall" <<EOF
#!/usr/bin/env bash
exec "$INSTALL_DIR/.venv/bin/python" "$INSTALL_DIR/main.py" "\$@"
EOF
chmod +x "$BIN_DIR/aurawall"

cat > "$DESKTOP_DIR/aurawall.desktop" <<EOF
[Desktop Entry]
Name=AuraWall
Comment=Lively-compatible live wallpaper engine for Linux
Exec=$BIN_DIR/aurawall
Icon=aurawall
Terminal=false
Type=Application
Categories=Utility;DesktopSettings;
StartupNotify=false
EOF

echo "AuraWall installed! Run 'aurawall' or launch it from your Applications menu."
