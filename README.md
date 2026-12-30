<img src="Code/Assets/Perch%20App%20Icon.png" alt="Perch" width="76">

# Perch

English · [简体中文](README.zh-CN.md)

**Download Twitter GIFs as actual GIFs.**

Your meme folder is about to get a lot bigger.

**[Download Android APK](https://github.com/elevenphysx/Perch/releases/latest/download/Perch-Android.apk)** · **[Download Windows ZIP](https://github.com/elevenphysx/Perch/releases/latest/download/Perch-Windows.zip)** · [Release notes](https://github.com/elevenphysx/Perch/releases/latest)

<p align="center">
  <img src="docs/screenshots/android-download.png" width="25%" alt="Perch on Android with five files selected from two sample posts">
  <img src="docs/screenshots/windows-download.png" width="73.24%" alt="The same five files selected in Perch on Windows">
</p>

Twitter often serves GIFs as MP4s. Perch turns them back into looping `.gif` files so you'll have the perfect reaction ready when you need it.

On Android 10+ (arm64 or x86-64), open the APK to install. On Windows x64, extract the entire ZIP and open `App/Perch.exe`.

## Save a few at once

Paste one or more public X (Twitter) post links, separated by spaces or newlines, and choose **Find media**. You can also share a link to Perch from Android.

Pick several attachments from one post or across multiple posts. On Android, check the ones you want and tap the download icon at the bottom. On Windows, check the rows you want, choose a format for each, and click **Download**. Each file is saved separately.

On Android, open **Saved** and tap **Select** or long-press a file. Pick one or more GIFs and tap the share icon at the bottom. Choose WeChat, QQ or another compatible app from the Android share menu. If the app accepts only one GIF at a time, share them individually. You can add a GIF to your stickers if the receiving app supports it.

On Windows, **Saved** lets you open the containing folder or select files to delete. After confirmation, Perch moves the files to the Recycle Bin and removes their entries.

[Saved](docs/screenshots/windows-saved.png) · [Preferences](docs/screenshots/windows-preferences.png)

## More than GIFs

You can also download images and videos, choose the video quality and find recent downloads in **Saved**. Cancel a batch at any time. Retry failed links with **Retry links**, or resume the remaining downloads. ZIP export is optional.

## Convert on your phone

Got a video that would make a great reaction GIF? Open **Convert** on Android and choose one or more files. You can also turn a GIF into an MP4, convert still images or compress a video that's too big to send.

Conversion works offline. Your originals stay untouched and the new files go to `Download/Perch`.

<details>
<summary>Supported formats</summary>

MP4 clips up to 30 seconds can become silent GIFs at 320, 480 or 640 px. Animated GIFs can become H.264 MP4s with one play and a white background for transparency. MP4 compression offers a 480 or 720 px long edge. Both MP4 output modes support up to two minutes and depend on device codecs.

Convert still JPG, PNG and WebP images at their original size or with a 1600 px long edge. JPEG is lossy and replaces transparency with white.

</details>

## Privacy

You don't need a Perch account. Downloads contact X and its media hosts. Local conversion keeps your files on your device. Public links are tried without signing in, though X can limit access. Only save media you have permission to use.

Proxy and cookie settings are optional and empty by default. A cookie file can grant access to your account. Windows remembers its path. Android keeps a private copy until you clear it in **Connection**. Keep cookies, personal links and download history out of public issues. See [security reporting](SECURITY.md).

## Build from source

[Windows](docs/build.md#windows) · [Android](docs/build.md#android) · [Offline tests](docs/build.md#tests) · [Contributing](CONTRIBUTING.md)

## License

Perch is **source-available for noncommercial use**. You can modify it privately and share your version for free with attribution and the same license terms. Identify your changes when redistributing. Commercial use requires separate permission.

See the [license](LICENSE) and [third-party notices](THIRD_PARTY.md). Include both when sharing a build.
