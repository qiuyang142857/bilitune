# BiliTune

[![tests](https://github.com/qiuyang142857/bilitune/actions/workflows/tests.yml/badge.svg)](https://github.com/qiuyang142857/bilitune/actions/workflows/tests.yml)

在你自己的电脑上，把 B 站视频里的歌保存成 MP3。输入歌名、粘贴链接、导入 QQ 音乐 / 网易云歌单，或者直接贴一张歌单截图都可以。免费、开源、不需要注册。

![BiliTune](docs/images/web.png)

## 为什么在 B 站找歌

B 站本身就是一个很大的曲库，而且有很多在音乐平台上很难找到的东西：

- **术曲**：洛天依、初音未来等虚拟歌手的原创曲（VOCALOID / 术力口），很多作品首发、甚至只发在 B 站。
- **翻唱和二创**：同一首歌往往有几十个版本：UP 主翻唱、填词、改编、合唱、纯享、混剪……想要哪个版本都能挑。
- **原声和现场**：游戏、动画、影视原声，古风、同人曲，演唱会和 Live 现场。
- **冷门和老歌**：一些在音乐平台搜不到的歌，在 B 站常常能找到有人上传。

> 小提示：BiliTune 默认会优先选原唱，避开翻唱、伴奏、现场、教学等版本。想要翻唱或二创版本时，在歌名后面加上“翻唱”（例如 `起风了 翻唱`），或者选“每首我来挑”自己选。

## 第一次使用：macOS

**① 安装 Python**（只需一次）
打开 <https://www.python.org/downloads/macos/>，点最上面的 “Download Python 3.x.x”，下载后双击安装包，一路点“继续”，最后点“安装”。

**② 安装 FFmpeg**（只需一次，用来转换音频）
1. 按 `⌘ + 空格`，输入“终端”，回车打开。
2. 把下面这一行复制进去，回车，按提示输入开机密码（输入时不显示字符，输完回车即可）。这一步安装 Homebrew，需要几分钟：
   ```
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```
3. 安装完成后，再复制这一行，回车：
   ```
   brew install ffmpeg
   ```
   （如果第 2 步结束时提示你运行 `echo ... >> ~/.zprofile` 之类的命令，照着复制运行，然后关掉终端重新打开再执行这一行。）

**③ 下载 BiliTune**
1. 打开 [下载页面](https://github.com/qiuyang142857/bilitune/releases/latest)。
2. 在页面下方的 **Assets** 里，点 **BiliTune-v….zip** 下载（不要点 “Source code”）。
3. 到“下载”文件夹里双击这个 zip，会出现一个 **BiliTune** 文件夹。建议把它拖到“文稿”里放好。

**④ 打开 BiliTune**
1. 打开 BiliTune 文件夹，**双击 `BiliTune.command`**。
2. 第一次会提示“无法验证开发者”：点“完成”，然后打开 **系统设置 → 隐私与安全性**，往下拉，点 **仍要打开**，输入密码，再双击一次 `BiliTune.command`。
3. 会弹出一个黑色的终端窗口，第一次大约需要 1 分钟准备，然后浏览器会自动打开 BiliTune。**用的时候不要关掉这个窗口**；用完关掉它就退出了。

以后每次使用，只要双击 `BiliTune.command`。

## 第一次使用：Windows

**① 安装 Python**（只需一次）
打开 <https://www.python.org/downloads/windows/>，点 “Download Python 3.x.x”，运行下载的安装程序。
**一定要先勾选最下面的 “Add python.exe to PATH”**，再点 “Install Now”。

**② 下载 BiliTune**
1. 打开 [下载页面](https://github.com/qiuyang142857/bilitune/releases/latest)。
2. 在页面下方的 **Assets** 里，点 **BiliTune-v….zip** 下载（不要点 “Source code”）。
3. 在“下载”文件夹里，**右键这个 zip → 全部解压缩 → 解压缩**。（不要直接在 zip 里面双击运行。）

**③ 打开 BiliTune**
1. 打开解压出来的 BiliTune 文件夹，**双击 `BiliTune.bat`**。
2. 如果出现蓝色的 “Windows 已保护你的电脑”：点 **更多信息 → 仍要运行**。
3. 第一次会提示没有找到 FFmpeg，问你是否自动安装：输入 `Y` 回车，等安装完成后关掉黑色窗口，**再双击一次 `BiliTune.bat`**。
   （如果没有出现这个提示，说明电脑缺少“应用安装程序”：在 Microsoft Store 搜索“应用安装程序”安装或更新后，再双击一次。）
4. 浏览器会自动打开 BiliTune。**用的时候不要关掉黑色窗口**；用完关掉它就退出了。

以后每次使用，只要双击 `BiliTune.bat`。

## 文件夹里这么多文件，要点哪个？

| 文件 | 说明 |
|---|---|
| **BiliTune.command** | macOS：双击这个 |
| **BiliTune.bat** | Windows：双击这个 |
| 其他所有文件和文件夹（`src`、`tests`、`docs`、`pyproject.toml` 等） | BiliTune 程序本身，**不用打开，也不要删除** |

下载的歌默认保存在 **“音乐”文件夹里的 BiliTune** 中（Windows 是 `C:\Users\你的用户名\Music\BiliTune`），可以在网页右上角“设置”里修改。

## 更新到新版本

从 [下载页面](https://github.com/qiuyang142857/bilitune/releases/latest) 下载新的 zip，解压后替换旧的 BiliTune 文件夹即可。已下载的歌、设置和下载记录都不会丢。

## 常见问题

- **浏览器没有自动打开**：手动在浏览器里打开 <http://127.0.0.1:8765>。
- **网页顶部提示“未找到 ffmpeg”**：FFmpeg 还没装好，回到上面“安装 FFmpeg”那一步。
- **提示“B 站暂时拒绝了请求”**：搜索太频繁被 B 站限流了，BiliTune 会自动等待重试；仍然失败的话过几分钟再试。
- **macOS 双击后什么都没发生**：确认已经在“隐私与安全性”里点过“仍要打开”。
- **想用浏览器里的 B 站账号**：网页右上角“设置 → 使用浏览器里的 B 站登录”。不需要输入密码，BiliTune 也不会保存你的登录信息。

## 使用须知

- 只下载你有权下载的内容。BiliTune 不提供、也不会提供绕过付费、会员、登录或平台限制的功能。
- 转成 MP3 不会让音质变好，音质取决于 B 站上的原始音源；Hi-res、杜比音轨需要大会员账号。
- 所有处理都在你自己的电脑上完成，没有服务器，不收集任何数据。

## 更多

- 平台支持、命令行用法、开发说明：[docs/advanced.md](docs/advanced.md)
- 开发进度与测试记录：[docs/progress.md](docs/progress.md)

## 许可证

MIT
