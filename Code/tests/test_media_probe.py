"""Small local containers. No extractor, encoder or network is started."""
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

from engine import Cancelled, UserError
from media_probe import detect


FIXTURES = Path(__file__).with_name("Fixtures")


def jpeg():
    # Single grayscale block, zero DC and end-of-block Huffman symbols.
    def segment(tag, payload):
        return b"\xff" + bytes([tag]) + struct.pack(">H", len(payload) + 2) + payload

    table = b"\x01" + bytes(16)
    return (b"\xff\xd8" + segment(0xdb, bytes(1) + bytes([1]) * 64) +
            segment(0xc0, bytes([8, 0, 1, 0, 1, 1, 1, 17, 0])) +
            segment(0xc4, b"\0" + table + b"\x10" + table) +
            segment(0xda, bytes([1, 1, 0, 0, 63, 0])) + b"\x3f\xff\xd9")


def fragmented():
    """Keep the real AVC sample description and first IDR from Motion.mp4."""
    def ints(*values):
        return struct.pack(">" + "I" * len(values), *values)

    def box(name, payload):
        return ints(8 + len(payload)) + name + payload

    source = (FIXTURES / "Motion.mp4").read_bytes()
    def existing(name):
        start = source.index(name) - 4
        return source[start:start + struct.unpack_from(">I", source, start)[0]]

    first = struct.unpack_from(">I", existing(b"stco"), 16)[0]
    length = struct.unpack_from(">I", existing(b"stsz"), 20)[0]
    track = struct.unpack_from(">I", existing(b"tkhd"), 20)[0]
    tables = existing(b"stsd") + box(b"stsz", ints(0, 0, 0))
    tables += b"".join(box(tag, ints(0, 0)) for tag in (b"stco", b"stts", b"stsc"))
    media = existing(b"mdhd") + existing(b"hdlr") + box(b"minf", box(b"stbl", tables))
    movie = existing(b"mvhd") + box(b"trak", existing(b"tkhd") + box(b"mdia", media))
    movie += box(b"mvex", box(b"trex", ints(0, track, 1, 1024, 0, 0)))
    def fragment(offset):
        header = box(b"tfhd", ints(0x20000, track)) + box(b"tfdt", ints(0, 0))
        runs = box(b"trun", ints(0x201, 1, offset, length))
        return box(b"moof", box(b"mfhd", ints(0, 1)) + box(b"traf", header + runs))

    return (existing(b"ftyp") + box(b"moov", movie) + fragment(len(fragment(0)) + 8) +
            box(b"mdat", source[first:first + length]))


class ProbeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "misleading.gif"

    def reject(self, data):
        self.path.write_bytes(data)
        with self.assertRaises(UserError):
            detect(self.path)

    def test_media_detection_ignores_names(self):
        for name, mime in (("Motion.mp4", "video/mp4"), ("Variable.mp4", "video/mp4"),
                           ("Still.png", "image/png"), ("Original.gif", "image/gif")):
            data = (FIXTURES / name).read_bytes()
            with self.subTest(name=name):
                self.path.write_bytes(data)
                self.assertEqual(detect(self.path), mime)
                if mime != "image/gif":
                    self.reject(data[:-1])
        self.reject(b"<html>Unavailable</html>")

    def test_invalid_image_payloads(self):
        data = jpeg()
        self.path.write_bytes(data)
        self.assertEqual(detect(self.path), "image/jpeg")
        self.reject(data[:-1])
        self.reject(data[:-3] + data[-2:])
        self.reject(b"\xff\xd8\xff\xd9")
        data = bytearray((FIXTURES / "Still.png").read_bytes())
        data[data.index(b"IDAT")+5] ^= 1
        self.reject(data)

    def test_progressive_boundaries_and_protection(self):
        data = (FIXTURES / "Motion.mp4").read_bytes()
        self.reject(data[:24])
        self.reject(data.replace(b"vide", b"soun"))
        self.reject(data.replace(b"avc1", b"encv"))
        self.reject(data.replace(b"moov", b"pssh"))
        start = data.index(b"stco") + 12
        self.reject(data[:start] + struct.pack(">I", len(data)) + data[start + 4:])
        start = data.index(b"ctts") + 7
        self.path.write_bytes(data[:start] + b"\x01" + data[start + 1:])
        self.assertEqual(detect(self.path), "video/mp4")

    def test_fragment_extent(self):
        data = fragmented()
        self.path.write_bytes(data)
        self.assertEqual(detect(self.path), "video/mp4")
        self.reject(data[:-2])
        start = data.index(b"trun") + 12
        self.reject(data[:start] + struct.pack(">I", 4) + data[start + 4:])

    def test_archive_and_cancel(self):
        with zipfile.ZipFile(self.path, "w") as archive:
            archive.writestr("One.gif", b"one")
            archive.writestr("Two.gif", b"two")
        self.assertEqual(detect(self.path), "application/zip")
        self.reject(self.path.read_bytes()[:-3])
        calls = 0
        def stop():
            nonlocal calls
            calls += 1
            if calls == 3:
                raise Cancelled()
        with self.assertRaises(Cancelled):
            detect(FIXTURES / "Motion.mp4", stop)
