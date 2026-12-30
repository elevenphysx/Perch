<img src="Code/Assets/Perch%20App%20Icon.png" alt="Perch bird" width="76">

# Perch

Save videos, animated GIFs and images from public X (Twitter) posts on **Android** and **Windows**. Android also converts files locally, without an account or a conversion server.

[Build from source](#build-from-source) · [Tests](#tests) · [Privacy](#privacy) · [License](#license)

## Using Perch

1. Paste one or more post links and choose **Find media**. On Android you can also share a post link to Perch.
2. Pick a quality or output format for each item. Use **Select** to queue several items.
3. Choose **Download**. Each result is saved separately. ZIP export is optional. Retry skips completed files.
4. Open **Saved** to find the results. On Android, share individual files or a selection through the system chooser.

Public links are tried without signing in. X can restrict access or change how posts are served. Perch excludes private posts and protected streams. Only save media you have permission to use.

### Android conversions

Open **Convert**, choose local files and select an output for each. Perch keeps the originals and writes results to `Download/Perch`.

| Input | Output | Details |
| --- | --- | --- |
| MP4 | Animated GIF | Up to 30 seconds, silent, 320 to 640 px |
| Animated GIF | H.264 MP4 | One play, up to two minutes, white background for transparency |
| Compatible MP4 | Compressed MP4 | Up to two minutes, 480 or 720 px long edge |
| Still JPEG, PNG or WebP | Either of the other two formats | Original size or 1600 px long edge. JPEG is lossy and replaces transparency with white. |

MP4 output depends on the device's available codecs. Windows supports GIF export from downloads. The local file picker and conversion tab are Android features.

## Build from source

The following commands use PowerShell on Windows x64. Start in the repository root with Python 3.12.

```powershell
py -3.12 -m venv .venv
```

### Windows

```powershell
.\.venv\Scripts\python.exe -m pip install -r Code\requirements.txt
.\.venv\Scripts\python.exe Code\app.py
```

For a portable build, close the app and run `& .\scripts\build-windows.ps1`. The script runs the tests and produces `Release/Perch Windows.zip`. Extract the entire ZIP and run `App/Perch.exe`. Keep the `Tools` folder next to the executable.

### Android

Install JDK 17, Android SDK Platform 35 and Build Tools 35.0.0. Make sure `java` and `keytool` are on your PATH. The build uses the Python environment created above.

```powershell
& .\scripts\build-android.ps1
```

Pass `-Sdk` to specify a different SDK location. The build supports Android 10 and newer on arm64-v8a and x86_64. It produces `Release/Perch Android.apk` and a SHA-256 checksum.

The first build generates a **new local signing key** in `Android/Signing`. Keep that folder private and backed up. A different signing key cannot update another installation in place.

## Tests

Install the Windows dependencies above. The default suite uses temporary folders, synthetic media and a local HTTP server.

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -B -m unittest discover -s Code\tests -t Code -v
```

[Contributing](CONTRIBUTING.md) covers the Android host checks, optional integration tests and code layout.

## Privacy

Downloads contact X and its media hosts. Local conversion does not upload files. The optional proxy and Cookies settings start empty. A cookie file can grant access to an account. Windows remembers its path. Android stores a private copy until you clear it in Preferences.

Keep real post links, cookies, signing keys, screenshots of personal data and download history out of issues and pull requests. See [security reporting](SECURITY.md).

## License

Perch is **source-available for noncommercial use**. You may modify it privately and share original or modified versions free of charge with attribution and the same license. Commercial use requires separate permission.

Read the [Perch Noncommercial Share-Alike License](LICENSE) and [third-party notices](THIRD_PARTY.md). If you share an Android build, include the accompanying license and notices from `Release`.
