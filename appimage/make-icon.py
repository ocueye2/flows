#!/usr/bin/env python3
"""Draw the Flows icon: a rounded tile with a white bolt, Shortcuts-style.

No image editor needed — Pillow only, same trick as StreamDeck Web's
make-icon.py. Run: python3 appimage/make-icon.py <out.png>
"""
import sys

from PIL import Image, ImageDraw

SIZE = 256


def main(out_path: str) -> None:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Pink -> blue tile, like the hero "Desk On" automation's pink tile.
    for y in range(SIZE):
        r = int(236 + (59 - 236) * y / SIZE)
        g = int(72 + (130 - 72) * y / SIZE)
        b = int(153 + (246 - 153) * y / SIZE)
        draw.line([(0, y), (SIZE, y)], fill=(r, g, b, 255))
    # Round the corners by clearing them.
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE, SIZE], radius=56, fill=255)
    img.putalpha(mask)
    # White bolt.
    bolt = [(150, 28), (88, 142), (124, 142), (102, 228),
            (172, 108), (134, 108)]
    ImageDraw.Draw(img).polygon(bolt, fill=(255, 255, 255, 255))
    img.save(out_path)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "flows.png")
