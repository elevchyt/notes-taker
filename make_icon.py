#!/usr/bin/env python3
"""Generate the app icon: assets/notes-taker.ico (+ a .png preview).

A white microphone on a green gradient rounded square. Run it with any Python
that has Pillow installed:

    python make_icon.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

S = 256
TOP = (60, 209, 99)     # bright green
BOT = (35, 122, 84)     # deep teal-green
WHITE = (255, 255, 255, 255)

ASSETS = Path(__file__).resolve().parent / "assets"


def _gradient_background() -> Image.Image:
    img = Image.new("RGBA", (S, S))
    px = img.load()
    for y in range(S):
        t = y / (S - 1)
        r = round(TOP[0] * (1 - t) + BOT[0] * t)
        g = round(TOP[1] * (1 - t) + BOT[1] * t)
        b = round(TOP[2] * (1 - t) + BOT[2] * t)
        for x in range(S):
            px[x, y] = (r, g, b, 255)

    # Rounded-square mask.
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=54, fill=255)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def _draw_microphone(img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    # Capsule body.
    d.rounded_rectangle([101, 50, 155, 150], radius=27, fill=WHITE)
    # Cradle (U under the body).
    d.arc([82, 92, 174, 178], start=18, end=162, fill=WHITE, width=13)
    # Stem.
    d.line([128, 178, 128, 202], fill=WHITE, width=13)
    # Rounded base.
    d.line([102, 208, 154, 208], fill=WHITE, width=14)
    for cx, cy in ((102, 208), (154, 208)):
        d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=WHITE)
    # Subtle grille lines on the body.
    for y in (78, 96, 114):
        d.line([112, y, 144, y], fill=(60, 160, 110, 90), width=4)


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    img = _gradient_background()
    _draw_microphone(img)

    png = ASSETS / "notes-taker.png"
    ico = ASSETS / "notes-taker.ico"
    img.save(png)
    img.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                         (64, 64), (128, 128), (256, 256)])
    print(f"Wrote {png}")
    print(f"Wrote {ico}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
