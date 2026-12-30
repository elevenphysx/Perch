"""Offline, single-process GIF export. Never pass network URLs to the encoder."""
import subprocess
import sys
from pathlib import Path
from engine import UserError
from media import LIMIT_SECONDS, video_duration


def convert(source, target, edge, fps, engine, progress):
    duration = video_duration(source) if fps else 0
    if duration > LIMIT_SECONDS * 1000:
        raise UserError("GIF limit is 30 seconds. Save this clip as MP4.")
    exe = Path(sys.executable).parent / "Tools" / "ffmpeg.exe" if getattr(sys, 'frozen', False) else next(
        (Path(sys.prefix) / "Lib/site-packages/imageio_ffmpeg/binaries").glob("ffmpeg*.exe"))
    scale = f"scale='min(iw,{edge})':'min(ih,{edge})':force_original_aspect_ratio=decrease:flags=lanczos"
    timing = f"fps={fps}," if fps else ""
    if duration:
        timing += f"trim=end_frame={max(2, (duration * fps + 500) // 1000)},"
    filters = timing + scale
    palette = target.with_suffix(".palette.png")
    # Two passes keep full RGB frame buffers out of memory on longer clips.
    common = [str(exe), "-nostdin", "-v", "error", "-xerror", "-filter_threads", "1",
              "-filter_complex_threads", "1", "-threads", "1", "-protocol_whitelist", "file",
              "-t", str(LIMIT_SECONDS + 1), "-i", str(source)]
    for args in (["-an", "-vf", filters + ",palettegen", "-frames:v", "1", str(palette)],
                 ["-i", str(palette), "-an", "-filter_complex",
                  "[0:v]" + filters + "[v];[v][1:v]paletteuse=dither=bayer:bayer_scale=3",
                  "-loop", "0", str(target)]):
        with subprocess.Popen(common + args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW) as process:
            try:
                while process.poll() is None:
                    engine.check_cancel()
                    engine.cancel.wait(.1)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        if process.returncode:
            raise UserError("GIF encoding failed. Try a shorter clip or a smaller size.")
    from media import inspect_gif
    count, delay, _ = inspect_gif(target, bool(fps), duration, engine.check_cancel)
    if delay > LIMIT_SECONDS * 100:
        raise UserError("GIF limit is 30 seconds. Save this clip as MP4.")
    if duration and abs(delay * 10 - duration) > max(10, 1000 // fps):
        raise UserError("GIF timing mismatch. Save the original MP4.")
    if fps:
        from PySide6.QtGui import QImageReader
        reader = QImageReader(str(target))
        try:
            first = None
            motion = False
            for _ in range(count):
                engine.check_cancel()
                frame = reader.read()
                if frame.isNull():
                    raise UserError("Cannot decode the exported GIF.")
                if first is None:
                    first = frame
                elif not motion:
                    motion = frame != first
            if not motion:
                raise UserError("No visible animation. Choose another source or higher frame rate.")
        finally:
            del reader
