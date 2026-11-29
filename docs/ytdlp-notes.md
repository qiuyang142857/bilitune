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
| 最终文件路径 | 计划用 `--print after_move:filepath`（第 1 阶段实测确认） | 待实测 |
| 搜索前缀 | `bilisearch:关键词` / `bilisearchN:关键词`（N 为条数） | BiliBiliSearchIE._SEARCH_KEY |
| 收藏夹 URL | `space.bilibili.com/<uid>/favlist?fid=<id>` 或 `bilibili.com/medialist/detail/ml<id>`；私密收藏夹返回 -403 → 需登录，本工具不处理 | BilibiliFavoritesListIE |
| 单视频 URL | `bilibili.com/video/BV…` 或 `av…` | BiliBiliIE._VALID_URL |
| 分 P | 多 P 视频且 URL 无 `?p=` 时，默认作为播放列表返回全部分 P；`--no-playlist` 只取 P1；`?p=N` 取第 N P。标题追加 ` pNN 分P名`，id 追加 `_pN` | bilibili.py 第 776–824 行 |
