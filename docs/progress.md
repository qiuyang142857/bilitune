# 开发进度

## 第 0 阶段：项目骨架与环境检测（2026-11-29，已完成）

### 完成内容
- pyproject.toml（src 布局，依赖 yt-dlp / Typer / Rich，dev 依赖 pytest），MIT 许可证。
- `bilitune.process`：外部进程统一入口（参数列表、shell=False、超时、找不到程序/无权限/非 UTF-8 输出均不抛异常）。
- `bilitune.environment`：检测 Python、yt-dlp、FFmpeg、FFprobe 的路径与版本，检测下载/数据目录可写。
  PATH 找不到时会查 Homebrew 等常见目录（为日后“双击启动”准备）；支持 BILITUNE_FFMPEG / BILITUNE_FFPROBE 覆盖。
- `bilitune.paths`：默认下载目录 `~/Music/BiliTune`；数据目录按平台惯例（可用 BILITUNE_DATA_DIR 覆盖）。
- `bilitune doctor`：中文环境报告，有必需项失败时退出码为 1。
- docs/ytdlp-notes.md：已核对的 yt-dlp 参数、搜索前缀、收藏夹与分 P 行为。

### 验证结果
| 类型 | 结果 |
|---|---|
| 离线测试 | 19 通过（进程失败、超时、shell 注入、版本解析、路径覆盖、目录不可写、doctor 退出码） |
| 外部程序集成测试 | 1 通过：真实 yt-dlp 2026.11.23、ffmpeg 9.0.2、ffprobe 9.0.2（Homebrew，arm64） |
| B 站联网实测 | 未执行（本阶段不涉及网络） |
| 平台 | macOS Apple Silicon，Python 3.15.0 实测；Python 3.11–3.14、Windows、Linux 未实测 |

### 已知问题
- `doctor` 检查目录时会自动创建 `~/Music/BiliTune` 和数据目录。
- 无参数运行 `bilitune` 目前显示帮助（退出码 2，Typer 默认行为）；第 4 阶段改为进入交互界面。

## 下一步（第 1 阶段：单视频下载）
- 输入解析：BV/av 号、完整链接、b23.tv 短链、`?p=` 分 P。
- 下载：`-x --audio-format mp3`，`--print after_move:filepath` 判定最终文件，校验文件存在且 ffprobe 可读。
- 外部失败分类：网络、视频不存在、需要登录/付费（直接告知，不尝试绕过）、FFmpeg 失败。
- 需要用户提供：1–2 个有权下载的视频链接（最好含多 P），以及一个公开收藏夹。
