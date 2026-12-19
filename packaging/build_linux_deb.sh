#!/usr/bin/env bash
set -euo pipefail

# Build a .deb package for Kali Linux, Ubuntu, and Linux Mint
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
PKG_NAME="aurawall"
VERSION="1.2.0"
ARCH="all"
BUILD_ROOT="$REPO_ROOT/dist/deb/${PKG_NAME}_${VERSION}_${ARCH}"

rm -rf "$BUILD_ROOT"
mkdir -p "$BUILD_ROOT/DEBIAN"
mkdir -p "$BUILD_ROOT/opt/aurawall"
mkdir -p "$BUILD_ROOT/usr/bin"
mkdir -p "$BUILD_ROOT/usr/share/applications"
mkdir -p "$BUILD_ROOT/etc/xdg/autostart"
mkdir -p "$BUILD_ROOT/usr/share/icons/hicolor/scalable/apps"

cp -r "$REPO_ROOT/aurawall" "$BUILD_ROOT/opt/aurawall/"
cp "$REPO_ROOT/main.py" "$REPO_ROOT/requirements.txt" "$BUILD_ROOT/opt/aurawall/"
cp "$SCRIPT_DIR/aurawall.svg" "$BUILD_ROOT/usr/share/icons/hicolor/scalable/apps/aurawall.svg"

cat > "$BUILD_ROOT/DEBIAN/control" <<EOF
Package: $PKG_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Depends: python3 (>= 3.10), python3-venv, python3-pip, x11-utils, wmctrl, ffmpeg, libxss1, libxcb-cursor0, libgl1, libegl1, libxkbcommon-x11-0, libnss3, libdbus-1-3
Maintainer: AuraWall <support@aurawall.local>
Description: Lively-compatible live wallpaper engine for Kali Linux, Ubuntu, and Linux Mint.
 Runs continuously in background behind desktop icons. Supports video, GIF, WebGL/HTML5,
 LivelyProperties customization, audio spectrum, screensaver mode, and multi-monitor layouts.
EOF

cat > "$BUILD_ROOT/DEBIAN/postinst" <<'EOF'
#!/usr/bin/env bash
set -e
if [ ! -d /opt/aurawall/.venv ]; then
  python3 -m venv /opt/aurawall/.venv
fi
/opt/aurawall/.venv/bin/pip install --upgrade pip
/opt/aurawall/.venv/bin/pip install -r /opt/aurawall/requirements.txt
EOF
chmod 755 "$BUILD_ROOT/DEBIAN/postinst"

cat > "$BUILD_ROOT/DEBIAN/prerm" <<'EOF'
#!/usr/bin/env bash
set -e
rm -rf /opt/aurawall/.venv
EOF
chmod 755 "$BUILD_ROOT/DEBIAN/prerm"

cat > "$BUILD_ROOT/usr/bin/aurawall" <<'EOF'
#!/usr/bin/env bash
PY="/opt/aurawall/.venv/bin/python"
ENTRY="/opt/aurawall/main.py"
for arg in "$@"; do
  case "$arg" in
    --foreground|-h|--help|--stop|--quit|--pause|--resume|--screensaver|--apply|--setprop)
      exec "$PY" "$ENTRY" "$@"
      ;;
  esac
done
nohup "$PY" "$ENTRY" "$@" >/dev/null 2>&1 </dev/null &
disown 2>/dev/null || true
EOF
chmod 755 "$BUILD_ROOT/usr/bin/aurawall"

cat > "$BUILD_ROOT/usr/share/applications/aurawall.desktop" <<'EOF'
[Desktop Entry]
Name=AuraWall
Comment=Lively-compatible live wallpaper engine for Linux
Exec=/usr/bin/aurawall
Icon=aurawall
Terminal=false
Type=Application
Categories=Utility;DesktopSettings;
EOF

cat > "$BUILD_ROOT/etc/xdg/autostart/aurawall.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=AuraWall
Comment=AuraWall Background Wallpaper Engine
Exec=/opt/aurawall/.venv/bin/python /opt/aurawall/main.py --minimized
Icon=aurawall
Terminal=false
X-GNOME-Autostart-enabled=true
EOF

dpkg-deb --build "$BUILD_ROOT"
echo "Built package: ${BUILD_ROOT}.deb"
