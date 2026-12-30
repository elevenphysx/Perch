from pathlib import Path
from struct import pack
import tempfile
import unittest
from unittest.mock import patch

from engine import Cancelled, UserError
from gif_check import animation_frames, validate_animation


BLACK = b"\0\0\0"
WHITE = b"\xff\xff\xff"


def screen(width=2, height=1, palette=BLACK + WHITE):
    return b"GIF89a" + pack("<HHBBB", width, height, 128 if palette else 0, 0, 0) + palette


def frame(colors, *, width=2, height=1, x=0, local=b"", transparent=None,
          disposal=1, interlaced=False, compressed=None, delay=10):
    control = pack("<BBBBHBB", 33, 249, 4, disposal << 2 | int(transparent is not None),
                   delay, transparent or 0, 0)
    flags = (128 if local else 0) | (64 if interlaced else 0)
    image = b"," + pack("<HHHHB", x, 0, width, height, flags) + local
    if compressed is None:
        # Clear between literal indices so all fixture codes are three bits.
        codes = [code for color in colors for code in (4, color)] + [5]
        bits = sum(code << (3 * i) for i, code in enumerate(codes))
        compressed = bits.to_bytes((3 * len(codes) + 7) // 8, "little")
    return control + image + bytes((2, len(compressed))) + compressed + b"\0"


class GifCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "opaque-name.bin"

    def validate(self, data, check=lambda: None):
        self.path.write_bytes(data)
        validate_animation(self.path, check)
        self.assertEqual(self.path.read_bytes(), data)

    def reject(self, data):
        with self.assertRaises(UserError):
            self.validate(data)

    def test_real_lzw_and_code_width_transition(self):
        validate_animation(Path(__file__).with_name("Fixtures") / "Original.gif", lambda: None)
        # Clear, 0, 1, dictionary entry 6 (=01), then a four-bit end code.
        self.validate(screen(4) + frame([], width=4, compressed=b"\x44\x5c")
                      + frame([1, 0, 1, 0], width=4) + b";")

    def test_compare_rgba_across_local_palettes(self):
        prefix = screen() + frame([0, 1])
        self.reject(prefix + frame([1, 0], local=WHITE + BLACK) + b";")
        self.validate(prefix + frame([0, 1], local=WHITE + BLACK) + b";")
        self.reject(prefix + frame([0, 1]) + b";")
        self.reject(screen() + frame([0, 0], transparent=0)
                    + frame([1, 1], transparent=1) + b";")

    def test_transparent_partial_rectangles_and_disposal(self):
        overlay = frame([0], width=1, x=1, transparent=0)
        self.reject(screen() + frame([0, 1]) + overlay + b";")
        for disposal in (2, 3):
            self.validate(screen() + frame([0, 1], disposal=disposal) + overlay + b";")
        self.validate(screen() + frame([0, 1]) + frame([0], width=1, x=1) + b";")

    def test_interlaced_rows(self):
        # Five rows are stored in order 0,4,2,1,3.
        prefix = screen(1, 5) + frame([0, 1, 0, 0, 1], width=1, height=5)
        self.reject(prefix + frame([0, 1, 0, 1, 0], width=1, height=5, interlaced=True) + b";")
        self.validate(prefix + frame([0, 1, 0, 0, 1], width=1, height=5, interlaced=True) + b";")

    def test_corruption_after_visible_motion_and_limits(self):
        prefix = screen() + frame([0, 1]) + frame([1, 0])
        for tail in (b"", b";junk", frame([1, 1])[:-2], frame([], compressed=b"\x7c\x01") + b";",
                     frame([0, 2]) + b";", frame([1, 1], x=1) + b";",
                     frame([1]) + b";", frame([0, 1, 1]) + b";",
                     frame([], width=0) + b";"):
            with self.subTest(tail=tail):
                self.reject(prefix + tail)
        self.reject(screen(65535, 65535) + b";")
        self.reject(screen(palette=b"") + frame([0, 1]) + frame([1, 0]) + b";")
        self.reject(screen() + frame([1, 0]) + b";")

    def test_cancellation_propagates(self):
        calls = 0

        def check():
            nonlocal calls
            calls += 1
            if calls == 4:
                raise Cancelled()

        with self.assertRaises(Cancelled):
            self.validate(screen() + frame([0, 1]) + frame([1, 0]) + b";", check)

    def test_export_composition_and_exact_timing(self):
        data = (screen() + frame([0, 1], transparent=0, delay=1)
                + frame([0], width=1, x=1, disposal=3, delay=7)
                + frame([1], width=1, local=WHITE + BLACK, delay=0)
                + frame([1], width=1, transparent=0, disposal=2, delay=123)
                + frame([1], width=1, x=1)[8:] + b";")  # No graphic control.
        self.path.write_bytes(data)
        black, white, clear = BLACK + b"\xff", WHITE + b"\xff", bytes(4)
        self.assertEqual(list(animation_frames(self.path, lambda: None)), [
            (2, 1, clear + white, 10),
            (2, 1, clear + black, 70),
            (2, 1, black + white, 100),
            (2, 1, white + white, 1230),
            (2, 1, clear + white, 100),
        ])
        self.assertEqual(self.path.read_bytes(), data)

    def test_export_interlaced_and_cancel_between_frames(self):
        data = (screen(1, 5) + frame([0, 1, 0, 1, 0], width=1, height=5, interlaced=True)
                + frame([0] * 5, width=1, height=5) + b";")
        self.path.write_bytes(data)
        cancelled = False

        def check():
            if cancelled:
                raise Cancelled()

        frames = animation_frames(self.path, check)
        black, white = BLACK + b"\xff", WHITE + b"\xff"
        self.assertEqual(next(frames), (1, 5, black + white + black + black + white, 100))
        cancelled = True
        with self.assertRaises(Cancelled):
            next(frames)
        self.assertEqual(self.path.read_bytes(), data)

    def test_export_rejects_partial_frozen_and_excessive_work(self):
        first = screen() + frame([0, 1])
        for data in (first + frame([1, 0]), first + frame([0, 1]) + b";"):
            self.path.write_bytes(data)
            with self.assertRaises(UserError):
                list(animation_frames(self.path, lambda: None))
        self.path.write_bytes(first + frame([1, 0]) + frame([0], width=1) + b";")
        with patch("gif_check._MAX_WORK", 5):
            validate_animation(self.path, lambda: None)
            with self.assertRaisesRegex(UserError, "complex"):
                list(animation_frames(self.path, lambda: None))
