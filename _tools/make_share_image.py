#!/usr/bin/env python3
"""Draw the site's share card: /usr/bin/python3 _tools/make_share_image.py (needs Pillow and the Mac's Verdana).

Writes img/og-default.png (config.DEFAULT_IMAGE), 1200 x 630: the homepage at share-card size. White, the name
in Verdana bold, the pink rule under it, one line from the homepage, and the shed photo with its thin black frame.
It is the homepage's share image and every blog page's, unless a post sets its own. Change it here, never in the
file it writes, and run the script again.

The card is saved with 256 colours (about 104 KB; the full-colour PNG was 296 KB). WhatsApp is widely reported to
drop a link preview's picture over roughly 300 KB, so the script refuses to write a card of MAX_BYTES or more, and a
test checks the committed file."""

from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from blog import config  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

WIDTH, HEIGHT = 1200, 630
MARGIN = 72
INK = "#111111"
PINK = "#ff91a4"
PAPER = "#ffffff"

REGULAR = "/System/Library/Fonts/Supplemental/Verdana.ttf"
BOLD = "/System/Library/Fonts/Supplemental/Verdana Bold.ttf"

NAME = config.AUTHOR
NAME_SIZE = 62
LINE = "I've been flying drones since I was seven."  # the homepage's own words
LINE_SIZE = 40
LINE_HEIGHT = 1.5
RULE = 16          # the homepage's 5 px rule at this size
RULE_GAP = 26      # from the name's baseline to the rule
CONTENT_GAP = 46   # from the rule to the line and the photo
PHOTO = "img/garage-board.jpg"
PHOTO_FRAME = 3
COLUMN_GAP = 48
COLOURS = 256      # k-means refined: the shed photo keeps its greens, the white, ink and pink stay exact
MAX_BYTES = 300_000


def _wrap(draw, text: str, font, width: int) -> list:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line]


def draw(root: Path = ROOT):
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    card = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
    pen = ImageDraw.Draw(card)
    bold = ImageFont.truetype(BOLD, NAME_SIZE)
    regular = ImageFont.truetype(REGULAR, LINE_SIZE)

    baseline = MARGIN + bold.getbbox("V", anchor="ls")[3] - bold.getbbox("V", anchor="ls")[1]
    pen.text((MARGIN, baseline), NAME, font=bold, fill=INK, anchor="ls")
    rule_top = baseline + RULE_GAP
    pen.rectangle([MARGIN, rule_top, WIDTH - MARGIN - 1, rule_top + RULE - 1], fill=PINK)

    top = rule_top + RULE + CONTENT_GAP
    photo_height = HEIGHT - MARGIN - top - 2 * PHOTO_FRAME
    photo = ImageOps.exif_transpose(Image.open(Path(root) / PHOTO)).convert("RGB")
    photo_width = round(photo_height * photo.width / photo.height)
    photo = photo.resize((photo_width, photo_height), Image.LANCZOS)
    left = WIDTH - MARGIN - photo_width - 2 * PHOTO_FRAME
    pen.rectangle([left, top, WIDTH - MARGIN - 1, HEIGHT - MARGIN - 1], fill=INK)
    card.paste(photo, (left + PHOTO_FRAME, top + PHOTO_FRAME))

    column = left - COLUMN_GAP - MARGIN
    cap = regular.getbbox("I", anchor="ls")
    y = top + (cap[3] - cap[1])
    for line in _wrap(pen, LINE, regular, column):
        pen.text((MARGIN, y), line, font=regular, fill=INK, anchor="ls")
        y += round(LINE_SIZE * LINE_HEIGHT)
    return card


def main(root: Path = ROOT) -> int:
    for font in (REGULAR, BOLD):
        if not Path(font).is_file():
            print(f"Verdana is missing: {font}. This script draws with the Mac's own copy.", file=sys.stderr)
            return 1
    buffer = io.BytesIO()
    draw(root).quantize(COLOURS, kmeans=4).save(buffer, "PNG", optimize=True)
    if len(buffer.getvalue()) >= MAX_BYTES:
        print(f"The card is {len(buffer.getvalue()):,} bytes; it must stay under {MAX_BYTES:,}, or WhatsApp may "
              "drop it from link previews. Nothing was written: simplify the card or pick a smaller photo.",
              file=sys.stderr)
        return 1
    target = Path(root) / config.DEFAULT_IMAGE.lstrip("/")
    target.write_bytes(buffer.getvalue())
    print(f"wrote {target.relative_to(root)} ({len(buffer.getvalue()):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
