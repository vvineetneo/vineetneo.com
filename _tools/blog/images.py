"""Read an image's pixel size from its header, so every <img> carries width and height (no layout shift)."""

from __future__ import annotations

import os
import stat
import struct
from pathlib import Path
from typing import Optional, Tuple

# JPEG start-of-frame markers: C0-CF, except C4 (Huffman tables), C8 (reserved) and CC (arithmetic coding).
SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def image_size(path: Path) -> Optional[Tuple[int, int]]:
    """(width, height) for a PNG, GIF, JPEG or WebP file; None for anything else or a broken file. Only a regular
    file is read: a pipe would block the build for good, and a device such as /dev/zero never ends."""
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            return None
        data = Path(path).read_bytes()
    except OSError:
        return None
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
            return struct.unpack(">II", data[16:24])
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", data[6:10])
        if data[:2] == b"\xff\xd8":
            return _jpeg(data)
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return _webp(data)
    except (struct.error, IndexError):
        return None
    return None


def _orientation(segment: bytes) -> int:
    """EXIF Orientation (tag 0x0112 in IFD0) from an APP1 segment's payload; 1 when absent or unreadable."""
    try:
        if segment[:6] != b"Exif\x00\x00":
            return 1
        tiff = segment[6:]
        order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
        if order is None:
            return 1
        ifd = struct.unpack(order + "I", tiff[4:8])[0]
        for k in range(struct.unpack(order + "H", tiff[ifd:ifd + 2])[0]):
            entry = ifd + 2 + 12 * k
            if struct.unpack(order + "H", tiff[entry:entry + 2])[0] == 0x0112:
                return struct.unpack(order + "H", tiff[entry + 8:entry + 10])[0]
    except (struct.error, IndexError):
        pass
    return 1


def _jpeg(data: bytes) -> Optional[Tuple[int, int]]:
    """The size as displayed: browsers apply EXIF orientation, so 5-8 (a quarter turn) swap width and height."""
    i = 2
    orientation = 1
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        if marker in (0xD9, 0xDA):
            return None
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker == 0xE1 and orientation == 1:
            orientation = _orientation(data[i + 4:i + 2 + length])
        if marker in SOF:
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            if not (width and height):
                return None
            return (height, width) if orientation in (5, 6, 7, 8) else (width, height)
        i += 2 + length
    return None


def _webp(data: bytes) -> Optional[Tuple[int, int]]:
    kind = data[12:16]
    if kind == b"VP8 ":
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    if kind == b"VP8L":
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if kind == b"VP8X":
        return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    return None
