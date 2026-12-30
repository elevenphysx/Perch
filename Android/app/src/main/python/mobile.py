"""Small Android bridge around Perch's shared, tested extraction engine."""
import base64
import media
import json
from pathlib import Path

from engine import Engine, Cancelled, UserError, friendly_error, normalize_url

_videos = []


class Cancellation:
    def __init__(self, callback):
        self.callback = callback

    def is_set(self):
        return self.callback.isCancelled()


def error_text(exc):
    text = friendly_error(exc)
    return text.replace("Preferences", "Connection settings").replace("update Perch.", "try again later.")


def parse(url, proxy, cookies, callback, retry=False):
    global _videos
    if not retry:
        _videos = []
    try:
        engine = Engine({"proxy": proxy, "cookies": cookies}, Cancellation(callback))
        urls = media.links(url)
        videos, errors = media.parse_posts(engine, urls, lambda data: callback.onStage(data["message"]), _videos)
        result = []
        for video in videos:
            info = video["info"]
            thumbnail = video.pop("thumbnail", b"")
            engine.check_cancel()
            result.append({
                "id": str(info.get("id", "video")), "kind": video.get("kind", "video"),
                "key": json.dumps(media.media_key(video)),
                "title": info.get("title") or "Video",
                "author": str(info.get("uploader_id") or info.get("uploader") or ""),
                "duration": info.get("duration") or 0,
                "thumbnail": base64.b64encode(thumbnail).decode("ascii"),
                "formats": [{"id": code, "label": name} for code, name in media.outputs(video)],
            })
        response = {"videos": result, "retry": " ".join(u for u, _ in errors if u)}
        if errors:
            response["error"] = f"{len(errors)} failed · {errors[0][1]}"
        payload = json.dumps(response)
        engine.check_cancel()
        _videos.extend(videos)
        return payload
    except Cancelled:
        return json.dumps({"cancelled": True})
    except Exception as exc:
        return json.dumps({"error": error_text(exc)})


def prepare_video(source):
    """Normalize reserved CTTS flags only in the private GIF staging file."""
    import struct
    with source.open('r+b') as stream:
        def visit(start, end, path):
            while start + 8 <= end:
                stream.seek(start)
                size, kind = struct.unpack('>I4s', stream.read(8))
                if size == 1:
                    if start + 16 > end:
                        return
                    size = int.from_bytes(stream.read(8), 'big')
                body = stream.tell()
                stop = start + size if size else end
                if stop < body or stop > end:
                    return
                if kind == path[0]:
                    if len(path) > 1:
                        visit(body, stop, path[1:])
                    elif body + 8 <= stop:
                        flags, entries = struct.unpack('>II', stream.read(8))
                        # v0 and v1 use different offset signedness. Keep the version and every offset.
                        if flags >> 24 in (0, 1) and flags & 0xffffff and body + 8 + entries * 8 == stop:
                            stream.seek(body + 1)
                            stream.write(bytes(3))
                start = stop
        visit(0, source.stat().st_size, (b'moov', b'trak', b'mdia', b'minf', b'stbl', b'ctts'))
    return media.video_duration(source)


def download(index, format_id, folder, proxy, cookies, callback, expected_key):
    try:
        if (index < 0 or index >= len(_videos)
                or json.dumps(media.media_key(_videos[index])) != expected_key):
            raise UserError("Find the video again before downloading.")
        engine = Engine({"proxy": proxy, "cookies": cookies}, Cancellation(callback))

        def progress(data):
            engine.check_cancel()
            callback.onProgress(int(data.get("downloaded_bytes") or 0),
                                int(data.get("total_bytes") or data.get("total_bytes_estimate") or 0))

        def convert(source, target, edge, fps, engine, progress):
            duration = prepare_video(source) if fps else 0
            error = callback.encode(str(source), str(target), edge, fps, media.LIMIT_SECONDS, duration)
            engine.check_cancel()
            if error:
                raise UserError(str(error))
            return duration

        file = media.save(engine, _videos[index], format_id, folder, progress, convert,
                          index + 1 if len(_videos) > 1 else 0)
        return json.dumps({"path": file})
    except Cancelled:
        return json.dumps({"cancelled": True})
    except Exception as exc:
        return json.dumps({"error": error_text(exc)})


def validate_link(value):
    try:
        return normalize_url(value)
    except UserError:
        return ""


def validate_connection(proxy, cookies):
    from engine import validate_proxy
    validate_proxy(proxy)
    if cookies:
        with Engine({"cookies": cookies}).downloader():
            pass
    return True
