"""Twitter extraction and atomic downloads, independent of the desktop UI."""
from __future__ import annotations

import copy
import os
from pathlib import Path
import re
import tempfile
import threading
from urllib.parse import urlsplit

import yt_dlp
from yt_dlp.extractor.twitter import TwitterIE


class Cancelled(Exception):
    pass


class UserError(Exception):
    pass


def normalize_url(value: str) -> str:
    value = value.strip()
    if not re.match(r"^https?://", value, re.I):
        value = "https://" + value
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme in {"http", "https"} and parsed.port in {None, 80, 443}
                 and not parsed.username and not parsed.password)
    except ValueError:
        valid = False
    if not valid or parsed.hostname not in {
        "x.com", "www.x.com", "mobile.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"
    }:
        raise UserError("Paste a post link from x.com or twitter.com.")
    match = re.fullmatch(r"/(?:[A-Za-z0-9_]+/status|i/web/status|i/status)/(\d+)(?:/(?:video|photo)/\d+)?/?", parsed.path)
    if not match:
        raise UserError("This is not a post link. Copy the link from the post's Share menu.")
    return f"https://x.com/i/status/{match.group(1)}"


def validate_proxy(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https", "socks5", "socks5h"} or not parsed.hostname or not parsed.port:
            raise ValueError
        if parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
            raise ValueError
    except ValueError:
        raise UserError("Use a proxy address such as http://127.0.0.1:7890 (without credentials).") from None
    return value


def readable_size(size) -> str:
    if not size:
        return "Size varies"
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
        size /= 1024


def readable_duration(seconds) -> str:
    if seconds is None:
        return "Video"
    seconds = int(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


def available_formats(info: dict) -> list[dict]:
    """Prefer progressive MP4: Twitter supplies these without a separate audio merge."""
    formats = [f for f in info.get("formats", []) if
               f.get("ext") == "mp4" and f.get("vcodec") != "none"
               and f.get("protocol") in {"http", "https"} and f.get("url")
               and not f.get("has_drm")]
    formats.sort(key=lambda f: (f.get("height") or 0, f.get("width") or 0, f.get("tbr") or 0), reverse=True)
    unique = {}
    for fmt in formats:
        key = (fmt.get("width"), fmt.get("height")) if fmt.get("height") else fmt["format_id"]
        unique.setdefault(key, fmt)
    return list(unique.values())


def format_label(fmt: dict) -> str:
    width, height = fmt.get("width"), fmt.get("height")
    resolution = f"{width} × {height}" if width and height else "Original"
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    return f"{resolution}  ·  MP4" + (f"  ·  ~{readable_size(size)}" if size else "")


def friendly_error(exc: Exception) -> str:
    if isinstance(exc, UserError):
        return str(exc)
    raw = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).lower()
    if any(s in raw for s in ("no video", "does not contain", "no formats")):
        return "No downloadable video was found in this post. Try a post with an attached video."
    if any(s in raw for s in ("private", "protected", "login", "log in", "age-restricted", "sensitive", "nsfw", "authentication")):
        return "X requires a signed-in account for this post. Add your own cookies file in Preferences, then try again."
    if any(s in raw for s in ("404", "not found", "unavailable", "deleted")):
        return "This post is unavailable. Check the link and whether the post is still public."
    if any(s in raw for s in ("429", "rate limit")):
        return "X is limiting requests. Wait a few minutes before trying again."
    if any(s in raw for s in ("timed out", "timeout", "connection", "resolve", "proxy", "network", "ssl")):
        return "Could not connect to X. Check your connection or set a proxy in Preferences."
    if any(s in raw for s in ("permission", "access is denied", "disk", "space left")):
        return "Could not save the file. Choose a writable folder and check available disk space."
    if "403" in raw:
        return "X refused the request. Parse the link again; if needed, add your own cookies in Preferences."
    return "X could not return this video. Try again later or use another post. If the problem persists, update Perch."


class QuietLogger:
    def __init__(self, cancel):
        self.cancel = cancel

    def debug(self, message):
        if self.cancel.is_set():
            raise Cancelled()

    info = debug
    warning = debug
    error = debug


class Engine:
    def __init__(self, preferences=None, cancel=None):
        self.preferences = preferences or {}
        self.cancel = cancel or threading.Event()

    def check_cancel(self):
        if self.cancel.is_set():
            raise Cancelled()

    def options(self):
        result = {
            "quiet": True, "no_warnings": True, "logger": QuietLogger(self.cancel),
            "socket_timeout": 15, "retries": 1, "extractor_retries": 1,
            "noplaylist": False, "skip_download": False,
            "windowsfilenames": True, "noprogress": True,
        }
        if self.preferences.get("proxy"):
            result["proxy"] = validate_proxy(self.preferences["proxy"])
        return result

    def downloader(self, extra=None):
        opts = self.options()
        opts.update(extra or {})
        ydl = yt_dlp.YoutubeDL(opts)
        cookie_path = self.preferences.get("cookies", "")
        if cookie_path:
            if not Path(cookie_path).is_file():
                raise UserError("The cookies file is missing. Select it again in Preferences.")
            # Load cookies into memory, without giving yt-dlp a path it can overwrite.
            try:
                ydl.cookiejar.load(cookie_path, ignore_discard=True, ignore_expires=True)
            except Exception:
                raise UserError("The cookies file must use Netscape cookies.txt format.") from None
            ydl.cookiejar.filename = None
        return ydl

    def parse(self, url: str) -> list[dict]:
        url = normalize_url(url)
        self.check_cancel()
        # The public syndication endpoint is a fallback when GraphQL fails.
        error = None
        for api in ("graphql", "syndication"):
            self.check_cancel()
            try:
                with self.downloader({"extractor_args": {"twitter": {"api": [api]}}}) as ydl:
                    from media import attachments
                    extractor = TwitterIE(ydl)
                    extractor.initialize()
                    status = extractor._extract_status(url.rsplit("/", 1)[1])
                    if (status.get("user") or {}).get("protected"):
                        error = UserError("This post is private.")
                        break
                    items = attachments(status, url)
                    if items:
                        return items
                    # Preserve card-only posts supported by the upstream extractor.
                    if not status.get("card"):
                        raise UserError("No public MP4, GIF or image found.")
                    info = ydl.extract_info(url, download=False)
                self.check_cancel()
                entries = list(info.get("entries") or []) if info and info.get("_type") in {"playlist", "multi_video"} else [info]
                videos = []
                for entry in entries:
                    if not entry or entry.get("has_drm"):
                        continue
                    from media import trusted
                    formats = [fmt for fmt in available_formats(entry) if trusted(fmt["url"])]
                    if formats:
                        videos.append({"info": entry, "formats": formats, "source": url})
                if not videos:
                    raise UserError("No downloadable MP4 video was found. The post may contain only images, a live stream, or unavailable media.")
                return videos
            except Cancelled:
                raise
            except Exception as exc:
                self.check_cancel()
                error = exc
        raise error

    def thumbnail(self, info: dict) -> bytes:
        from media import trusted
        url = info.get("thumbnail")
        if not trusted(url):
            return b""
        try:
            with self.downloader({"socket_timeout": 5}) as ydl:
                with ydl.urlopen(url) as response:
                    limit = 1024 * 1024
                    data = response.read(limit + 1)
                    return data if len(data) <= limit else b""
        except Cancelled:
            raise
        except Exception:
            return b""

    def download(self, video: dict, format_id: str, folder: str, progress=lambda data: None) -> str:
        self.check_cancel()
        destination = Path(folder).expanduser().resolve()
        destination.mkdir(parents=True, exist_ok=True)
        selected = [f for f in video["formats"] if f["format_id"] == format_id]
        if len(selected) != 1 or selected[0].get("has_drm") or video["info"].get("has_drm"):
            raise UserError("Select an available quality before downloading.")
        with tempfile.TemporaryDirectory(prefix=".Perch-", dir=destination) as staging:
            def hook(data):
                self.check_cancel()
                progress(data)

            info = copy.deepcopy(video["info"])
            info["formats"] = copy.deepcopy(selected)
            # Remove the format previously selected during metadata extraction.
            for key in ("requested_downloads", "requested_formats", "url", "format_id", "format", "ext", "filepath"):
                info.pop(key, None)
            with self.downloader({
                "format": format_id, "paths": {"home": staging},
                "outtmpl": {"default": "%(uploader_id,uploader|Twitter).50s - %(id)s - %(height)sp.%(ext)s"},
                "progress_hooks": [hook], "overwrites": False,
            }) as ydl:
                ydl.process_ie_result(info, download=True)
            self.check_cancel()
            files = [p for p in Path(staging).iterdir() if p.is_file() and not p.name.endswith(".part")]
            if len(files) != 1 or files[0].stat().st_size == 0:
                raise UserError("The download did not produce a complete video. Please try again.")
            from media_probe import detect
            mime = detect(files[0], self.check_cancel)
            if mime != "video/mp4" and not (video.get("gif_input") and mime == "image/gif"):
                raise UserError("The server did not return a valid MP4 file.")
            source = files[0].with_suffix(".gif" if mime == "image/gif" else ".mp4")
            if source != files[0]:
                files[0].rename(source)
            return str(publish_file(source, destination, self.check_cancel))


def publish_file(source: Path, destination: Path, check=lambda: None) -> Path:
    """Use atomic hard links on this volume; never replace an existing user file."""
    for index in range(10000):
        check()
        suffix = f" ({index})" if index else ""
        target = destination / f"{source.stem}{suffix}{source.suffix}"
        try:
            os.link(source, target)
            return target
        except FileExistsError:
            continue
        except OSError:
            # FAT / network volumes may not support hard links. Exclusive creation
            # retains the same no-overwrite guarantee.
            try:
                handle = target.open("xb")
            except FileExistsError:
                continue
            try:
                with handle, source.open("rb") as incoming:
                    while chunk := incoming.read(65536):
                        check()
                        handle.write(chunk)
                    check()
                return target
            except BaseException:
                target.unlink(missing_ok=True)
                raise
    raise UserError("Too many files with this name. Choose another download folder.")
