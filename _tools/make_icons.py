#!/usr/bin/env python3
"""Draw the favicons: /usr/bin/python3 _tools/make_icons.py (needs Pillow; the blog's build does not).

Writes, at the site's root, favicon.svg, favicon.ico (16 and 32 px) and apple-touch-icon.png (180 px, on white).
The picture is the homepage's drone cursor (index.html, #drone): the pink body, the black arms and the four
rotors. To read at 16 px it drops the blades and the camera dot, makes the rotors smaller and every line thicker,
and puts each edge on a whole pixel at 16 px (one unit is 16/36 px there, so 2.25 units are one pixel).
Change the drawing here, never in the files it writes, and run the script again."""

from __future__ import annotations

import io
import struct
import sys
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parents[1]

INK = "#111111"
PINK = "#ff91a4"
PAPER = "#ffffff"

HALF = 18             # the drawing spans -18 to 18 in both directions
ARM_END = 12.375      # the arms run corner to corner, rotor centre to rotor centre (5.5 px from the middle)
ARM_WIDTH = 3.375     # 1.5 px
ROTOR = 4.5           # a rotor's radius, to the middle of its ring: 5 px across, a 3 px hole
ROTOR_WIDTH = 2.25    # 1 px
BODY = 5.625          # half the body's side, to the middle of its outline: 6 px across, 4 px of pink
BODY_RADIUS = 2
BODY_WIDTH = 2.25     # 1 px

ICO_SIZES = (16, 32)
TOUCH_SIZE = 180
TOUCH_DRONE = 132  # the drone's span on the touch icon; the rest is white margin
SUPERSAMPLE = 16


def _n(value: float) -> str:
    return f"{value:g}"


def svg() -> str:
    """favicon.svg. One look in every theme: a dark-mode rule would also fire where the icon sits on white
    (search results, a light toolbar in a dark system), and the white-filled rotors and pink body show on a dark
    tab anyway."""
    rotors = "".join(f'<circle cx="{_n(x * ARM_END)}" cy="{_n(y * ARM_END)}" r="{_n(ROTOR)}"/>'
                     for y in (-1, 1) for x in (-1, 1))
    e = ARM_END
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-HALF} {-HALF} {2 * HALF} {2 * HALF}">\n'
        f'<path d="M{-e} {-e}L{e} {e}M{e} {-e}L{-e} {e}" stroke="{INK}" '
        f'stroke-width="{_n(ARM_WIDTH)}" stroke-linecap="round"/>\n'
        f'<g fill="{PAPER}" stroke="{INK}" stroke-width="{_n(ROTOR_WIDTH)}">{rotors}</g>\n'
        f'<rect x="{_n(-BODY)}" y="{_n(-BODY)}" width="{_n(2 * BODY)}" height="{_n(2 * BODY)}" '
        f'rx="{_n(BODY_RADIUS)}" fill="{PINK}" stroke="{INK}" stroke-width="{_n(BODY_WIDTH)}"/>\n'
        "</svg>\n"
    )


def raster(size: int, span: int, background=None):
    """The same drawing as a size x size picture, the drone `span` pixels across, drawn large and scaled down."""
    from PIL import Image, ImageDraw

    big = size * SUPERSAMPLE
    image = Image.new("RGBA", (big, big), background or (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    scale = span * SUPERSAMPLE / (2 * HALF)
    centre = big / 2

    def at(x: float, y: float) -> Tuple[float, float]:
        return centre + x * scale, centre + y * scale

    def box(x: float, y: float, half: float) -> List[float]:
        return [*at(x - half, y - half), *at(x + half, y + half)]

    for sign in (1, -1):
        draw.line([at(-ARM_END, -sign * ARM_END), at(ARM_END, sign * ARM_END)], fill=INK,
                  width=round(ARM_WIDTH * scale))
    for y in (-1, 1):
        for x in (-1, 1):
            draw.ellipse(box(x * ARM_END, y * ARM_END, ROTOR + ROTOR_WIDTH / 2), fill=PAPER, outline=INK,
                         width=round(ROTOR_WIDTH * scale))
    draw.rounded_rectangle(box(0, 0, BODY + BODY_WIDTH / 2), radius=(BODY_RADIUS + BODY_WIDTH / 2) * scale,
                           fill=PINK, outline=INK, width=round(BODY_WIDTH * scale))
    return image.resize((size, size), Image.LANCZOS)


def png(image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def ico(pictures: List[Tuple[int, bytes]]) -> bytes:
    """An .ico file holding PNG pictures (every browser reads PNG inside .ico)."""
    header = struct.pack("<HHH", 0, 1, len(pictures))
    offset = len(header) + 16 * len(pictures)
    entries, data = b"", b""
    for size, blob in pictures:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset + len(data))
        data += blob
    return header + entries + data


def files() -> dict:
    """{file name at the site's root: bytes}."""
    touch = raster(TOUCH_SIZE, TOUCH_DRONE, background=PAPER).convert("RGB")  # iOS fills transparency with black
    return {
        "favicon.svg": svg().encode(),
        "favicon.ico": ico([(size, png(raster(size, size))) for size in ICO_SIZES]),
        "apple-touch-icon.png": png(touch),
    }


def main(root: Path = ROOT) -> int:
    for name, data in files().items():
        (Path(root) / name).write_bytes(data)
        print(f"wrote {name} ({len(data):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
