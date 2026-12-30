# Third-party software

The [Perch license](LICENSE) covers original Perch material. Each third-party component retains its own terms.

## In this repository

- The Gradle wrapper scripts and JAR are distributed under Apache License 2.0. The license text is in `META-INF/LICENSE` inside `Android/gradle/wrapper/gradle-wrapper.jar`.
- Android packages notices for Chaquopy, Python and yt-dlp from `Android/app/src/main/assets`.

## Installed or downloaded during builds

The files `Code/requirements.txt` and `Android/app/build.gradle` specify dependencies. Builds use Python, yt-dlp, PySide6 and Shiboken6, PyInstaller, imageio-ffmpeg, FFmpeg, Chaquopy, Gradle and Android build tools.

The Windows packaging script runs `scripts/collect_notices.py` to collect license texts and component information under `App/Third Party Notices`. FFmpeg runs as a separate executable. The Windows packaging configuration identifies the bundled build as GPLv3. The GUI uses Qt for Python through PySide6.

Before redistributing a build, check the actual components and versions, retain their notices and meet their corresponding source and redistribution requirements. See [FFmpeg licensing](https://ffmpeg.org/legal.html), [Qt licensing](https://www.qt.io/development/open-source-lgpl-obligations), [PyInstaller licensing](https://pyinstaller.org/en/stable/license.html) and [Gradle licensing](https://github.com/gradle/gradle/blob/master/LICENSE).
