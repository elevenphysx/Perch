# Contributing to Perch

Report reproducible bugs with the platform, app version, steps, expected result and actual result. For media bugs, give the format, dimensions and duration. Use a small synthetic sample when possible. Keep personal links, credentials and unredacted logs private.

## Project layout

| Path | Purpose |
| --- | --- |
| `Android/app/src/main/java/app/perch/video` | Android interface, codecs, queue, storage and sharing |
| `Android/app/src/main/python` | Android bridge and local conversion rules |
| `Code` | Windows interface and the shared extraction, validation and GIF modules |
| `Code/tests` | Offline tests, host checks and synthetic media |
| `Android/app/src/androidTest` | Android instrumentation and the isolated share receiver |
| `scripts` | Packaging, launcher, artwork and notice generation |

Gradle copies the shared modules from `Code` at build time. Edit the originals there. Avoid copying generated modules back into source.

## Checking changes

Start with the [offline suite](README.md#tests). For changes to files, GIFs or the queue, run the relevant host checks from the root after setting up the Windows environment.

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
$python = '.\.venv\Scripts\python.exe'
& $python Code/tests/verify_desktop.py
& $python Code/tests/verify_encoder.py --replay
& $python Code/tests/verify_local.py
& $python Code/tests/verify_queue.py
& $python Code/tests/verify_sharing.py
```

The Java adapters require JDK 17. The encoder and conversion checks require FFmpeg and FFprobe on PATH. Local conversion checks need Android SDK Platform 35 in the default Windows location or under `ANDROID_HOME`. The queue adapter reads `org.json:json:20160810` from the Gradle cache or the JAR path specified by `PERCH_JSON_JAR`.

Host checks do not exercise physical Android codecs or actual system grants. Use an isolated test environment for Android instrumentation. Tests that access public posts are opt-in. Supply a permitted public test URL with `--url` for `verify_live.py` or the `videoUrl` instrumentation argument for the live video test.

## Pull requests

Keep changes focused. Include a regression test for a bug fix and describe which checks ran. Do not commit personal media, downloads, generated packages or signing material. Only submit work you may share under the [project license](LICENSE). Third-party material must retain its own notices.
