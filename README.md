# BiliTune

> 免费开源、在你自己电脑上运行的小工具：把你**有权下载**的 B 站视频里的音频保存成 MP3。

⚠️ **开发中**：目前只完成了第 0 阶段（环境检查），还不能下载。

## 用途限制
- 只用于你有权下载的内容（例如自己上传的、作者允许下载的）。
- 不提供、也不会提供绕过付费、会员、登录或平台限制的功能。
- 转成 MP3 不会让音质变好，音质取决于 B 站原始音源。

## 支持的平台
| 平台 | 状态 |
|---|---|
| macOS（Apple Silicon） | 已实测 |
| macOS（Intel）、Windows、Linux | 代码兼容，**未实测** |

## 现在能试什么（开发者）
```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/bilitune doctor      # 检查 Python / yt-dlp / FFmpeg 是否就绪
.venv/bin/python -m pytest     # 运行测试
```
需要提前安装 FFmpeg：macOS 运行 `brew install ffmpeg`。

不会用终端的话也没关系：后续版本会提供双击就能打开的网页界面和图文教程。

## 许可证
MIT
