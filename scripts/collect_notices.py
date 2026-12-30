"""Collect dependency notices next to the portable executable."""
from importlib.metadata import distribution
from pathlib import Path
import shutil
import sys
from urllib.request import urlopen

root = Path(__file__).resolve().parent.parent
notices = root / "App" / "Third Party Notices"
notices.mkdir(parents=True, exist_ok=True)
for package, title in (("yt-dlp", "yt-dlp"), ("PySide6-Essentials", "PySide6"), ("shiboken6", "Shiboken6"), ("pyinstaller", "PyInstaller")):
    dist = distribution(package)
    for entry in dist.files or []:
        if "/licenses/" in str(entry).replace("\\", "/") and Path(entry).name.upper().startswith(("LICENSE", "COPYING")):
            name = Path(entry).name
            shutil.copyfile(dist.locate_file(entry), notices / f"{title} {name if name.endswith('.txt') else name + '.txt'}")
python_license = Path(sys.base_prefix) / "LICENSE.txt"
if python_license.exists():
    shutil.copyfile(python_license, notices / "Python License.txt")
for name, url in (
    ("LGPL Version 3.txt", "https://www.gnu.org/licenses/lgpl-3.0.txt"),
    ("GPL Version 3.txt", "https://www.gnu.org/licenses/gpl-3.0.txt"),
):
    target = notices / name
    if not target.exists():
        with urlopen(url, timeout=30) as response:
            target.write_bytes(response.read())
(notices / "Read Me.txt").write_text(
    "Perch uses Qt / PySide6 and Shiboken6 under LGPLv3. The commercial license text\n"
    "included by upstream wheels is retained for completeness, not selected by Perch.\n"
    "The application source and build instructions accompany this distribution.\n"
    "Qt and Python shared libraries are dynamically loaded by the frozen program.\n"
    "You may rebuild Perch with replacement libraries using the supplied source.\n\n"
    "Qt source: https://download.qt.io/official_releases/qt/\n"
    "PySide6 / Shiboken6 source: https://code.qt.io/cgit/pyside/pyside-setup.git/\n"
    "Qt third-party notices: https://doc.qt.io/qt-6/licenses-used-in-qt.html\n"
    "yt-dlp source: https://github.com/yt-dlp/yt-dlp\n"
    "Python source: https://www.python.org/downloads/source/\n"
    "PyInstaller source: https://github.com/pyinstaller/pyinstaller\n",
    encoding="utf-8",
)
print(f"Notices collected in {notices}")

shutil.copyfile(distribution("imageio-ffmpeg").locate_file("imageio_ffmpeg-0.6.0.dist-info/LICENSE"), notices / "ImageIO FFmpeg License.txt")
(notices / "FFmpeg.txt").write_text(
    "FFmpeg 7.1 essentials, Gyan Windows build, GPL version 3. See GPL Version 3.txt. "
    "Distributed as a separate executable for offline GIF export. "
    "Source: https://ffmpeg.org/releases/ffmpeg-7.1.tar.xz "
    "Build details: https://www.gyan.dev/ffmpeg/builds/ and Tools/ffmpeg.exe -buildconf. "
    "Binary provider: https://pypi.org/project/imageio-ffmpeg/0.6.0/", encoding="utf-8")
