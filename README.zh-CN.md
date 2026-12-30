<img src="Code/Assets/Perch%20App%20Icon.png" alt="Perch" width="76">

# Perch

[English](README.md) · 简体中文

**把推特上的 GIF 下载成真正的动图。**

你的表情包库存要变大了。

**[下载安卓版APK](https://github.com/elevenphysx/Perch/releases/latest/download/Perch-Android.apk)** · **[下载Windows便携版ZIP](https://github.com/elevenphysx/Perch/releases/latest/download/Perch-Windows.zip)** · [版本说明](https://github.com/elevenphysx/Perch/releases/latest)

<p align="center">
  <img src="docs/screenshots/android-download.png" width="25%" alt="安卓版从两条示例推文中选中了五个文件">
  <img src="docs/screenshots/windows-download.png" width="73.24%" alt="Windows版选中了同样的五个文件">
</p>

推特上的 GIF 经常以 MP4 视频的形式播放。Perch 会把它们转回能循环播放的 `.gif` 文件。下次群里有人抛梗，你就能掏出那张恰到好处的表情包。

Android 10及以上（arm64或x86-64）打开APK安装。Windows x64请先完整解压ZIP，再运行`App/Perch.exe`。

## 一次存好几张

刷到一堆喜欢的表情包？一次粘贴多条公开推文链接，用空格或换行隔开，点 **Find media**。在 Android 上也可以直接把推文链接分享给 Perch。

同一条推文里的多个附件、不同推文里的图片和视频都能一起选。Android 上勾选后，点底部的下载图标。Windows 上直接勾选列表中的文件，逐个选择格式，再点 **Download**。每个文件都会单独保存。

在 Android 上，打开 **Saved**，点 **Select** 或长按文件，选中一张或多张动图，再点底部的分享图标，就能从系统分享菜单里选择微信、QQ 等兼容的应用。如果对方应用一次只接收一张，就逐张分享。能不能收藏为自己的表情包，取决于接收应用的版本和规则。

Windows 版的 **Saved** 可以打开文件所在文件夹。勾选一项或多项并确认删除后，文件会移到回收站，成功移除的记录会从列表消失。

[已保存](docs/screenshots/windows-saved.png) · [偏好设置](docs/screenshots/windows-preferences.png)

## 除了表情包

Perch 也能下载视频和图片，支持选择视频清晰度。在 **Saved** 里可以找到最近下载的文件。

下载随时可以取消。链接解析失败就点 **Retry links**，文件下载中断后可继续下载剩余项。需要打包时还可以另存为 ZIP。

## 手机上也能转格式

手机里有段视频特别适合做表情包？打开 Android 版的 **Convert**，一次选一个或多个文件。你也可以把动图转成视频，给图片换个格式，或者压缩那些大到发不出去的视频。

断网也能转换。原件会保留，新文件存到 `Download/Perch`。

<details>
<summary>支持的格式</summary>

最长 30 秒的 MP4 可以转成无声 GIF，尺寸可选 320、480 或 640 像素。动图可以转成播放一遍的 H.264 MP4，透明区域会变成白色。压缩 MP4 时可选长边 480 或 720 像素。两种 MP4 输出都支持最长两分钟，具体取决于设备的编解码能力。

JPG、PNG 和 WebP 静图可以互转，可保留原尺寸或把长边限制在 1600 像素。JPEG 是有损格式，透明区域会变成白色。

</details>

## 隐私

无需注册 Perch 账号。下载时会连接 X 和它的媒体服务器，本地转换不上传文件。默认会尝试免登录解析公开推文，部分内容可能受 X 的访问限制。请只保存你有权使用的内容。

代理和 Cookies 都是选填项，默认留空。Cookie 文件可能授予他人账号访问权限。Windows 版会记住文件路径，Android 版会保留一份私有副本，直到你在设置中清除。请勿在公开反馈里附上 Cookies、私人链接或下载记录。详见[安全反馈说明](SECURITY.md)。

## 从源码运行

[Windows 构建](docs/build.md#windows) · [Android 构建](docs/build.md#android) · [离线测试](docs/build.md#tests) · [项目结构与贡献指南](CONTRIBUTING.md)

## 许可

Perch 公开源码，免费供非商业用途使用。你可以自行修改，也可以免费分享修改版。再发布时请说明改动，保留署名和相同的许可条款。商业使用需要另行获得授权。

详见[许可协议](LICENSE)和[第三方声明](THIRD_PARTY.md)。分享安装包时请一并附上这两份文件。
