#!/usr/bin/env python3
"""Render the official RemotelyDEX logo SVG into the PWA/icon asset set.

Modes:
  any      — artwork at 82% of the plate, full-bleed background (classic icon)
  maskable — artwork at 60% of the plate, centered (safe zone for maskable)

Output (into src/web/assets/brand/):
  brand-{light,dark}.svg (canonical),
  icon-{light,dark}-{16,32,48,180,192,512}.png,
  icon-{light,dark}-maskable-512.png

Light plate #ffffff, dark plate #000000. The SVG artwork itself is never
modified; only scaled and composited over its plate.

Supports cairosvg when installed, with a portable pycairo exact-geometry
fallback so rendering works out of the box without external virtualenvs.
"""
import io
import math
import pathlib
import sys
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "web" / "assets" / "brand"
MASTER = 1024
PLATES = {"light": (255, 255, 255), "dark": (0, 0, 0)}
SIZES = (16, 32, 48, 180, 192, 512)
ANY_SCALE = 0.88
MASKABLE_SCALE = 0.68
TARGETS = [("light", "any"), ("light", "maskable"), ("dark", "any"), ("dark", "maskable")]


def render_art_cairosvg(svg: pathlib.Path) -> Image.Image:
    import cairosvg
    png = cairosvg.svg2png(url=str(svg), output_width=MASTER, output_height=MASTER)
    return Image.open(io.BytesIO(png)).convert("RGBA")


def render_art_pycairo(variant: str) -> Image.Image:
    """Exact geometric rendering of the canonical 64x64 SVG paths via pycairo."""
    import cairo
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, MASTER, MASTER)
    ctx = cairo.Context(surf)
    s = MASTER / 64.0
    ctx.scale(s, s)

    c = 0.0 if variant == "light" else 1.0
    ctx.set_source_rgba(c, c, c, 1.0)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)

    # Monitor Frame: M38 11H14C11.2386 11 9 13.2386 9 16V38C9 40.7614 11.2386 43 14 43H50C52.7614 43 55 40.7614 55 38V28
    ctx.set_line_width(3.25)
    ctx.new_path()
    ctx.move_to(38, 11)
    ctx.line_to(14, 11)
    ctx.arc_negative(14, 16, 5, -math.pi / 2, math.pi)
    ctx.line_to(9, 38)
    ctx.arc_negative(14, 38, 5, math.pi, math.pi / 2)
    ctx.line_to(50, 43)
    ctx.arc_negative(50, 38, 5, math.pi / 2, 0)
    ctx.line_to(55, 28)
    ctx.stroke()

    # Concentric Top-Right Broadcast Waves
    ctx.new_path()
    ctx.arc(44, 23, 2.0, 0, 2 * math.pi)
    ctx.fill()

    ctx.set_line_width(3.0)
    ctx.new_path()
    ctx.arc(44, 23, 5.5, -math.pi / 2, 0)
    ctx.stroke()

    ctx.new_path()
    ctx.arc(44, 23, 11.5, -math.pi / 2, 0)
    ctx.stroke()

    # Pedestal Stand: M32 43V52M21 52H43
    ctx.set_line_width(3.25)
    ctx.new_path()
    ctx.move_to(32, 43)
    ctx.line_to(32, 52)
    ctx.move_to(21, 52)
    ctx.line_to(43, 52)
    ctx.stroke()

    # Terminal Prompt (>_)
    ctx.new_path()
    ctx.move_to(18, 21.5)
    ctx.line_to(24.5, 27)
    ctx.line_to(18, 32.5)
    ctx.stroke()

    ctx.new_path()
    ctx.move_to(29.5, 32.5)
    ctx.line_to(38, 32.5)
    ctx.stroke()

    buf = io.BytesIO()
    surf.write_to_png(buf)
    buf.seek(0)
    return Image.open(buf).convert("RGBA")


def render_art(svg: pathlib.Path, variant: str) -> Image.Image:
    try:
        return render_art_cairosvg(svg)
    except ImportError:
        return render_art_pycairo(variant)


def plate(bg) -> Image.Image:
    return Image.new("RGBA", (MASTER, MASTER), bg + (255,))


def composite(art: Image.Image, bg, scale: float) -> Image.Image:
    canvas = plate(bg)
    size = int(MASTER * scale)
    art_resized = art.resize((size, size), Image.LANCZOS)
    canvas.alpha_composite(art_resized, ((MASTER - size) // 2, (MASTER - size) // 2))
    return canvas


def save_sizes(canvas: Image.Image, stem: str, mode: str):
    if mode == "maskable":
        canvas.resize((512, 512), Image.LANCZOS).save(SRC / f"{stem}-maskable-512.png")
    else:
        for s in SIZES:
            canvas.resize((s, s), Image.LANCZOS).save(SRC / f"{stem}-{s}.png")


def main():
    SRC.mkdir(parents=True, exist_ok=True)
    arts = {}
    for v in PLATES:
        src = SRC / f"brand-{v}.svg"
        if not src.exists():
            sys.exit(f"missing canonical logo: {src}")
        arts[v] = render_art(src, v)
    for v, mode in TARGETS:
        stem = f"icon-{v}"
        scale = ANY_SCALE if mode == "any" else MASKABLE_SCALE
        save_sizes(composite(arts[v], PLATES[v], scale), stem, mode)
        print(f"rendered {v}/{mode}")


if __name__ == "__main__":
    main()
