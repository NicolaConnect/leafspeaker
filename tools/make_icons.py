"""Render the LeafSpeaker PNG app icons from the leaf SVG path (needs Pillow).

    python tools/make_icons.py
"""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw

LEAF = ("M17 8C8 10 5.9 16.17 3.82 21.34l1.89.66.95-2.3c.48.17.98.3 1.34.3C19 20 22 3 22 3"
        "c-1 2-8 2.25-13 3.25S2 11.5 2 13.5s1.75 3.75 1.75 3.75C7 8 17 8 17 8z")
BG, FG = (31, 83, 32, 255), (170, 245, 163, 255)
OUT = Path(__file__).resolve().parent.parent / "web" / "icons"


def flatten(d: str, steps: int = 24) -> list[tuple[float, float]]:
    """Flatten an SVG path made of M/L/C/S (abs+rel) and Z into points."""
    tokens = re.findall(r"[MLCSZmlcsz]|-?(?:\d+\.?\d*|\.\d+)", d)
    pts: list[tuple[float, float]] = []
    cur = (0.0, 0.0)
    last_ctrl = None
    cmd = ""
    i = 0

    def num() -> float:
        nonlocal i
        i += 1
        return float(tokens[i - 1])

    def cubic(p0, p1, p2, p3):
        for k in range(1, steps + 1):
            t = k / steps
            mt = 1 - t
            pts.append((
                mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0],
                mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1],
            ))

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                continue
        rel = cmd.islower()
        ox, oy = cur if rel else (0.0, 0.0)
        c = cmd.upper()
        if c == "M":
            cur = (num() + ox, num() + oy)
            pts.append(cur)
            cmd = "l" if rel else "L"
            last_ctrl = None
        elif c == "L":
            cur = (num() + ox, num() + oy)
            pts.append(cur)
            last_ctrl = None
        elif c == "C":
            p1 = (num() + ox, num() + oy)
            p2 = (num() + ox, num() + oy)
            p3 = (num() + ox, num() + oy)
            cubic(cur, p1, p2, p3)
            last_ctrl, cur = p2, p3
        elif c == "S":
            p1 = (2 * cur[0] - last_ctrl[0], 2 * cur[1] - last_ctrl[1]) if last_ctrl else cur
            p2 = (num() + ox, num() + oy)
            p3 = (num() + ox, num() + oy)
            cubic(cur, p1, p2, p3)
            last_ctrl, cur = p2, p3
    return pts


def render(size: int) -> Image.Image:
    ss = 4  # supersample for smooth edges
    big = size * ss
    im = Image.new("RGBA", (big, big), BG)
    scale = big * 0.6 / 24  # leaf occupies the central 60% (maskable safe zone)
    off = big * 0.2
    poly = [(off + x * scale, off + y * scale) for x, y in flatten(LEAF)]
    ImageDraw.Draw(im).polygon(poly, fill=FG)
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    for n in (192, 512):
        render(n).save(OUT / f"leaf-{n}.png", optimize=True)
        print("wrote", OUT / f"leaf-{n}.png")
