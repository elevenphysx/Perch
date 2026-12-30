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
| `docs` | Build instructions and screenshots made with sample data |
| `scripts` | Packaging, launcher, artwork and notice generation |

Gradle copies the shared modules from `Code` at build time. Edit the originals there. Avoid copying generated modules back into source.

## Checking changes

Follow the [build guide](docs/build.md) to set up the project. Run the [offline tests](docs/build.md#tests) before submitting changes. The [additional checks](docs/build.md#additional-checks) cover desktop downloads, codecs, queue behavior and sharing.

## Pull requests

Keep changes focused. Include a regression test for a bug fix and describe which checks ran. Do not commit personal media, downloads, generated packages or signing material. Only submit work you may share under the [project license](LICENSE). Third-party material must retain its own notices.
