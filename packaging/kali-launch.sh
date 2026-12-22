#!/usr/bin/env bash
set -u

INSTALL_DIR="$HOME/.local/share/aurawall"
PY="$INSTALL_DIR/.venv/bin/python"
ENTRY="$INSTALL_DIR/main.py"

if [ ! -x "$PY" ] || [ ! -f "$ENTRY" ]; then
  echo "NOVA Wallpaper is not installed in $INSTALL_DIR. Run ./packaging/kali-install.sh first." >&2
  exit 1
fi

for arg in "$@"; do
  case "$arg" in
    --foreground|-h|--help|--stop|--quit|--pause|--resume|--on|--off|--screensaver|--apply|--setprop|--restart)
      exec "$PY" "$ENTRY" "$@"
      ;;
  esac
done

nohup "$PY" "$ENTRY" "$@" >/dev/null 2>&1 </dev/null &
disown 2>/dev/null || true
