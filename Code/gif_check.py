"""Validate original GIFs and stream composited RGBA frames for local export."""
from itertools import chain
from pathlib import Path
from struct import unpack

from engine import UserError


_CLEAR = b"\0\0\0\0"
_MAX_CANVAS = 4 * 1024 * 1024
_MAX_WORK = 256 * 1024 * 1024


def _require(ok):
    if not ok:
        raise UserError("Invalid or incomplete GIF data.")


def _decode(read, area, palette_size, check):
    """Decode GIF's variable-width, least-significant-bit-first LZW stream."""
    minimum = read(1)[0]
    _require(2 <= minimum <= 8)
    clear = 1 << minimum
    end = clear + 1
    table = [bytes((i,)) for i in range(clear)] + [None] * (4096 - clear)
    width = minimum + 1
    next_code = end + 1
    previous = None
    bits = count = 0
    blocks = 0
    pixels = bytearray()
    while True:
        size = read(1)[0]
        _require(size)
        data = read(size)
        # Android cancellation crosses the Python/Java bridge. Poll at most
        # every 128 sub-blocks (under 32 KiB) rather than for each byte.
        if blocks % 128 == 0:
            check()
        blocks += 1
        for pos, byte in enumerate(data):
            bits |= byte << count
            count += 8
            while count >= width:
                code = bits & ((1 << width) - 1)
                bits >>= width
                count -= width
                if code == clear:
                    previous = None
                    next_code = end + 1
                    width = minimum + 1
                    continue
                if code == end:
                    # FFmpeg can pad a byte-aligned end code with a zero byte,
                    # including in a separate sub-block at the 255-byte boundary.
                    tail = data[pos + 1:]
                    _require(len(pixels) == area and not any(tail))
                    while extra := read(1)[0]:
                        check()
                        _require(not any(read(extra)))
                    if palette_size < clear:
                        _require(max(pixels) < palette_size)
                    return pixels
                if code < next_code:
                    entry = table[code]
                elif code == next_code and previous:
                    entry = previous + previous[:1]
                else:
                    raise UserError("Invalid GIF compression data.")
                if len(pixels) + len(entry) > area:
                    raise UserError("GIF frame exceeds its declared size.")
                pixels.extend(entry)
                if previous and next_code < 4096:
                    table[next_code] = previous + entry[:1]
                    next_code += 1
                    if next_code == 1 << width and width < 12:
                        width += 1
                previous = entry


def _palette(read, flags):
    if not flags & 128:
        return ()
    return tuple(read(3) + b"\xff" for _ in range(2 << (flags & 7)))


def _overlay(base, row, palette, transparent):
    if transparent is None or transparent not in row:
        return b"".join(map(palette.__getitem__, row))
    if row.count(transparent) == len(row):
        return base
    return b"".join(base[i*4:i*4+4] if color == transparent else palette[color]
                    for i, color in enumerate(row))


def validate_animation(path, check):
    """Require visible motion, then finish validating all remaining LZW data."""
    for _ in _frames(path, check, render=False):
        pass


def animation_frames(path, check):
    """Yield (width, height, straight RGBA bytes, delay in ms) for one play.

    Positive GIF delays use their exact centisecond values. Frames without a
    delay or with a zero delay are held for 100 ms. Exhaust the iterator before
    publishing the output so the trailer and visible motion are also checked.
    """
    return _frames(path, check, render=True)


def _frames(path, check, render):
    """Canvas rows are immutable and shared until changed."""
    check()
    if Path(path).stat().st_size > 64 * 1024 * 1024:
        raise UserError("Image exceeds 64 MB.")
    with open(path, "rb") as stream:
        def read(n):
            data = stream.read(n)
            _require(len(data) == n)
            return data

        _require(read(6) in (b"GIF87a", b"GIF89a"))
        width, height, flags, background, _ = unpack("<HHBBB", read(7))
        _require(width and height)
        if width * height > _MAX_CANVAS or max(width, height) > 8192:
            raise UserError("GIF dimensions exceed the validation limit.")
        global_table = _palette(read, flags)
        _require(not global_table or background < len(global_table))
        canvas = first = control = None
        motion = False
        work = frames = 0
        while True:
            check()
            tag = read(1)
            if tag == b";":
                _require(control is None and not stream.read(1))
                break
            if tag == b"!":
                extension = read(1)[0]
                if extension == 0xf9:
                    _require(control is None and read(1) == b"\x04")
                    packed, delay, color = unpack("<BHB", read(4))
                    disposal = packed >> 2 & 7
                    _require(disposal <= 3 and read(1) == b"\0")
                    control = disposal, color if packed & 1 else None, delay
                else:
                    if extension == 1:
                        raise UserError("GIF text overlays are not supported.")
                    blocks = 0
                    while size := read(1)[0]:
                        read(size)
                        if blocks % 128 == 0:
                            check()
                        blocks += 1
                continue

            _require(tag == b",")
            x, y, w, h, flags = unpack("<HHHHB", read(9))
            _require(w and h and x + w <= width and y + h <= height)
            frames += 1
            # Local conversion has to emit the full canvas even for tiny patches.
            work += width * height if render else h * (w if motion else width)
            if frames > 4096 or work > _MAX_WORK:
                raise UserError("GIF is too complex to verify.")
            palette = _palette(read, flags) or global_table
            disposal, transparent, delay = control or (0, None, 0)
            control = None
            _require(palette and (transparent is None or transparent < len(palette)))
            pixels = _decode(read, w * h, len(palette), check)
            if motion and not render:
                continue
            fill = _CLEAR if transparent is not None or not global_table else global_table[background]
            if canvas is None:
                canvas = [fill * width] * height
            displayed = canvas.copy() if disposal == 3 else canvas
            rows = range(h)
            if flags & 64:
                rows = chain(range(0, h, 8), range(4, h, 8), range(2, h, 4), range(1, h, 2))
            start, stop = x * 4, (x + w) * 4
            for number, row in enumerate(rows):
                if number % 32 == 0:
                    check()
                old = canvas[y + row]
                indices = pixels[number*w:(number+1)*w]
                patch = _overlay(old[start:stop], indices, palette, transparent)
                displayed[y + row] = old[:start] + patch + old[stop:]
            if not motion and first is None:
                first = displayed.copy()
            elif not motion and displayed != first:
                motion = True
                first = None
                if not render:
                    canvas = displayed = None
                    continue
            if render:
                check()
                yield width, height, b"".join(displayed), (delay or 10) * 10
            if disposal == 2:
                blank = fill * w
                for i in range(y, y + h):
                    if (i - y) % 32 == 0:
                        check()
                    canvas[i] = canvas[i][:start] + blank + canvas[i][stop:]
        if not motion:
            raise UserError("No visible animation in the downloaded GIF.")
