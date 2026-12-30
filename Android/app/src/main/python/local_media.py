"""Local files only. All paths belong to a temporary, private per-item directory."""
from pathlib import Path
import json
import struct

from engine import Cancelled, UserError
from gif_check import animation_frames
from media import LIMIT_SECONDS, PRESETS, inspect_gif, verify_export, video_duration
from media_probe import detect

VIDEO = "video/mp4"
GIF = "image/gif"
JPEG = "image/jpeg"
PNG = "image/png"
WEBP = "image/webp"
VIDEO_LIMIT_MS = 120_000
EXTENSIONS = {VIDEO: "mp4", GIF: "gif", JPEG: "jpg", PNG: "png", WEBP: "webp"}
AVC_PRESETS = {"balanced": (720, 1_600_000), "compact": (480, 750_000)}


def choices(mime):
    """Return (output type, edge cap, fps or quality or bitrate, label, conversion note)."""
    options = {}
    if mime == VIDEO:
        for id_, (edge, fps) in PRESETS.items():
            options[id_] = (GIF, edge, fps, f"GIF · {edge} px · {fps} fps", "Silent GIF · up to 30 s")
    if mime in (VIDEO, GIF):
        for id_, (edge, rate) in AVC_PRESETS.items():
            name = "Compress MP4" if mime == VIDEO else "MP4"
            note = f"H.264 · {rate // 1000} kbps · up to 2 min" if mime == VIDEO else "One play · transparency becomes white"
            options[id_] = (VIDEO, edge, rate, f"{name} · {edge} px", note)
    elif mime in (JPEG, PNG, WEBP):
        for target in (PNG, WEBP, JPEG):
            if target == mime:
                continue
            for edge in (0, 1600):
                quality = (90 if not edge else 80) if target == JPEG else 100
                name = "WebP" if target == WEBP else EXTENSIONS[target].upper()
                size = "Original" if not edge else f"{edge} px"
                mode = f"Q{quality}" if target == JPEG else "Lossless"
                note = "Lossy · transparency becomes white" if target == JPEG and mime != JPEG else ""
                options[f"{name}-{edge}"] = (target, edge, quality, f"{name} · {size} · {mode}", note)
    return options


def formats(mime):
    return json.dumps([dict(id=k, label=v[3], note=v[4]) for k, v in choices(mime).items()])


def _check_webp(stream, size, check):
    def invalid():
        raise UserError("Damaged WebP image.")

    stream.seek(4)
    if int.from_bytes(stream.read(4), "little") + 8 != size or stream.read(4) != b"WEBP":
        invalid()
    found = False
    while stream.tell() < size:
        check()
        head = stream.read(8)
        if len(head) < 8:
            invalid()
        tag, length = struct.unpack("<4sI", head)
        end = stream.tell() + length + length % 2
        if end > size:
            invalid()
        if tag in (b"ANIM", b"ANMF") or (tag == b"VP8X" and length and stream.read(1)[0] & 2):
            raise UserError("Animated WebP is not supported.")
        if tag in (b"VP8 ", b"VP8L"):
            if found or length < 5:
                invalid()
            found = True
        stream.seek(end)
    if not found:
        invalid()


def probe(path, check):
    """Use the Android image decoder for final entropy and dimensions checks."""
    check()
    size = path.stat().st_size
    with path.open("rb") as stream:
        head = stream.read(12)
        if head[4:8] != b"ftyp" and size > 64 * 1024 * 1024:
            raise UserError("Image exceeds 64 MB.")
        if head[:4] == b"RIFF":
            _check_webp(stream, size, check)
            return WEBP
        if head.startswith(b"\x89PNG"):
            stream.seek(8)
            while stream.tell() + 8 <= size:
                check()
                length, tag = struct.unpack(">I4s", stream.read(8))
                if tag in (b"acTL", b"fcTL", b"fdAT"):
                    raise UserError("Animated PNG is not supported.")
                if tag == b"IEND":
                    break
                stream.seek(length + 4, 1)
    return detect(path, check)


def _movie(source, target, edge, rate, sink, check):
    count, delay_cs, _ = inspect_gif(source, animated=False, check=check)
    if count < 2:
        raise UserError("Choose an animated GIF.")
    if delay_cs * 10 > VIDEO_LIMIT_MS:
        raise UserError("Choose a GIF up to 2 minutes.")
    elapsed = 0
    for i, (w, h, rgba, delay) in enumerate(animation_frames(source, check)):
        if elapsed + delay > VIDEO_LIMIT_MS:
            raise UserError("Choose a GIF up to 2 minutes.")
        if i == 0:
            sink.startMovie(str(target), w, h, edge, rate)
        sink.frame(rgba, elapsed * 1000)
        elapsed += delay
        sink.onProgress(i + 1, count)
        check()
    sink.finishMovie(elapsed * 1000)
    return elapsed


def convert(path, name, expected, choice, sink):
    """Only call on a disposable input copy. The Java owner removes the job directory."""
    from mobile import prepare_video

    def check():
        if sink.isCancelled():
            raise Cancelled()

    source = Path(path)
    try:
        mime = probe(source, check)
        opts = choices(mime)
        if mime != expected or choice not in opts:
            raise UserError("File changed. Choose it again.")
        output, edge, quality, _, _ = opts[choice]
        if not name or name != Path(name).name or name in (".", ".."):
            raise UserError("Invalid output name.")
        target = source.with_name(name + "." + EXTENSIONS[output])
        if target.exists():
            raise UserError("This output already exists.")
        check()
        if mime == VIDEO:
            duration = prepare_video(source)
            if duration <= 0:
                raise UserError("Cannot read video timing.")
            if output == GIF:
                if duration > LIMIT_SECONDS * 1000:
                    raise UserError("Choose a video up to 30 seconds for GIF.")
                error = sink.encode(str(source), str(target), edge, quality, LIMIT_SECONDS, duration)
                check()
                if error:
                    raise UserError(str(error))
                verify_export(target, quality, duration, check)
            else:
                if duration > VIDEO_LIMIT_MS:
                    raise UserError("Choose a video up to 2 minutes.")
                sink.compress(str(source), str(target), edge, quality, duration)
                check()
                if target.stat().st_size >= source.stat().st_size:
                    raise UserError("No size reduction. Keep the original.")
        elif mime == GIF:
            duration = _movie(source, target, edge, quality, sink, check)
        else:
            sink.still(str(source), str(target), output, edge, quality)
        check()
        if probe(target, check) != output:
            raise UserError("Output format verification failed.")
        if output == VIDEO and abs(video_duration(target) - duration) > 20:
            raise UserError("Output duration mismatch.")
        check()
        return json.dumps({"path": str(target)})
    except Cancelled:
        return json.dumps({"cancelled": True})
    except UserError as exc:
        return json.dumps({"error": str(exc).replace("Download again.", "Choose another file.")})
    except MemoryError:
        return json.dumps({"error": "Not enough memory. Try a smaller file."})
    except Exception:
        if sink.isCancelled():
            return json.dumps({"cancelled": True})
        return json.dumps({"error": "Could not convert this file. Try a different size."})
