#!/usr/bin/env python3
"""Generate the Adonai AI Team app icons.

The AI Team is a separate installable application (com.adonaithrift.aiteam),
so it must not reuse the storefront, POS or delivery icons. Everything is
drawn locally with Pillow — no remote assets, no fonts to download,
deterministic output.

Art direction: deep-space ink tile, violet intelligence badge, a friendly
four-point spark (the "agent spark") with an orbiting node pair — plus the
Adonai lime accent so it reads as family.

Usage: .venv/bin/python scripts/build-ai-icons.py
"""
import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets")
RES = os.path.join(ROOT, "android", "app", "src", "main", "res")

INK = (12, 10, 20, 255)         # deep-space ink
VIOLET = (139, 92, 246, 255)    # intelligence violet
VIOLET_DEEP = (76, 42, 160, 255)
LIME = (190, 242, 100, 255)     # Adonai lime accent
WHITE = (242, 238, 249, 255)

S = 4  # supersampling factor for smooth edges

# Android launcher densities (ic_launcher_ai.png / ic_launcher_ai_round.png)
MIPMAPS = [
    ("mipmap-mdpi", 48),
    ("mipmap-hdpi", 72),
    ("mipmap-xhdpi", 96),
    ("mipmap-xxhdpi", 144),
    ("mipmap-xxxhdpi", 192),
]


def rounded(draw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def draw_icon(size, maskable=False, round_tile=False):
    scale = size * S
    img = Image.new("RGBA", (scale, scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    tile_radius = 0 if maskable else (scale // 2 if round_tile else int(scale * 0.225))
    rounded(d, (0, 0, scale - 1, scale - 1), tile_radius, INK)

    # Safe zone: maskable artwork stays inside the middle 80% circle.
    pad = int(scale * (0.20 if maskable else 0.135))
    badge = (pad, pad, scale - pad, scale - pad)
    rounded(d, badge, int((badge[2] - badge[0]) * 0.26), VIOLET)
    # Inner vignette for depth.
    rounded(d,
            (badge[0] + int(scale * 0.02), badge[1] + int(scale * 0.02),
             badge[2] - int(scale * 0.02), badge[3] - int(scale * 0.02)),
            int((badge[2] - badge[0]) * 0.24), VIOLET_DEEP)

    u = scale / 100.0
    cx = scale / 2
    cy = scale / 2

    # Four-point spark (the agent spark), white with a lime core.
    r_out = 26 * u
    pts = []
    import math
    for i in range(8):
        ang = math.pi / 2 * i / 2 - math.pi / 2
        rad = r_out if i % 2 == 0 else r_out * 0.34
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    d.polygon(pts, fill=WHITE)

    # Lime core dot.
    core = 7.5 * u
    d.ellipse((cx - core, cy - core, cx + core, cy + core), fill=LIME)

    # Orbiting node pair — "agents collaborating".
    orbit_r = 33 * u
    node_r = 5.2 * u
    for ang_deg, color in ((-38, LIME), (142, WHITE)):
        import math
        ang = math.radians(ang_deg)
        nx = cx + orbit_r * math.cos(ang)
        ny = cy + orbit_r * math.sin(ang)
        d.ellipse((nx - node_r, ny - node_r, nx + node_r, ny + node_r), fill=color)

    # Orbit arc connecting the nodes (thin, subtle).
    bbox = (cx - orbit_r, cy - orbit_r, cx + orbit_r, cy + orbit_r)
    d.arc(bbox, start=-30, end=150, fill=WHITE, width=max(1, int(2.2 * u)))

    return img.resize((size, size), Image.LANCZOS)


def write(path, img):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, "PNG")
    print("  ->", os.path.relpath(path, ROOT))


def main():
    os.makedirs(OUT, exist_ok=True)
    print("[AI Icons] Generating PWA icons...")
    write(os.path.join(OUT, "ai-icon-192.png"), draw_icon(192))
    write(os.path.join(OUT, "ai-icon-512.png"), draw_icon(512))
    write(os.path.join(OUT, "ai-icon-maskable-512.png"), draw_icon(512, maskable=True))
    write(os.path.join(OUT, "ai-icon-apple-touch.png"), draw_icon(180))

    print("[AI Icons] Generating Android launcher icons...")
    for folder, px in MIPMAPS:
        write(os.path.join(RES, folder, "ic_launcher_ai.png"), draw_icon(px))
        write(os.path.join(RES, folder, "ic_launcher_ai_round.png"), draw_icon(px, round_tile=True))
    print("[AI Icons] Done.")


if __name__ == "__main__":
    main()
