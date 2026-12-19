# AuraWall — Cross-Platform Live Wallpaper Engine

AuraWall is a lightweight, open-source live wallpaper software built for **Windows 10/11**, **Kali Linux (XFCE)**, **Ubuntu (GNOME Xorg / Wayland)**, and **Linux Mint (Cinnamon)**.

## Features
- **Video Wallpapers**: `.mp4`, `.webm`, `.mkv`, `.avi`, `.mov` with looping, volume control, and playback speed.
- **Animated GIF / WebP**: Smooth full-screen scaled playback.
- **Interactive HTML5 / WebGL / Canvas Wallpapers**: Includes 3 built-in scenes (*Matrix Rain*, *Aurora Waves*, *Cyber Grid*).
- **OS-Native Desktop Embedding**:
  - **Windows**: `Progman` / `WorkerW` embedding (renders behind desktop icons) + automatic pause when a fullscreen app/game is active.
  - **Linux (Kali / Ubuntu / Mint)**: X11 `_NET_WM_WINDOW_TYPE_DESKTOP` + `xprop`/`wmctrl` desktop-layer placement, plus Wayland-aware fallback.
- **Multi-Monitor Support**: Apply to all monitors or pick individual displays.
- **System Tray**: Minimize to tray, quick Pause/Resume, Stop All, and Quit.

## Quick Start (Windows)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

To build a standalone Windows executable (`dist\AuraWall\AuraWall.exe`):
```powershell
.\packaging\build_windows.ps1
```

## Quick Start (Kali Linux, Ubuntu, Linux Mint)
Run the automated installer:
```bash
chmod +x packaging/install_linux.sh
./packaging/install_linux.sh
aurawall
```

Or build a `.deb` package:
```bash
chmod +x packaging/build_linux_deb.sh
./packaging/build_linux_deb.sh
sudo apt install ./dist/deb/aurawall_1.0.0_all.deb
```

> **Ubuntu Wayland Note:** GNOME on Wayland restricts third-party apps from rendering behind desktop icons. On Ubuntu, select **"Ubuntu on Xorg"** at the login screen for full behind-icons desktop embedding. Kali Linux (XFCE) and Linux Mint (Cinnamon) use X11 by default and work out of the box.
