# NOVA Wallpaper (AuraWall) — Cross-Platform & Kali Linux Wallpaper Engine

**NOVA Wallpaper** (`aurawall` / `nova-wallpaper`) is a next-generation desktop live wallpaper ecosystem engineered for **Kali Linux (XFCE)**, **Linux Mint (Cinnamon)**, **Ubuntu (GNOME Xorg / Wayland)**, **Debian / Fedora / Arch**, and **Windows 10/11**.

## Key Capabilities
- **8 Built-in Interactive & 3D Scenes** (all customizable live via `LivelyProperties.json`):
  - *Neon Orbital 3D (GLSL)*, *Solar Horizon (Dynamic Day/Night)*, *Cyberpunk Neon Rain*, *Fluids & Particles*, *Audio & System HUD*, *Matrix Rain*, *Aurora Waves*, *Cyber Grid*.
- **All Wallpaper Formats**:
  - **Static**: `.jpg`, `.jpeg`, `.png`, `.webp`, `.avif` (with native DE adapters for XFCE, Cinnamon, GNOME, MATE, KDE Plasma + `feh`).
  - **Video & GIF**: `.mp4`, `.webm`, `.mkv`, `.avi`, `.mov`, `.gif` with looping, speed, volume, scaling (`Fill`/`Fit`/`Stretch`), and `ffprobe` metadata.
  - **Web / Shader / URLs**: Local HTML5/WebGL, YouTube, Shadertoy URLs, and Lively `.zip`/`.lively` packages.
- **Online Discover & Download Manager**: Search Wallhaven (SFW) by category, resolution (`1080p+`/`4K+`), and sorting with attribution/license preservation.
- **NOVA Wallpaper Studio**: Visual composer combining backdrops (gradient/image/video), particle systems (`constellation`/`fireflies`/`snow`/`rain`), HUD clock/date, and mouse glow.
- **SQLite Library & Scheduler**: Favorites, Collections, Recently Used, dominant color/resolution/FPS extraction, broken-file detection, and Day-Phase / HH:MM / Interval scheduling.
- **Continuous Background Engine & Screensaver**: Single-instance `QLocalServer` IPC, detached Linux launcher, idle Screensaver mode, auto-pause on fullscreen/maximized/battery/remote desktop, and selectable GPU/Software/Low-Resource rendering modes.

---

## Kali Linux Setup & Validation (User-Space, Non-Root)

1. **Run the System Audit first** (non-destructive, inspects XFCE, GPU/OpenGL, Vulkan, GStreamer, RAM/disk):
```bash
git clone https://github.com/syedarm/aurawall.git
cd aurawall
chmod +x packaging/*.sh
./packaging/kali-system-diagnostic.sh
cat kali-compatibility-report.md
```

2. **Check dependencies & install cleanly under `~/.local/`** (backs up your existing XFCE backdrop, never modifies Kali apt repos or requires `sudo` to run the GUI):
```bash
./packaging/kali-dependency-check.sh
./packaging/kali-install.sh
nova-wallpaper
```

3. **Uninstall safely** (restores backed-up XFCE backdrop settings):
```bash
./packaging/kali-uninstall.sh
```

> **Ubuntu Wayland Note:** GNOME on Wayland blocks third-party desktop-layer animated windows. Static wallpapers are applied natively via `gsettings`; select **"Ubuntu on Xorg"** at login (or use XFCE/KDE/Cinnamon on X11) for live desktop mode.

---

## CLI Commands
```bash
nova-wallpaper                          # Open Control Panel (or wake running background engine)
nova-wallpaper --minimized              # Start in background
nova-wallpaper --apply builtin:neon_orbital_3d
nova-wallpaper --screensaver            # Preview fullscreen screensaver
nova-wallpaper --pause / --resume / --stop / --quit
```
