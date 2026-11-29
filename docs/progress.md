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

## 第 1 阶段：单视频下载（2026-11-29，已完成）

### 完成内容
- `bilitune.inputs`：解析 BV 号（大小写前缀均可）、av 号、www/m 站链接、b23.tv 短链；去掉 spm_id_from / vd_source 等跟踪参数，保留 `?p=`；拒绝非 B 站域名、收藏夹页、非法分 P。
- `bilitune.process.stream`：逐行读取长时间运行的 yt-dlp 输出。
- `bilitune.downloader`：
  - 只拉音频流（`-f ba/b`），默认转 MP3（`--audio-quality 0`），可选 `m4a` 直接保留原始 AAC 不重新编码；写入标题/作者元数据。
  - 文件名 `标题 [BV号].mp3`，Windows 兼容字符。
  - 用 `--print after_move` 拿到最终路径，再用 ffprobe 核实：存在、非空、扩展名正确、含音频流、时长 > 0。
  - 退出码 0 但没报告文件、报告的文件不存在 → 判为失败，不误报成功。
  - 失败分类：网络、不存在、需要登录、付费/会员、地区限制、B 站风控（412/429）、解析失败、转码失败、输出异常、环境缺失。
    展示时去掉 yt-dlp 的“试试 VPN/代理”建议（不提供绕过）。
  - 同一视频已下载且校验通过时直接跳过，不再联网。
  - 多 P 部分失败时保留已完成文件的信息。
- CLI：`bilitune get <链接…> [-o 目录] [-f mp3|m4a]`，串行处理、进度条、任一失败退出码 1。

### 验证结果
| 类型 | 结果 |
|---|---|
| 离线测试 | 70 通过（含输入解析 31 例、错误分类 9 例、假 runner 模拟成功/失败/无文件/空文件/部分失败/启动失败/跳过） |
| 外部程序集成测试 | 3 通过：真实 ffmpeg 生成音频，ffprobe 校验正常文件、伪 mp3、空文件、只有视频流的文件 |
| B 站联网实测 | 已执行：BV1Vk4y1W7xa、BV1X24y1A7MU 下载 MP3 成功（约 275 kbps VBR，48 kHz，含标题/作者标签）；m4a 模式得到原始 AAC 约 242 kbps；重复下载正确跳过；不存在的 BV、格式非法的 BV 正确报错；`pytest -m network` 1 通过 |
| 未执行 | 多 P 视频实测（未提供多 P 测试链接，仅源码核对 + 离线模拟）；b23.tv 短链实测（无测试短链）；Windows / Linux |

### 已知问题
- 未登录时 B 站最高给约 236 kbps AAC；转成 MP3 不会提升音质，想无二次损失可用 `-f m4a`。
- 多 P 视频不带 `?p=` 时会下载全部分 P（yt-dlp 默认行为），尚未实测。
- av 号输入无法提前判断是否已下载（文件名里是 BV 号），会交给 yt-dlp 处理。
- 错误分类基于 yt-dlp 英文报错的关键字，yt-dlp 改措辞后可能落入“未知错误”。

## 下一步（第 2 阶段：歌曲搜索）
- `bilisearchN:关键词` 取候选（标题、UP 主、时长、播放量），让用户选择后下载。
- 评估是否需要 RapidFuzz 做歌名/时长匹配排序（需要时再加入并说明理由）。

## 第 1.5 阶段：使用自己的 B 站登录（2026-11-29，已完成）

用户要求支持登录，以便获取账号本身有权使用的音质（大会员 Hi-res / 杜比）。

### 完成内容
- `bilitune login chrome|edge|safari|…`、`--cookies cookies.txt`、`--status`、`--logout`。
  检测为“已登录”后才保存设置；只保存浏览器名称或文件路径。
- 登录检测：`bilitune._navcheck` 子进程请求 B 站 nav 接口，只取 isLogin / vipStatus / uname。
  （最初用“可用分辨率”判断，实测未登录也能拿到 1080 级视频，已放弃。）
- `bilitune get` 自动带上登录参数；`--guest` 本次不用登录。
- Cookie 读取失败单独分类，并给出 macOS 提示（钥匙串授权、Safari 需完全磁盘访问权限）。

### 验证结果
| 类型 | 结果 |
|---|---|
| 离线测试 | 90 通过（新增：设置读写与损坏文件、nav 结果解释、Cookie 错误提示、login/logout/--guest 的 CLI 流程） |
| 外部程序集成测试 | 3 通过（同上阶段） |
| B 站联网实测 | 2 通过：真实下载；空 Cookie 文件被 B 站正确识别为未登录。Firefox 未安装时正确报“没找到 Cookie 数据库” |
| 未执行 | **用真实登录账号的检测与下载**：读取 Chrome/Edge Cookie 会弹出 macOS 钥匙串授权，需要用户本人操作；大会员 FLAC/杜比音轨实测 |

### 已知问题
- 使用 `--cookies FILE` 时 yt-dlp 会把 Cookie 写回该文件（yt-dlp 自身行为）。
- 大会员音源转成 MP3 仍是有损；以后可考虑提供 FLAC 原样保存选项。
