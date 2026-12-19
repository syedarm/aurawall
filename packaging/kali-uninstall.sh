#!/usr/bin/env bash
set -euo pipefail

# Clean user-space uninstaller for Kali Linux / Ubuntu / Mint
INSTALL_DIR="$HOME/.local/share/aurawall"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
AUTOSTART_DIR="$HOME/.config/autostart"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

echo "Stopping running NOVA Wallpaper / AuraWall instances..."
if [ -x "$INSTALL_DIR/.venv/bin/python" ] && [ -f "$INSTALL_DIR/main.py" ]; then
  "$INSTALL_DIR/.venv/bin/python" "$INSTALL_DIR/main.py" --quit 2>/dev/null || true
fi
pkill -f "$INSTALL_DIR/main.py" 2>/dev/null || true

echo "Removing user-space launchers and application files..."
rm -rf "$INSTALL_DIR"
rm -f "$BIN_DIR/aurawall" "$BIN_DIR/nova-wallpaper"
rm -f "$DESKTOP_DIR/aurawall.desktop"
rm -f "$AUTOSTART_DIR/aurawall.desktop"
rm -f "$ICON_DIR/aurawall.svg"

if [ -f "$HOME/.config/aurawall/xfce_backup.txt" ] && command -v xfconf-query >/dev/null 2>&1; then
  echo "Restoring original XFCE desktop wallpaper settings..."
  while IFS='=' read -r prop val; do
    [ -n "$prop" ] && [ -n "$val" ] && xfconf-query -c xfce4-desktop -p "$prop" -s "$val" 2>/dev/null || true
  done < "$HOME/.config/aurawall/xfce_backup.txt"
fi

echo "Uninstall complete. User database/downloads in ~/.config/aurawall were preserved (delete manually if desired)."
