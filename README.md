# AuraWall — Cross-Platform Live Wallpaper Engine

AuraWall is a lightweight, open-source, **Lively Wallpaper-compatible** live wallpaper software built for **Windows 10/11**, **Kali Linux (XFCE)**, **Ubuntu (GNOME Xorg / Wayland)**, and **Linux Mint (Cinnamon)**.

## Features
- **All Lively Wallpaper Media Types**:
  - **Videos**: `.mp4`, `.webm`, `.mkv`, `.avi`, `.mov`, `.m4v`, `.wmv` with looping, volume, speed, and scaling (`Fill`, `Fit`, `Stretch`).
  - **Animated GIF / WebP & Static Images**: `.gif`, `.webp`, `.png`, `.jpg`, `.jpeg`, `.bmp`.
  - **HTML5 / WebGL / GLSL Shaders**: Local HTML apps plus 4 built-in customizable scenes (*Matrix Rain*, *Aurora Waves*, *Cyber Grid*, *Audio & System HUD*).
  - **Web URLs, YouTube & Shadertoy**: Set any webpage, YouTube video link, or Shadertoy URL as a live wallpaper.
  - **Drag & Drop + `.zip` / `.lively` Import & Export**: Drop local media, folders, URLs, or Lively `.zip` packages directly onto the window.
- **Full `LivelyInfo.json` & `LivelyProperties.json` Customization**:
  - Auto-generates live customization menus (`slider`, `color`, `checkbox`, `dropdown`, `folderDropdown`, `textbox`, `button`, `label`) and calls `livelyPropertyListener(name, val)` in real time.
- **System Telemetry & Audio Reactivity**:
  - Pushes `livelySystemInformation` (CPU %, RAM, network stats) and 128-bin `livelyAudioListener` loopback audio spectrum to interactive wallpapers.
- **Multi-Monitor Layouts & Picture Adjustments**:
  - **Per Display**, **Duplicate**, and **Span Across All Monitors** layouts.
  - Live **Brightness**, **Contrast**, **Saturation**, **Hue Rotate**, and **Blur** adjustments, plus desktop **Mouse Interaction** toggle.
- **Smart Performance & Power Rules**:
  - Auto-pause on **Fullscreen Apps/Games**, **Maximized Windows**, **Battery Power**, and **Remote Desktop / SSH** sessions.
- **OS-Native Desktop Embedding**:
  - **Windows**: `Progman` / `WorkerW` embedding (Win10 & Win11 24H2-aware) with exact multi-monitor physical DPI bounds.
  - **Linux (Kali / Ubuntu / Mint)**: X11 `_NET_WM_WINDOW_TYPE_DESKTOP` + `xprop`/`wmctrl` desktop-layer placement, input passthrough, and Wayland fallback.

## Quick Start (Windows)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Build standalone `.exe`:
```powershell
.\packaging\build_windows.ps1
```

## Quick Start (Kali Linux, Ubuntu, Linux Mint)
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

## CLI Flags
```bash
aurawall --apply "builtin:matrix_rain" --setprop rainColor=#00F5D4 --setprop speed=3
aurawall --minimized
aurawall --pause
aurawall --stop
```

> **Ubuntu Wayland Note:** GNOME on Wayland restricts third-party apps from rendering behind desktop icons. On Ubuntu, select **"Ubuntu on Xorg"** at the login screen for full behind-icons desktop embedding. Kali Linux (XFCE) and Linux Mint (Cinnamon) use X11 by default.
