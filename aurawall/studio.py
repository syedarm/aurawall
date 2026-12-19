"""NOVA Wallpaper Studio — visual composer generating live Lively-compatible projects."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import uuid

from aurawall.config import get_config_dir
from aurawall.models import WallpaperItem, WallpaperType


@dataclass
class StudioProjectSpec:
    title: str
    bg_mode: str = "gradient"         # gradient | image | video
    bg_media_path: str = ""
    bg_color_top: str = "#090D1A"
    bg_color_bottom: str = "#1B1536"
    particle_effect: str = "constellation"  # none | constellation | fireflies | snow | rain
    particle_color: str = "#38BDF8"
    particle_count: int = 80
    speed: float = 1.0
    show_clock: bool = True
    clock_24h: bool = True
    mouse_fx: bool = True


def get_studio_projects_dir() -> Path:
    d = get_config_dir() / "studio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def build_studio_wallpaper(spec: StudioProjectSpec, out_root: Path | None = None) -> WallpaperItem:
    """Compile a StudioProjectSpec into a standalone Lively-compatible live wallpaper directory."""
    slug = "".join(c if c.isalnum() else "_" for c in spec.title.lower()).strip("_") or "studio_scene"
    proj_dir = (out_root or get_studio_projects_dir()) / f"{slug}_{uuid.uuid4().hex[:6]}"
    proj_dir.mkdir(parents=True, exist_ok=True)

    media_rel = ""
    if spec.bg_mode in ("image", "video") and spec.bg_media_path and Path(spec.bg_media_path).exists():
        src = Path(spec.bg_media_path)
        media_rel = f"bg{src.suffix.lower()}"
        shutil.copy2(src, proj_dir / media_rel)

    lively_info = {
        "AppVersion": "1.0.0",
        "Title": spec.title.strip() or "Studio Creation",
        "Desc": f"Created in NOVA Wallpaper Studio ({spec.particle_effect} + {spec.bg_mode})",
        "Author": "NOVA Studio",
        "FileName": "index.html",
        "Type": 1,
    }
    (proj_dir / "LivelyInfo.json").write_text(json.dumps(lively_info, indent=2), encoding="utf-8")

    lively_props = {
        "particleColor": {"type": "color", "text": "Effect Color", "value": spec.particle_color},
        "particleCount": {"type": "slider", "text": "Particle Density", "min": 10, "max": 200, "step": 10, "value": spec.particle_count},
        "speed": {"type": "slider", "text": "Animation Speed", "min": 0.2, "max": 3.0, "step": 0.1, "value": spec.speed},
        "showClock": {"type": "checkbox", "text": "Show Clock & Date", "value": spec.show_clock},
        "mouseFx": {"type": "checkbox", "text": "Interactive Mouse Glow", "value": spec.mouse_fx},
    }
    (proj_dir / "LivelyProperties.json").write_text(json.dumps(lively_props, indent=2), encoding="utf-8")

    bg_tag = ""
    if spec.bg_mode == "video" and media_rel:
        bg_tag = f'<video id="bgv" src="{media_rel}" autoplay loop muted playsinline style="position:fixed;inset:0;width:100%;height:100%;object-fit:cover;z-index:0;"></video>'
    elif spec.bg_mode == "image" and media_rel:
        bg_tag = f'<img id="bgi" src="{media_rel}" style="position:fixed;inset:0;width:100%;height:100%;object-fit:cover;z-index:0;"/>'

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<style>
  html, body {{ margin: 0; padding: 0; overflow: hidden; width: 100%; height: 100%; background: {spec.bg_color_top}; font-family: Inter, Ubuntu, sans-serif; }}
  canvas {{ position: fixed; inset: 0; width: 100%; height: 100%; z-index: 1; }}
</style>
</head>
<body>
{bg_tag}
<canvas id="fx"></canvas>
<script>
const canvas = document.getElementById('fx');
const ctx = canvas.getContext('2d');
let cfg = {{
  particleColor: {json.dumps(spec.particle_color)},
  particleCount: {int(spec.particle_count)},
  speed: {float(spec.speed)},
  showClock: {'true' if spec.show_clock else 'false'},
  mouseFx: {'true' if spec.mouse_fx else 'false'},
  effect: {json.dumps(spec.particle_effect)},
  bgMode: {json.dumps(spec.bg_mode)},
  topCol: {json.dumps(spec.bg_color_top)},
  botCol: {json.dumps(spec.bg_color_bottom)},
  clock24h: {'true' if spec.clock_24h else 'false'}
}};
let mouse = {{ x: -9999, y: -9999 }};
let pts = [];

function spawn() {{
  const n = cfg.effect === 'none' ? 0 : Number(cfg.particleCount || 80);
  pts = Array.from({{ length: n }}, () => ({{
    x: Math.random() * canvas.width,
    y: Math.random() * canvas.height,
    vx: cfg.effect === 'rain' ? -1.5 : (Math.random() - 0.5) * 1.1,
    vy: cfg.effect === 'rain' ? 9 + Math.random() * 6 : (cfg.effect === 'snow' ? 1.2 + Math.random() * 1.8 : (Math.random() - 0.5) * 1.1),
    r: Math.random() * 2.2 + 1.2,
    ph: Math.random() * Math.PI * 2
  }}));
}}

function resize() {{
  canvas.width = window.innerWidth;
  canvas.height = window.innerHeight;
  spawn();
}}
window.addEventListener('resize', resize);
window.addEventListener('mousemove', (e) => {{ mouse.x = e.clientX; mouse.y = e.clientY; }});
resize();

function livelyPropertyListener(name, val) {{
  cfg[name] = val;
  if (name === 'particleCount') spawn();
}}

function draw() {{
  if (window.__aurawallPaused) {{
    setTimeout(() => requestAnimationFrame(draw), 250);
    return;
  }}
  const w = canvas.width, h = canvas.height;
  if (cfg.bgMode === 'gradient') {{
    const g = ctx.createLinearGradient(0, 0, 0, h);
    g.addColorStop(0, cfg.topCol);
    g.addColorStop(1, cfg.botCol);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
  }} else {{
    ctx.clearRect(0, 0, w, h);
  }}

  if (cfg.mouseFx && mouse.x > 0) {{
    const rg = ctx.createRadialGradient(mouse.x, mouse.y, 4, mouse.x, mouse.y, 150);
    rg.addColorStop(0, cfg.particleColor + '33');
    rg.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = rg;
    ctx.fillRect(mouse.x - 150, mouse.y - 150, 300, 300);
  }}

  const spd = Number(cfg.speed || 1.0);
  for (let i = 0; i < pts.length; i++) {{
    const p = pts[i];
    p.x += p.vx * spd;
    p.y += p.vy * spd;
    p.ph += 0.04;
    if (p.x < -10) p.x = w + 10;
    if (p.x > w + 10) p.x = -10;
    if (p.y < -10) p.y = h + 10;
    if (p.y > h + 10) p.y = -10;

    ctx.fillStyle = cfg.particleColor;
    if (cfg.effect === 'rain') {{
      ctx.strokeStyle = cfg.particleColor;
      ctx.globalAlpha = 0.5;
      ctx.beginPath();
      ctx.moveTo(p.x, p.y);
      ctx.lineTo(p.x - 2, p.y + 14);
      ctx.stroke();
    }} else {{
      ctx.globalAlpha = cfg.effect === 'fireflies' ? 0.35 + 0.55 * Math.abs(Math.sin(p.ph)) : 0.8;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fill();
    }}

    if (cfg.effect === 'constellation') {{
      for (let j = i + 1; j < pts.length; j++) {{
        const q = pts[j];
        const d2 = (p.x - q.x) ** 2 + (p.y - q.y) ** 2;
        if (d2 < 12000) {{
          ctx.strokeStyle = cfg.particleColor;
          ctx.globalAlpha = (1 - d2 / 12000) * 0.25;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(q.x, q.y);
          ctx.stroke();
        }}
      }}
    }}
  }}
  ctx.globalAlpha = 1.0;

  if (cfg.showClock) {{
    const now = new Date();
    const timeStr = now.toLocaleTimeString([], {{ hour: '2-digit', minute: '2-digit', hour12: !cfg.clock24h }});
    const dateStr = now.toLocaleDateString([], {{ weekday: 'long', month: 'short', day: 'numeric' }});
    ctx.textAlign = 'center';
    ctx.fillStyle = 'rgba(244,244,248,0.92)';
    ctx.font = 'bold 58px sans-serif';
    ctx.fillText(timeStr, w / 2, h * 0.26);
    ctx.fillStyle = 'rgba(200,206,222,0.78)';
    ctx.font = '18px sans-serif';
    ctx.fillText(dateStr, w / 2, h * 0.26 + 34);
  }}
  requestAnimationFrame(draw);
}}
requestAnimationFrame(draw);
</script>
</body>
</html>
"""
    index_path = proj_dir / "index.html"
    index_path.write_text(html, encoding="utf-8")

    return WallpaperItem(
        id=f"studio:{proj_dir.name}",
        title=spec.title.strip() or "Studio Creation",
        path=str(index_path),
        wallpaper_type=WallpaperType.WEB,
        author="NOVA Studio",
        description=f"Studio • {spec.particle_effect.title()} over {spec.bg_mode}",
        properties_path=str(proj_dir / "LivelyProperties.json"),
        tags=["studio", spec.particle_effect, spec.bg_mode],
        dominant_color=spec.particle_color,
        source_provider="studio",
        builtin=False,
    )
