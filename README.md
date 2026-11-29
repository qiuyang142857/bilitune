# BiliTune

[![tests](https://github.com/qiuyang142857/bilitune/actions/workflows/tests.yml/badge.svg)](https://github.com/qiuyang142857/bilitune/actions/workflows/tests.yml)

> 免费开源、在你自己电脑上运行的小工具：把你**有权下载**的 B 站视频里的音频保存成 MP3。

![BiliTune 网页界面](docs/images/web.png)

在网页里粘贴 B 站链接、QQ 音乐歌单链接，或者直接输入歌名，BiliTune 会在 B 站找到对应的音源并保存成 MP3。
歌单里的每首歌你只需要点一下选版本（或者按回车选推荐的），搜索和下载都在后台进行。

## 不会用终端也能用：3 步开始（macOS）

1. **安装两个免费组件**（只需一次）
   - [Python 3](https://www.python.org/downloads/macos/)：下载后双击安装包，一路“继续”。
   - FFmpeg：见下方[安装 FFmpeg](#安装-ffmpeg)。
2. **下载 BiliTune**：打开 [最新版本页面](https://github.com/qiuyang142857/bilitune/releases/latest)，下载 **BiliTune-v….zip**，解压到任意位置（例如“文稿”）。
   （想用最新开发版，也可以在本页面点绿色的 **Code → Download ZIP**。）
3. **双击 `BiliTune.command`**。第一次会自动准备环境（约 1 分钟），然后浏览器会打开 BiliTune。
   - 如果提示“无法验证开发者”：打开 **系统设置 → 隐私与安全性**，在页面下方点 **仍要打开**，再双击一次。
     （较早的 macOS 也可以按住 Control 键点击文件，选“打开”。）
   - 用完直接关掉弹出的终端窗口，或在网页“设置”里点“退出 BiliTune”。

**Windows**：双击 `BiliTune.bat`，步骤相同（安装 Python 时请勾选 “Add python.exe to PATH”）。
如果出现蓝色的“Windows 已保护你的电脑”，点“更多信息 → 仍要运行”。

### 安装 FFmpeg
- **macOS**：如果已经装了 [Homebrew](https://brew.sh/zh-cn/)，双击 `BiliTune.command` 时会询问是否自动安装 FFmpeg，回答 `Y` 即可；
  也可以在“终端”里运行 `brew install ffmpeg`。
- **Windows**：双击 `BiliTune.bat` 时会询问是否用 winget 自动安装。
- 网页顶部如果出现红色提示“未找到 ffmpeg”，说明还没装好。

### 网页里怎么用
| 你想做的 | 怎么做 |
|---|---|
| 下载一个视频的音频 | 粘贴 B 站链接（App 里“分享 → 复制链接”也可以），点“开始” |
| 按歌名下载 | 输入“歌名 歌手”，例如 `天若有情 A-Lin`，自动选最合适的版本 |
| 自己挑版本 | 点输入框下方的 **每首我来挑**（也可以在歌名后面加 `?`） |
| 下载 QQ 音乐 / 网易云音乐歌单 | 在 App 里“分享 → 复制链接”，把复制到的内容（链接或整段分享文字）粘贴进来（歌单需公开） |
| 用截图导入歌单（任何 App） | 点 **从截图识别**，或者直接在页面里 ⌘V / Ctrl+V 粘贴截图；识别出的歌名会填进输入框，检查无误后点“开始” |
| 其他平台（酷狗、酷我、Apple Music…） | 在 App 或网页里打开歌单，复制歌曲列表，**一次粘贴多行**，会当作歌单处理；序号、时长、“播放全部”“VIP”等会自动去掉 |
| 下载自己整理的歌单 | 点“导入歌单文件”，选 .txt 或 .csv（格式见下文） |
| 改保存位置 / 改成 M4A / 登录 | 右上角“设置” |

### 自动选，还是自己挑？
输入框下方有两个按钮，选一次会一直记住：
- **自动选最合适**：BiliTune 按歌名、歌手、时长、播放量打分，有把握的直接下载；只有拿不准的歌（比如候选都是现场版或翻唱）才停下来问你。
- **每首我来挑**：每首歌都列出最多 5 个候选，标出推荐的那个、和原曲时长差多少秒、为什么扣分（“含‘伴奏’”“含‘现场’”）。

选版本时：**回车** = 推荐的，**数字键** = 换一个，**S** = 跳过，**A** = 剩下有把握的自动选。
中途关掉也没关系，再次导入同一个歌单会从上次的位置继续，已经下好的不会重复下载。

## 用途限制
- 只用于你有权下载的内容（例如自己上传的、作者允许下载的）。
- 不提供、也不会提供绕过付费、会员、登录或平台限制的功能。
- 转成 MP3 不会让音质变好，音质取决于 B 站原始音源。

## 支持的平台
| 平台 | 状态 |
|---|---|
| macOS（Apple Silicon） | 作者实机使用：命令行、网页、双击启动、真实 B 站下载 |
| Windows 10/11 | 用户实机确认可以下载和使用；每次提交还会在 GitHub 的 Windows 测试机上自动运行全部测试和 `BiliTune.bat` 启动测试 |
| Linux、macOS（Intel） | 自动测试通过；请用命令行或 `bilitune web` |

自动测试覆盖 Python 3.11 与 3.13，不访问 B 站（避免给 B 站增加负担），下载链路用本地文件验证。

### 能直接读取哪些音乐平台的歌单
| 平台 | 状态 |
|---|---|
| QQ 音乐、网易云音乐 | 粘贴分享链接即可（公开歌单） |
| 酷狗音乐 | **不支持直接读取**：它的歌单接口要求客户端签名，破解签名属于绕过平台限制，本项目不做。请复制歌曲列表后多行粘贴 |
| Spotify | 不支持：需要开发者密钥或绕过访问限制 |
| 任何平台 | 歌单截图、多行粘贴歌名，或导入 TXT / CSV |

### 截图识别
使用系统自带的文字识别：**不联网、不上传、不需要任何 AI 服务**，截图只在你自己的电脑上处理，识别完立即删除。
| 系统 | 识别引擎 | 说明 |
|---|---|---|
| macOS | Apple Vision | 无需安装，支持中英文 |
| Windows 10/11 | Windows 自带 OCR | 中文版 Windows 默认支持中文；英文版需在“设置 → 时间和语言 → 语言”添加中文 |
| Linux | Tesseract | 需安装 `tesseract-ocr` 和 `tesseract-ocr-chi-sim` |

识别会自动去掉序号、时长、VIP/SQ 标记和“播放全部”等界面文字，并把“歌名 + 下面一行小字的歌手”配成一行。
识别难免有错字，所以结果会先放进输入框让你检查。命令行：`bilitune ocr 截图.png`（加 `-d` 直接下载）。

## 用终端安装（开发者 / 喜欢命令行的用户）
1. 安装 [Python 3.11+](https://www.python.org/downloads/) 和 FFmpeg（macOS：`brew install ffmpeg`）。
2. 下载本项目（GitHub 页面右上角绿色 **Code → Download ZIP**，解压），在该文件夹里打开终端执行：
```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/bilitune doctor      # 检查环境，全部显示“正常”即可
.venv/bin/bilitune web         # 打开网页界面
```

## 命令行使用

### 交互界面
```bash
.venv/bin/bilitune
```
然后直接粘贴 B 站链接、QQ 音乐歌单链接、收藏夹链接，或者把歌单文件拖进窗口，或者输入歌名，回车即可。
歌名后面加 `?` 可以自己选版本；输入 `?` 打开菜单（下载位置、MP3/M4A、登录、历史）；`q` 退出。

### 命令行
```bash
# 粘贴 B 站链接或 BV 号，可一次写多个
.venv/bin/bilitune get "https://www.bilibili.com/video/BV1X24y1A7MU"

# 保存到指定文件夹
.venv/bin/bilitune get BV1X24y1A7MU -o ~/Desktop/歌

# 保留 B 站原始音频（m4a，不重新编码，无二次损失）
.venv/bin/bilitune get BV1X24y1A7MU -f m4a
```
### 按歌名搜索（自动下载最匹配的）
```bash
.venv/bin/bilitune search 天若有情 A-Lin     # 建议“歌名 + 歌手”，直接下载最匹配的版本
.venv/bin/bilitune search 孤勇者 陈奕迅 --pick  # 列出候选，自己选
.venv/bin/bilitune search 稻香 --list         # 只看候选，不下载
```
会自动避开伴奏、翻唱、教学、DJ 版、一小时循环等版本，并告诉你选了哪一个。

### 歌单批量下载（选完自动切下一首）
```bash
.venv/bin/bilitune playlist ~/Desktop/我的歌单.txt          # 每首给 3 个候选，回车选最佳
.venv/bin/bilitune playlist ~/Desktop/我的歌单.txt --auto   # 有把握的自动选，只问不确定的
.venv/bin/bilitune playlist "https://space.bilibili.com/xxx/favlist?fid=yyy"   # 公开收藏夹，直接全部下载
.venv/bin/bilitune playlist "https://c6.y.qq.com/base/fcgi-bin/u?__=xxxx"   # QQ 音乐歌单分享链接
.venv/bin/bilitune playlist "https://163cn.tv/xxxx"                         # 网易云音乐歌单分享链接
.venv/bin/bilitune history                                  # 查看歌单进度
```
QQ 音乐 / 网易云音乐歌单：只读取歌名、歌手和时长，然后在 B 站找对应音源下载（不会从这些平台下载任何东西），歌单需要是公开的。
读取用的是两个平台网页端的公开接口（没有官方文档），平台调整后可能暂时失效，届时会明确报错。

TXT 每行一首：`后来 - 刘若英`、`稻香 周杰伦`，或直接贴 B 站链接 / BV 号。CSV 第一行写表头：`歌名,歌手,时长,链接`（后两列可省略）。

选择时：**回车**=推荐的那个，**数字**=换一个，**s**=跳过，**a**=剩下的自动，**q**=退出。
你在选第 1 首时，后面几首已经在后台搜索，选好的正在后台下载，所以按下回车就是下一首。
中途退出或断网，重新运行同一条命令会从上次的位置继续。

- 默认保存到 `~/Music/BiliTune`，文件名为 `标题 [BV号].mp3`，已下载过的会自动跳过。
- 链接里的 `?p=2` 表示只下第 2 P；多 P 视频不写 `p` 会下载全部分 P。

## 使用自己的 B 站账号（可选）
先在浏览器里登录 bilibili.com，然后：
```bash
.venv/bin/bilitune login chrome     # 也可以是 edge、safari、firefox
.venv/bin/bilitune login --status   # 查看当前状态
.venv/bin/bilitune login --logout   # 不再使用
```
- BiliTune **不会要你输入密码**，也不会复制或保存 Cookie，每次下载时直接读取浏览器的登录状态。
- macOS 可能弹出“钥匙串”授权，点“允许”即可；Safari 需要在“系统设置 → 隐私与安全性 → 完全磁盘访问权限”里允许终端。
- 登录只能拿到**你的账号本来就有权使用**的音质：Hi-res、杜比音轨需要大会员。

## 开发
```bash
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest                # 离线 + 集成测试
.venv/bin/python -m pytest -m network     # 联网实测（会访问 B 站）
```
进度与验证记录见 [docs/progress.md](docs/progress.md)。

不会用终端的话也没关系：后续版本会提供双击就能打开的网页界面和图文教程。

## 许可证
MIT
