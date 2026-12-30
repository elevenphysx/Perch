# Building and testing Perch

Run the commands from the repository root in PowerShell on Windows x64. Both builds use Python 3.12. Create the virtual environment once before following either platform guide.

```powershell
py -3.12 -m venv .venv
```

## Windows

```powershell
.\.venv\Scripts\python.exe -m pip install -r Code\requirements.txt
.\.venv\Scripts\python.exe Code\app.py
```

Close Perch before building the portable version.

```powershell
& .\scripts\build-windows.ps1
```

The script runs the offline tests, builds `App/Perch.exe` and packages the entire `App` folder in `Release/Perch Windows.zip`. Keep personal files out of `App`. After extracting the ZIP, leave the `Tools` folder next to the executable.

Use `scripts/start-windows.vbs` to launch a local build. The packaged `App/Create Desktop Shortcut.vbs` creates a shortcut to the extracted executable. PyInstaller writes its temporary files to `Build/`. The optional icon script writes its preview to `Build/Preview/`.

## Android

Install JDK 17, Android SDK Platform 35 and Build Tools 35.0.0. Make sure `java` and `keytool` are on your PATH. The build uses the Python environment created above.

```powershell
& .\scripts\build-android.ps1
```

Pass `-Sdk` to specify a different SDK location. The build supports Android 10 and newer on arm64-v8a and x86_64. It produces `Release/Perch Android.apk` and a SHA-256 checksum.

The first build generates a **new local signing key** in `Android/Signing`. Keep that folder private and backed up. A different signing key cannot update another installation in place.

## Tests

Install the [Windows dependencies](#windows) first. The default suite uses temporary folders, synthetic media and a local HTTP server.

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -B -m unittest discover -s Code\tests -t Code -v
```

## Additional checks

Run the checks relevant to your change from the repository root. These commands use synthetic media and temporary files.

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

Host checks do not exercise physical Android codecs or actual system grants. Use `Code/tests/verify_saved.py` with an exported instrumentation test folder to check the saved media and ZIP.

Use an isolated test environment for Android instrumentation. Tests that access public posts are opt-in. Supply a permitted public test URL with `--url` for `Code/tests/verify_live.py` or the `videoUrl` instrumentation argument for the live video test. Never commit the URL, response or downloaded files.
