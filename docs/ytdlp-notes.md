# yt-dlp 行为核对记录

核对版本：yt-dlp 2026.11.23（`.venv/bin/python -m yt_dlp --version`），来源为 `--help` 与
`yt_dlp/extractor/bilibili.py` 源码。升级 yt-dlp 后需复核。

| 项目 | 结论 | 依据 |
|---|---|---|
| 忽略全局配置 | `--ignore-config`（别名 `--no-config`） | --help |
| 关闭颜色 | `--color never` | --help |
| 提取音频 | `-x --audio-format mp3 --audio-quality 0..10 或 128K`，默认质量 5 | --help |
| 指定 FFmpeg | `--ffmpeg-location PATH`（文件或所在目录） | --help |
| 打印字段 | `-O/--print [WHEN:]TEMPLATE`，隐含 --quiet 与 --simulate，需下载时加 `--no-simulate` | --help |
| 最终文件路径 | `--print after_move:<前缀>%(filepath)s` 输出转换后的最终路径；目标文件已存在时也会输出（仍会重新拉取音频流，所以 BiliTune 先自行按 `[id].ext` 查找跳过） | 2026-11-29 实测 |
| 只要音频 | `-f ba/b`：B 站未登录时可取到 30216/30232/30280 三档 AAC，最高约 236 kbps；Hi-res/杜比需登录或会员，BiliTune 不处理 | 2026-11-29 实测 |
| 进度输出 | `--print` 隐含 quiet，需加 `--progress --newline` 并用 `--progress-template download:…%(progress._percent_str)s` | 2026-11-29 实测 |
| 无效视频报错 | 已删除/不存在：`This video may be deleted or geo-restricted`；格式非法的 BV：`extractor error (KeyError('bvid'))` | 2026-11-29 实测 |
| b23.tv 短链 | yt-dlp 无专门提取器，BiliTune 自行跟随重定向 | 源码 grep |
| 搜索前缀 | `bilisearch:关键词` / `bilisearchN:关键词`（N 为条数） | BiliBiliSearchIE._SEARCH_KEY |
| 收藏夹 URL | `space.bilibili.com/<uid>/favlist?fid=<id>` 或 `bilibili.com/medialist/detail/ml<id>`；私密收藏夹返回 -403 → 需登录，本工具不处理 | BilibiliFavoritesListIE |
| 单视频 URL | `bilibili.com/video/BV…` 或 `av…` | BiliBiliIE._VALID_URL |
| 分 P | 多 P 视频且 URL 无 `?p=` 时，默认作为播放列表返回全部分 P；`--no-playlist` 只取 P1；`?p=N` 取第 N P。标题追加 ` pNN 分P名`，id 追加 `_pN` | bilibili.py 第 776–824 行 |
| 登录 | `--cookies-from-browser chrome/edge/safari/firefox…` 或 `--cookies FILE`（注意：会把 Cookie 写回该文件）。yt-dlp 以 SESSDATA Cookie 判断是否登录 | --help、BilibiliBaseIE.is_logged_in |
| 大会员音轨 | 提取器会加入 `dash.flac.audio`（Hi-res）与 `dash.dolby.audio`（杜比），仅当账号有权限时 B 站才返回 | bilibili.py extract_formats |
| 未登录画质 | 2026-11-29 实测未登录已可拿到 1012 高的视频流，**不能**用分辨率判断登录 → 改为请求 /x/web-interface/nav | 实测 |
| 搜索结果字段 | `--flat-playlist` 只有 av 号 URL，无标题/时长；需完整解析，`-O` 可取 id(BV)/title/uploader/duration/view_count，5 条约 9 秒 | 2026-11-29 实测 |
| 搜索 412 | `api.bilibili.com/x/web-interface/search/type` 常返回 412 Precondition Failed（风控），间隔后重试通常恢复 | 2026-11-29 实测 |
