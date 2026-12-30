"""Bounded, content-based checks for Perch downloads and exports.

These checks validate containers, not video codecs. GIF frame verification is
performed by the GIF reader. No file is loaded in full or extracted here.
"""
from bisect import bisect_right
from pathlib import Path
import re
import struct
import zlib


def _require(condition, message="Incomplete or invalid media. Download again."):
    if not condition:
        from engine import UserError
        raise UserError(message)


def _read(f, size):
    data = f.read(size)
    _require(len(data) == size)
    return data


def _number(f, width=4):
    return int.from_bytes(_read(f, width), "big")


def _png_rows(width, height, bits, interlace):
    passes = [(0, 0, 1, 1)] if not interlace else [
        (0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
        (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]
    for x, y, dx, dy in passes:
        if width > x:
            line = 1 + (((width - x + dx - 1) // dx) * bits + 7) // 8
            for _ in range(y, height, dy):
                yield line


def _png(f, size, check):
    f.seek(8)
    palette = started = ended = False
    decoder = zlib.decompressobj()
    pending = 0
    for index in range(65536):
        check()
        length, tag = struct.unpack(">I4s", _read(f, 8))
        _require(f.tell() + length + 4 <= size and tag.isalpha())
        if index == 0:
            _require(tag == b"IHDR" and length == 13)
            width, height, depth, color, comp, filt, interlace = struct.unpack(">IIBBBBB", _read(f, 13))
            channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
            _require(max(width, height) <= 65535 and 0 < width * height <= 64_000_000 and color in channels and
                     comp == filt == 0 and interlace <= 1 and depth in (1, 2, 4, 8, 16))
            _require(depth >= 8 or color in (0, 3))
            _require(color != 3 or depth <= 8)
            rows = _png_rows(width, height, channels[color] * depth, interlace)
            f.seek(-13, 1)
        elif tag == b"PLTE":
            _require(not started and not palette and color not in (0, 4))
            _require(0 < length <= 768 and length % 3 == 0 and (color != 3 or length <= 3 << depth))
            palette = True
        elif tag == b"IDAT":
            _require(not ended and (color != 3 or palette))
            started = True
        elif tag == b"IEND":
            _require(length == 0 and started and decoder.eof and not pending and next(rows, None) is None)
        else:
            _require(tag[0] & 32)
            ended = started
        crc = zlib.crc32(tag)
        while length:
            check()
            data = _read(f, min(length, 65536))
            length -= len(data)
            crc = zlib.crc32(data, crc)
            if tag == b"IDAT":
                while data:
                    check()
                    decoded = decoder.decompress(data, 65536)
                    _require(not decoder.unused_data)
                    data = decoder.unconsumed_tail
                    pos = 0
                    while pos < len(decoded):
                        if not pending:
                            pending = next(rows, 0)
                            _require(pending and decoded[pos] <= 4)
                        used = min(pending, len(decoded) - pos)
                        pending -= used
                        pos += used
        _require(crc == _number(f))
        if tag == b"IEND":
            _require(f.tell() == size)
            return
    _require(False)


def _jpeg_scan(f, check):
    """Locate the next marker without interpreting stuffed FF bytes as markers."""
    start = f.tell()
    while True:
        check()
        data = f.read(65536)
        _require(data)
        marker = re.search(rb"\xff[^\x00\xd0-\xd7]", data)
        if marker:
            f.seek(marker.start() - len(data), 1)
            _require(f.tell() > start)
            return
        if data.endswith(b"\xff"):
            _require(len(data) > 1)
            f.seek(-1, 1)


def _jpeg(f, size, check):
    f.seek(2)
    components, scanned, quant, huffman = {}, set(), set(), set()
    for _ in range(65536):
        check()
        _require(_number(f, 1) == 255)
        tag = _number(f, 1)
        while tag == 255:
            check()
            tag = _number(f, 1)
        if tag == 0xd9:
            _require(components and scanned == set(components) and f.tell() == size)
            return
        length = _number(f, 2)
        _require(length >= 2)
        data = _read(f, length - 2)
        if tag in (0xc0, 0xc1, 0xc2):
            _require(not components and len(data) >= 6)
            precision, height, width, count = struct.unpack_from(">BHHB", data)
            _require(precision == 8 and 0 < width * height <= 64_000_000 and
                     0 < count <= 4 and len(data) == 6 + 3 * count)
            for key, sampling, table in struct.iter_unpack(">BBB", data[6:]):
                _require(key not in components and 1 <= sampling >> 4 <= 4 and 1 <= sampling & 15 <= 4)
                components[key] = table
        elif tag in (0xc4, 0xdb):
            pos = 0
            while pos < len(data):
                table = data[pos]
                if tag == 0xdb:
                    _require(table >> 4 <= 1 and table & 15 <= 3)
                    quant.add(table & 15)
                    pos += 1 + 64 * ((table >> 4) + 1)
                else:
                    _require(table >> 4 <= 1 and table & 15 <= 3)
                    count = sum(data[pos + 1:pos + 17])
                    _require(0 < count <= 256)
                    huffman.add(table)
                    pos += 17 + count
            _require(pos == len(data) and pos)
        elif tag == 0xda:
            _require(data and 0 < data[0] <= len(components) and len(data) == 4 + data[0] * 2)
            _require(data[-3] <= data[-2] <= 63)
            for key, tables in struct.iter_unpack(">BB", data[1:-3]):
                _require(key in components and components[key] in quant)
                if data[-3] == 0:
                    _require(tables >> 4 in huffman)
                if data[-2] > 0:
                    _require((16 | (tables & 15)) in huffman)
                scanned.add(key)
            _jpeg_scan(f, check)
        else:
            _require(0xe0 <= tag <= 0xef or tag == 0xfe or (tag == 0xdd and length == 4))
    _require(False)


def _zip(f, size):
    # EOCD and central directory for regular, non-empty Perch ZIP exports.
    f.seek(max(0, size - 65557))
    tail = f.read()
    pos = tail.rfind(b"PK\x05\x06")
    _require(pos >= 0 and pos + 22 <= len(tail))
    disk, cdisk, n, count, length, offset, comment = struct.unpack_from("<4H2IH", tail, pos + 4)
    _require(disk == cdisk == 0 and n == count and count and pos + 22 + comment == len(tail))
    _require(offset + length == size - len(tail) + pos and length >= count * 46)
    f.seek(offset)
    _require(_read(f, 4) == b"PK\x01\x02")


class _Mp4:
    """Validate sample locations without reading the (potentially large) mdat."""

    def __init__(self, f, check):
        self.f = f
        self.check = check
        self.remaining = 100000
        self.samples = 0
        self.video = set()
        self.populated = set()

    def boxes(self, bounds):
        start, end = bounds
        result = {}
        while start < end:
            self.check()
            self.remaining -= 1
            _require(self.remaining >= 0 and end - start >= 8)
            self.f.seek(start)
            length, name = struct.unpack(">I4s", _read(self.f, 8))
            if length == 1:
                _require(end - start >= 16)
                length = _number(self.f, 8)
            stop = start + length if length else end
            _require(self.f.tell() <= stop <= end)
            _require(name not in (b"pssh", b"sinf", b"tenc", b"encv", b"enca", b"senc"),
                     "Protected media is not supported.")
            result.setdefault(name, []).append((self.f.tell(), stop))
            start = stop
        return result

    @staticmethod
    def one(boxes, key):
        values = boxes.get(key, ())
        _require(len(values) == 1)
        return values[0]

    def field(self, bounds, offset, width=4):
        start, end = bounds
        _require(start + offset + width <= end)
        self.f.seek(start + offset)
        return _number(self.f, width)

    def records(self, bounds, spec):
        record = struct.Struct(spec)
        start, end = bounds
        n = self.field(bounds, 4)
        _require(n <= 2_000_000 and start + 8 + record.size * n == end)
        for first in range(0, n, 1024):
            self.check()
            self.f.seek(start + 8 + first * record.size)
            yield from record.iter_unpack(_read(self.f, min(n - first, 1024) * record.size))

    def extent(self, start, length):
        index = bisect_right(self.starts, start) - 1
        _require(index >= 0 and length > 0 and start + length <= self.ends[index])

    def progressive(self, stbl, descriptions, track_id):
        sizes = self.one(stbl, b"stsz")
        uniform = self.field(sizes, 4)
        total = self.field(sizes, 8)
        self.samples += total
        _require(self.samples <= 2_000_000 and sizes[1] - sizes[0] == 12 + (0 if uniform else 4 * total))
        if not total:
            return
        timing = self.records(self.one(stbl, b"stts"), ">II")
        _require(sum(n for n, _ in timing) == total)
        if b"ctts" in stbl:
            # Offsets may be signed. Count samples without interpreting offsets
            # or rejecting reserved flag bits that Perch repairs before decode.
            offsets = self.records(self.one(stbl, b"ctts"), ">II")
            _require(sum(n for n, _ in offsets) == total)
        offsets = (self.records(self.one(stbl, b"stco"), ">I") if b"stco" in stbl
                   else self.records(self.one(stbl, b"co64"), ">Q"))
        mapping = self.records(self.one(stbl, b"stsc"), ">III")
        entry = next(mapping, None)
        _require(entry and entry[0] == 1)
        per_chunk = consumed = 0
        for index, (offset,) in enumerate(offsets, 1):
            if entry and entry[0] == index:
                _, per_chunk, desc = entry
                _require(per_chunk and 1 <= desc <= descriptions)
                entry = next(mapping, None)
                _require(not entry or entry[0] > index)
            _require(consumed + per_chunk <= total)
            length = uniform * per_chunk
            if not uniform:
                self.f.seek(sizes[0] + 12 + consumed * 4)
                for first in range(0, per_chunk, 4096):
                    self.check()
                    count = min(per_chunk - first, 4096)
                    values = struct.unpack(f">{count}I", _read(self.f, 4 * count))
                    _require(min(values) > 0)
                    length += sum(values)
            self.extent(offset, length)
            consumed += per_chunk
        _require(consumed == total and not entry)
        self.populated.add(track_id)

    def track(self, bounds):
        trak = self.boxes(bounds)
        header = self.one(trak, b"tkhd")
        track_id = self.field(header, 20 if self.field(header, 0, 1) else 12)
        mdia = self.boxes(self.one(trak, b"mdia"))
        video = self.field(self.one(mdia, b"hdlr"), 8) == int.from_bytes(b"vide", "big")
        stbl = self.boxes(self.one(self.boxes(self.one(mdia, b"minf")), b"stbl"))
        sample = self.one(stbl, b"stsd")
        count = self.field(sample, 4)
        entries = self.boxes((sample[0] + 8, sample[1]))
        _require(count and count == sum(map(len, entries.values())))
        if not video:
            return
        clock = self.one(mdia, b"mdhd")
        _require(self.field(clock, 20 if self.field(clock, 0, 1) else 12))
        _require(track_id and track_id not in self.video)
        self.video.add(track_id)
        codecs = {b"avc1": b"avcC", b"avc3": b"avcC", b"hev1": b"hvcC", b"hvc1": b"hvcC",
                  b"vp09": b"vpcC", b"av01": b"av1C", b"mp4v": b"esds"}
        for tag, variants in entries.items():
            _require(tag in codecs, "Unsupported MP4 video codec.")
            for entry in variants:
                _require(self.field(entry, 24, 2) and self.field(entry, 26, 2))
                codec = self.one(self.boxes((entry[0] + 78, entry[1])), codecs[tag])
                _require(codec[1] - codec[0] >= 4)
                if codecs[tag] == b"avcC":
                    _require(codec[1] - codec[0] >= 7 and self.field(codec, 0, 1) == 1)
        self.progressive(stbl, count, track_id)

    def fragment(self, bounds, defaults):
        # ISO BMFF offsets can refer to the moof or the preceding traf's end.
        start = bounds[0] - 8
        self.f.seek(start)
        if _read(self.f, 8) == (bounds[1] - start + 8).to_bytes(8, "big"):
            start -= 8
        previous = start
        for traf in self.boxes(bounds).get(b"traf", ()):
            parts = self.boxes(traf)
            header = self.one(parts, b"tfhd")
            flags = self.field(header, 0)
            track = self.field(header, 4)
            _require(track in defaults)
            base = start if flags & 0x20000 else previous
            if flags & 1:
                base = self.field(header, 8, 8)
            pos = 8 + (8 if flags & 1 else 0) + (4 if flags & 2 else 0) + (4 if flags & 8 else 0)
            default = self.field(header, pos) if flags & 16 else defaults[track]
            offset = base
            for run in parts.get(b"trun", ()):
                mask = self.field(run, 0)
                count = self.field(run, 4)
                self.samples += count
                _require(self.samples <= 2_000_000)
                if mask & 1:
                    delta = self.field(run, 8)
                    offset = base + (delta if delta < 2**31 else delta - 2**32)
                head = 8 + (4 if mask & 1 else 0) + (4 if mask & 4 else 0)
                stride = ((mask >> 8) & 15).bit_count() * 4
                _require(head + count * stride == run[1] - run[0])
                if not count:
                    continue
                length = 0
                if mask & 0x200:
                    self.f.seek(run[0] + head)
                    for first in range(0, count, 1024):
                        self.check()
                        data = _read(self.f, stride * min(1024, count - first))
                        for i in range(4 if mask & 0x100 else 0, len(data), stride):
                            sample = struct.unpack_from(">I", data, i)[0]
                            _require(sample or track not in self.video)
                            length += sample
                else:
                    length = count * default
                self.extent(offset, length)
                offset += length
                self.populated.add(track)
            previous = offset

    def verify(self, size):
        root = self.boxes((0, size))
        ftyp = self.one(root, b"ftyp")
        _require(ftyp[1] - ftyp[0] >= 8)
        data = root.get(b"mdat", ())
        _require(data)
        self.starts = [a for a, b in data]
        self.ends = [b for a, b in data]
        moov = self.boxes(self.one(root, b"moov"))
        clock = self.one(moov, b"mvhd")
        _require(self.field(clock, 20 if self.field(clock, 0, 1) else 12))
        for track in moov.get(b"trak", ()):
            self.track(track)
        _require(self.video, "MP4 contains no video track.")
        defaults = {}
        for box in moov.get(b"mvex", ()):
            for trex in self.boxes(box).get(b"trex", ()):
                defaults[self.field(trex, 4)] = self.field(trex, 16)
        for fragment in root.get(b"moof", ()):
            self.fragment(fragment, defaults)
        _require(self.video <= self.populated)


def detect(path, check=lambda: None):
    """Identify a local candidate by its bytes. Reject incomplete containers."""
    from engine import UserError
    check()
    try:
        with Path(path).open("rb") as f:
            size = f.seek(0, 2)
            f.seek(0)
            head = f.read(12)
            if head[:6] in (b"GIF87a", b"GIF89a"):
                return "image/gif"
            if head.startswith(b"\x89PNG\r\n\x1a\n"):
                _png(f, size, check)
                return "image/png"
            if head.startswith(b"\xff\xd8\xff"):
                _jpeg(f, size, check)
                return "image/jpeg"
            if head[4:8] == b"ftyp":
                _Mp4(f, check).verify(size)
                return "video/mp4"
            if head.startswith(b"PK\x03\x04"):
                _zip(f, size)
                return "application/zip"
    except (OSError, zlib.error, struct.error) as exc:
        raise UserError("Cannot read this media file. Download again.") from exc
    raise UserError("Unknown media format. Download again.")
