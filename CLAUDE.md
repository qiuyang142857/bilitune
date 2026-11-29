# BiliTune 开发约束

本地运行的 B 站音频下载工具（yt-dlp + FFmpeg），免费开源。界面默认中文。

## 边界
- 只处理用户有权下载的 B 站内容。不实现绕过付费、DRM、登录权限或风控的功能。
- 登录 = 使用用户自己浏览器中的 B 站登录（yt-dlp --cookies-from-browser / --cookies）。
  不接触密码、不复制/保存/打印 Cookie 内容；settings.json 只记浏览器名或 cookies.txt 路径。
- 不要：服务器、账号系统、AI API、遥测、Docker、Redis、Electron、前端框架。
- 本地网页界面：标准库 http.server + 单个 HTML（src/bilitune/web/index.html），仅监听 127.0.0.1；
  所有 API 必须校验 Host 头与启动令牌；不得新增读取任意本地路径的接口。
- 下载全局并发 1：网页多任务通过 App.download_lock 共享。
- 网易云 / QQ 音乐 / Spotify 链接导入留到后续版本。

## 技术
- Python 3.11+，src/bilitune/ 布局，pyproject.toml。核心依赖仅 yt-dlp、Typer、Rich。
- RapidFuzz / Mutagen / Questionary 仅在具体功能需要时引入，并在 docs/progress.md 写明原因。
- 外部程序只经 `bilitune.process.run()` 调用：参数列表、shell=False、永不抛 OSError。
- yt-dlp 只用 `process.ytdlp_command()`（当前解释器 + `--ignore-config`）。
  唯一例外：`bilitune._navcheck` 在独立子进程里用 yt-dlp Python API 查询登录状态（CLI 无此功能）。
- FFmpeg/FFprobe 用 `environment.find_executable()` 查找（支持 BILITUNE_FFMPEG / BILITUNE_FFPROBE）。
- 默认 MP3、并发 1。不宣传转码提升音质。
- yt-dlp 参数、搜索前缀、收藏夹、分 P 行为：先核对已安装版本的 --help 或源码，记录到 docs/ytdlp-notes.md。

## 平台
- 实机：macOS Apple Silicon。CI（.github/workflows/tests.yml）：Windows / macOS / Ubuntu × Python 3.11 / 3.13，
  另有 Windows BiliTune.bat 启动测试。CI 不访问 B 站。文档必须如实区分“实机使用”与“CI 自动测试”。
- 跨平台要点：子进程一律 child_env()（PYTHONUTF8）；读写文本显式 encoding；输出重定向时 cli 切换 UTF-8；.bat 用 CRLF。

## 工作流
- 虚拟环境：`.venv`（`python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'`）。
- 测试：`.venv/bin/python -m pytest`（默认跳过 network）；`-m integration` 调用真实外部程序；`-m network` 联网。
- 每阶段结束更新 docs/progress.md：完成内容、三类测试结果（离线 / 集成 / 联网，未执行就写未执行）、已知问题、下一步。
- 推送远端、创建公开仓库、发布版本、系统级安装：需用户明确授权。
