import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blog.images import image_size  # noqa: E402


def png(width, height):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


def jpeg(width, height):
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc2" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def jpeg_rotated(width, height, orientation, order=b"MM"):
    e = ">" if order == b"MM" else "<"
    tiff = order + struct.pack(e + "HI", 42, 8) + struct.pack(e + "H", 1)
    tiff += struct.pack(e + "HHIHH", 0x0112, 3, 1, orientation, 0) + struct.pack(e + "I", 0)
    app1 = b"\xff\xe1" + struct.pack(">H", 2 + 6 + len(tiff)) + b"Exif\x00\x00" + tiff
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app1 + sof + b"\xff\xd9"


def gif(width, height):
    return b"GIF89a" + struct.pack("<HH", width, height) + b"\x00\x00\x00;"


def webp_lossy(width, height):
    vp8 = b"\x00\x00\x00" + b"\x9d\x01\x2a" + struct.pack("<HH", width, height)
    body = b"WEBP" + b"VP8 " + struct.pack("<I", len(vp8)) + vp8
    return b"RIFF" + struct.pack("<I", len(body)) + body


def webp_extended(width, height):
    vp8x = b"\x00\x00\x00\x00" + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    body = b"WEBP" + b"VP8X" + struct.pack("<I", len(vp8x)) + vp8x
    return b"RIFF" + struct.pack("<I", len(body)) + body


class Sizes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def size(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return image_size(path)

    def test_png(self):
        self.assertEqual(self.size("a.png", png(1200, 640)), (1200, 640))

    def test_jpeg(self):
        self.assertEqual(self.size("a.jpg", jpeg(824, 460)), (824, 460))

    def test_gif(self):
        self.assertEqual(self.size("a.gif", gif(10, 20)), (10, 20))

    def test_webp(self):
        self.assertEqual(self.size("a.webp", webp_lossy(300, 200)), (300, 200))
        self.assertEqual(self.size("b.webp", webp_extended(4000, 3000)), (4000, 3000))

    def test_unknown_or_broken(self):
        self.assertIsNone(self.size("a.svg", b"<svg/>"))
        self.assertIsNone(self.size("a.jpg", b"\xff\xd8\xff"))

    def test_real_site_images(self):
        site_img = Path(__file__).resolve().parents[2] / "img"
        self.assertEqual(image_size(site_img / "amos-production.jpg"), (1200, 640))
        self.assertEqual(image_size(site_img / "tweet-mufc.png"), (880, 245))



class Orientation(unittest.TestCase):
    setUp, tearDown, size = Sizes.setUp, Sizes.tearDown, Sizes.size

    def test_rotated_phone_photos_swap_width_and_height(self):
        for orientation in (5, 6, 7, 8):
            self.assertEqual(self.size(f"r{orientation}.jpg", jpeg_rotated(400, 300, orientation)), (300, 400))
        self.assertEqual(self.size("ii.jpg", jpeg_rotated(400, 300, 6, b"II")), (300, 400))

    def test_upright_photos_keep_their_size(self):
        for orientation in (1, 2, 3, 4):
            self.assertEqual(self.size(f"u{orientation}.jpg", jpeg_rotated(400, 300, orientation)), (400, 300))

    def test_broken_exif_keeps_the_size(self):
        data = jpeg_rotated(400, 300, 6)
        broken = data[:2] + data[2:4] + data[4:6] + b"Exif\x00\x00" + b"XX" + data[14:]
        self.assertEqual(self.size("b.jpg", broken), (400, 300))


if __name__ == "__main__":
    unittest.main()
