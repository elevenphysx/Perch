"""Perch media metadata, output policy and transactional file handling."""
from pathlib import Path
from urllib.parse import urlsplit
import re
import tempfile
import zipfile

from engine import Cancelled, UserError, available_formats, friendly_error, normalize_url, publish_file, format_label
from gif_check import validate_animation
from media_probe import detect

PRESETS = {"standard": (480, 15), "small": (320, 10), "fine": (640, 20)}
LIMIT_SECONDS = 30
PREVIEW_BYTES = 6 * 1024 * 1024


def links(text):
    values = re.findall(r'(?<![\w./@])(?:https?://)?(?:(?:www|mobile)\.)?(?:x|twitter)\.com/[^\s<>，。；,;]+', text, re.I)
    if not values:
        return [normalize_url(text)]
    result = {}
    for value in values:
        value = value.rstrip('.,);]）】')
        try:
            result[normalize_url(value)] = None
        except UserError:
            if len(values) == 1:
                raise
            result[value] = None
    return list(result)


def media_key(item):
    # Syndication may reuse a post ID for several photos. Keep their paths distinct.
    fmt = item["formats"][0]
    url = urlsplit(fmt.get("url") or "")
    # Use an empty ID for unidentified media shared across quoted posts.
    ident = item.get("media_id", item["info"].get("id"))
    return (item.get("kind", "video"), str(ident or ""), url.hostname, url.path)


def parse_posts(engine, urls, progress, existing=()):
    result, failures = [], []
    seen = {media_key(item) for item in existing}
    budget = PREVIEW_BYTES - sum(item.get("preview_bytes", 0) for item in existing)
    for pos, url in enumerate(urls, 1):
        engine.check_cancel()
        progress({"message": f"Finding media · {pos}/{len(urls)}"})
        try:
            url = normalize_url(url)
        except UserError as exc:
            failures.append(("", str(exc)))
            continue
        try:
            for item in engine.parse(url):
                engine.check_cancel()
                key = media_key(item)
                if key in seen:
                    continue
                item["source"] = url
                thumb = engine.thumbnail(item["info"]) if budget > 0 else b""
                item["thumbnail"] = thumb if len(thumb) <= budget else b""
                item["preview_bytes"] = len(item["thumbnail"])
                budget -= len(thumb)
                seen.add(key)
                result.append(item)
        except Cancelled:
            raise
        except Exception as exc:
            failures.append((url, friendly_error(exc)))
    engine.check_cancel()
    if not result and not existing:
        raise UserError(failures[0][1] if failures else "No supported media found.")
    return result, failures


def trusted(url):
    try:
        parsed = urlsplit(url or "")
        return (parsed.scheme == "https" and (parsed.hostname or "").endswith(".twimg.com")
                and not parsed.username and not parsed.password and parsed.port in (None, 443))
    except ValueError:
        return False


def attachments(status, url):
    """Use raw X metadata before the video extractor drops type and photos."""
    items, seen = [], set()
    for post in (status, status.get("quoted_status") or {}):
        if (post.get("user") or {}).get("protected"):
            continue
        for media in (post.get("extended_entities") or {}).get("media", []):
            kind = media.get("type")
            if kind not in ("photo", "video", "animated_gif") or media.get("has_drm"):
                continue
            source = media.get("media_url_https") or media.get("media_url")
            vi = media.get("video_info") or {}
            if vi.get("has_drm"):
                continue
            sizes = media.get("original_info") or (media.get("sizes") or {}).get("large") or {}
            w = sizes.get("width") or sizes.get("w")
            h = sizes.get("height") or sizes.get("h")
            formats = []
            for variant in vi.get("variants", []):
                path = variant.get("url")
                if not trusted(path) or variant.get("has_drm"):
                    continue
                mime = (variant.get("content_type") or "").split(";", 1)[0].strip().lower()
                if mime == "image/gif":
                    kind, source = "gif", path
                    break
                if mime not in ("video/mp4", "", "application/octet-stream"):
                    continue
                if mime != "video/mp4" and urlsplit(path).path.lower().endswith((".m3u8", ".mpd")):
                    continue
                dim = re.search(r'/(\d+)x(\d+)/', path)
                width, height = map(int, dim.groups()) if dim else (w, h)
                formats.append(dict(format_id=f"mp4-{len(formats)}", ext="mp4", protocol="https",
                                    url=path, width=width, height=height,
                                    tbr=(variant.get("bitrate") or variant.get("bit_rate") or 0) / 1000))
            if kind in ("photo", "gif") or (kind == "animated_gif" and not formats):
                if not trusted(source):
                    continue
                if kind == "animated_gif":
                    kind = "gif"
                formats = [dict(format_id="image", url=source, width=w, height=h)]
            else:
                formats = available_formats({"formats": formats})
            if not formats:
                continue
            author = (post.get("user") or {}).get("screen_name") or "Twitter"
            title = (post.get("full_text") or post.get("text") or "").split("https://t.co/")[0].strip()
            media_id = media.get("id_str") or media.get("id")
            ident = str(media_id or url.split("/")[-1])
            info = dict(id=ident, title=title[:140] or f"@{author} · {kind}", uploader_id=author,
                        thumbnail=source, formats=formats, extractor="twitter", extractor_key="Twitter",
                        duration=(vi.get("duration_millis") or 0) / 1000 or None)
            item = dict(kind=kind, info=info, formats=formats, source=url, media_id=media_id)
            key = media_key(item)
            if key not in seen:
                items.append(item)
                seen.add(key)
    return items


def outputs(item):
    kind = item.get("kind", "video")
    if kind == "photo":
        return [("image", "Original image"), ("static", "GIF · static image")]
    if kind == "gif":
        return [("image", "GIF · original")]
    video = [(f["format_id"], format_label(f)) for f in item["formats"]]
    gifs = [(k, f"GIF · {w}px · {fps} fps") for k, (w, fps) in PRESETS.items()]
    return gifs + video if kind == "animated_gif" else video + gifs


def video_duration(path):
    """Read video sample durations, excluding B-frame padding in the movie header."""
    with open(path, "rb") as f:
        def number(count=4):
            data = f.read(count)
            if len(data) != count:
                raise EOFError()
            return int.from_bytes(data, "big")

        def boxes(bounds):
            start, end = bounds
            while start + 8 <= end:
                f.seek(start)
                length, kind = number(), f.read(4)
                if length == 1:
                    length = number(8)
                if length < f.tell() - start or start + length > end:
                    return
                yield kind, (f.tell(), start + length)
                start += length

        def header(bounds):
            f.seek(bounds[0])
            size = 8 if number(1) == 1 else 4
            f.seek(3 + 2 * size, 1)
            scale, ticks = number(), number(size)
            return scale, ticks if ticks < (1 << (8 * size)) - 1 else 0

        movie_ms = 0
        try:
            moov = next(b for k, b in boxes((0, path.stat().st_size)) if k == b'moov')
            scale, ticks = header(next(b for k, b in boxes(moov) if k == b'mvhd'))
            if scale:
                movie_ms = min(2147483647, round(ticks * 1000 / scale))
            for kind, track in boxes(moov):
                if kind != b'trak':
                    continue
                mdia = dict(boxes(dict(boxes(track))[b'mdia']))
                f.seek(mdia[b'hdlr'][0] + 8)
                if f.read(4) != b'vide':
                    continue
                scale, media_ticks = header(mdia[b'mdhd'])
                start, end = dict(boxes(dict(boxes(mdia[b'minf']))[b'stbl']))[b'stts']
                f.seek(start + 4)
                count = number()
                if not scale or count > 65536 or f.tell() + count * 8 > end:
                    break
                ticks = sum(number() * number() for _ in range(count))
                if not ticks:
                    break
                # With reordered VFR samples, DTS can end before the last displayed PTS.
                if count > 1 and media_ticks:
                    ticks = media_ticks
                ms = round(ticks * 1000 / scale)
                if 0 < ms <= 2147483647:
                    if movie_ms and ms > movie_ms + 250:
                        raise UserError("Conflicting video timing. Save the original MP4.")
                    return min(movie_ms or ms, ms)
        except (KeyError, EOFError, StopIteration):
            pass
        return movie_ms


def inspect_gif(path, animated=True, target_ms=0, check=lambda: None):
    """Walk actual GIF blocks, including local palettes and GCE delays."""
    with open(path, 'r+b' if target_ms else 'rb') as stream:
        def read(n):
            data = stream.read(n)
            if len(data) != n:
                raise UserError("Incomplete GIF data.")
            return data

        def blocks():
            while size := read(1)[0]:
                yield read(size)

        def table(flags):
            if flags & 128:
                read(6 << (flags & 7))

        if read(6) not in (b"GIF89a", b"GIF87a"):
            raise UserError("Invalid GIF header.")
        table(read(7)[4])
        frames = delay = 0
        last_delay = 0
        loop = None
        while True:
            check()
            tag = read(1)
            if tag == b";":
                break
            if tag == b",":
                descriptor = read(9)
                if descriptor[4:6] == bytes(2) or descriptor[6:8] == bytes(2):
                    raise UserError("Invalid GIF dimensions.")
                table(descriptor[8])
                if not 2 <= read(1)[0] <= 8:
                    raise UserError("Invalid GIF compression.")
                if not sum(len(chunk) for chunk in blocks()):
                    raise UserError("Empty GIF frame.")
                frames += 1
            elif tag == b"!":
                code = read(1)
                chunks = blocks()
                head = next(chunks, b"")
                if code == b"\xf9":
                    if len(head) != 4:
                        raise UserError("Invalid GIF frame control.")
                    last_delay = int.from_bytes(head[1:3], "little")
                    delay_offset = stream.tell() - len(head) + 1
                    delay += last_delay
                if head == b"NETSCAPE2.0":
                    loop = int.from_bytes(next(chunks, b"")[1:3], "little")
                for _ in chunks:
                    pass
            else:
                raise UserError("Invalid GIF frame.")
        if stream.read(1):
            raise UserError("Unexpected data after GIF trailer.")
        if not frames or (animated and (frames < 2 or not delay)):
            raise UserError("No timed animation found. Try a different source.")
        if target_ms and last_delay:
            # FFmpeg duplicates the penultimate delay. Correct only rounding at EOF.
            diff = (target_ms + 5) // 10 - delay
            if diff and abs(diff) <= last_delay and last_delay + diff >= 2:
                stream.seek(delay_offset)
                stream.write((last_delay + diff).to_bytes(2, "little"))
                delay += diff
        return frames, delay, loop


def verify_export(target, fps, duration, check):
    frames, delay, loop = inspect_gif(target, bool(fps), check=check)
    if fps and duration and (frames != max(2, (duration * fps + 500) // 1000)
            or delay != (duration + 5) // 10):
        raise UserError("Incomplete GIF timing. Save the original MP4.")
    if (not fps and frames != 1) or (fps and (loop != 0 or delay > LIMIT_SECONDS * 100)):
        raise UserError("GIF verification failed.")


def save(engine, item, choice, folder, progress, convert, number=0):
    if choice not in dict(outputs(item)):
        raise UserError("Select a valid output.")
    destination = Path(folder)
    destination.mkdir(parents=True, exist_ok=True)
    prefix = f"{number:03d} - " if number else ""
    if not prefix and choice not in (*PRESETS, "image", "static"):
        return engine.download(item, choice, folder, progress)
    with tempfile.TemporaryDirectory(dir=destination, prefix=".Perch-") as temp:
        root = Path(temp)
        encode = choice in PRESETS or choice == "static"
        if choice in ("image", "static"):
            fmt = item["formats"][0]
            raw = root / "source"
            with engine.downloader() as ydl, ydl.urlopen(fmt["url"]) as response, raw.open("wb") as out:
                while chunk := response.read(65536):
                    engine.check_cancel()
                    out.write(chunk)
                    if out.tell() > 64 * 1024 * 1024:
                        raise UserError("Image exceeds 64 MB.")
                expected = response.headers.get("Content-Length")
                if expected and expected.isdecimal() and not response.headers.get("Content-Encoding") and int(expected) != out.tell():
                    raise UserError("Incomplete image. Download again.")
            mime = detect(raw, engine.check_cancel)
            if mime == "video/mp4" and item.get("kind") == "gif":
                # X sometimes advertises an animation as a GIF but serves a silent MP4.
                choice, encode = "standard", True
            elif item.get("kind") == "gif" and mime != "image/gif":
                raise UserError("The server returned a still image instead of an animation.")
            elif mime == "image/gif" and choice == "static":
                raise UserError("This is already a GIF. Choose the original image.")
            elif not mime.startswith("image/"):
                raise UserError("The server did not return an image.")
            ext = {"image/gif": "gif", "image/jpeg": "jpg", "image/png": "png", "video/mp4": "mp4"}[mime]
            ident = re.sub(r"[^A-Za-z0-9_-]", "", str(item["info"]["id"]))[:48]
            source = raw.rename(root / f"Perch - {ident}.{ext}")
        else:
            if choice in PRESETS and (item["info"].get("duration") or 0) > LIMIT_SECONDS:
                raise UserError("GIF limit is 30 seconds. Save this clip as MP4.")
            fmt_id = item["formats"][0]["format_id"] if choice in PRESETS else choice
            request = dict(item, gif_input=True) if encode else item
            source = Path(engine.download(request, fmt_id, temp, progress))
            if encode:
                mime = detect(source, engine.check_cancel)
                if mime not in ("image/gif", "video/mp4"):
                    raise UserError("Unsupported animation source.")
                encode = mime != "image/gif"
            else:
                mime = "video/mp4"
        engine.check_cancel()
        if mime == "image/gif":
            inspect_gif(source, check=engine.check_cancel)
            validate_animation(source, engine.check_cancel)
        if encode:
            static = choice == "static"
            target = root / (source.stem + (" - static" if static else "") + ".gif")
            edge, fps = PRESETS.get(choice, (640, 0))
            progress({"message": "Encoding GIF…"})
            duration = convert(source, target, edge, fps, engine, progress)
            verify_export(target, fps, duration, engine.check_cancel)
            source = target
        engine.check_cancel()
        if prefix:
            source = source.rename(root / (prefix + source.name))
        return str(publish_file(source, destination, engine.check_cancel))


def archive(paths, folder, check):
    if not paths:
        raise UserError("No saved files to archive.")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".Perch-") as temp:
        path = Path(temp) / "Perch.zip"
        with zipfile.ZipFile(path, "w") as z:
            used = set()
            for filename in dict.fromkeys(map(Path, paths)):
                check()
                name = filename.name
                number = 0
                while name.casefold() in used:
                    number += 1
                    name = f"{filename.stem} ({number}){filename.suffix}"
                used.add(name.casefold())
                size = filename.stat().st_size
                with filename.open("rb") as source, z.open(name, "w") as out:
                    while block := source.read(65536):
                        check()
                        out.write(block)
                    if not size or source.tell() != size:
                        raise UserError("A saved file is empty or incomplete.")
        check()
        return str(publish_file(path, Path(folder), check))
