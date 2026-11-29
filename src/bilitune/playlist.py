"""歌单导入：TXT、CSV、公开 B 站收藏夹。"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path

from bilitune import process
from bilitune.inputs import InputError, VideoRef, parse_video

FAVLIST_RE = re.compile(
    r"https?://(?:space\.bilibili\.com/\d+/favlist/?\?(?:[^#]*&)?fid=|(?:www\.)?bilibili\.com/medialist/detail/ml)(\d+)"
)


class PlaylistError(ValueError):
    """歌单无法读取。message 为中文。"""


@dataclass(frozen=True)
class Entry:
    raw: str                         # 原始文本（用于恢复时对应同一首）
    query: str = ""                  # 需要搜索时的关键词
    ref: VideoRef | None = None      # 已经是视频链接时直接下载
    expected_duration: float | None = None

    @property
    def label(self) -> str:
        return self.raw if len(self.raw) <= 60 else self.raw[:57] + "…"


def _looks_like_video(text: str) -> bool:
    t = text.strip()
    return bool(re.match(r"(?i)^(https?://|www\.|m\.bilibili|bilibili\.com|b23\.tv|bv[0-9a-z]{10}$|av\d+$)", t))


def entry_from_text(text: str) -> Entry:
    t = text.strip()
    if _looks_like_video(t):
        try:
            return Entry(t, ref=parse_video(t))
        except InputError as exc:
            raise PlaylistError(str(exc)) from None
    # “歌名 - 歌手” → “歌名 歌手”
    query = re.sub(r"\s+[-–—]\s+", " ", t)
    return Entry(t, query=query)


def parse_duration(text: str) -> float | None:
    t = (text or "").strip()
    if not t:
        return None
    try:
        if ":" in t:
            parts = [float(p) for p in t.split(":")]
            if len(parts) > 3 or any(p < 0 for p in parts):
                return None
            total = 0.0
            for p in parts:
                total = total * 60 + p
            return total or None
        v = float(t)
        return v if v > 0 else None
    except ValueError:
        return None


def read_text_file(path: Path) -> str:
    """UTF-8（含 BOM）优先，失败再试 GB18030（中文 Windows 版 Excel/记事本常用）。"""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise PlaylistError(f"无法读取文件：{exc.strerror or exc}") from None
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise PlaylistError("无法识别文件编码，请另存为 UTF-8")


def parse_txt(text: str) -> list[Entry]:
    entries = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        try:
            entries.append(entry_from_text(s))
        except PlaylistError:
            entries.append(Entry(s, query=s))  # 不像链接就当作歌名
    return entries


# 从音乐 App / 网页复制歌单时常混入的非歌曲行
_JUNK_LINE_RE = re.compile(
    r"^(播放全部|全部播放|随机播放|下载|批量操作|更多|收藏|分享|评论|vip|svip|sq|hq|hi-?res|mv|独家|"
    r"歌曲|歌手|专辑|时长|操作|标题|序号|#|共\s*\d+\s*首.*|\d+\s*首|[\d\s:：.]+)$",
    re.IGNORECASE,
)
_PUNCT_NUM_RE = re.compile(r"^\s*\d{1,4}\s*[.、:：)）\]]\s*(?=\S)")  # “1.”“2、”“4)”
_BARE_NUM_RE = re.compile(r"^\s*\d{1,4}\s+(?=[^\s\-–—])")        # “03 侧脸”（需整体判断，见下）
_TRAILING_DUR_RE = re.compile(r"\s+\d{1,2}:\d{2}(?::\d{2})?\s*$")


def clean_pasted_lines(text: str) -> str:
    """清理从 App/网页复制来的歌单文字：去掉序号、行尾时长、“播放全部”“VIP”等非歌曲行。链接行原样保留。"""
    lines = [ln.strip() for ln in text.splitlines()]
    # 只有空格分隔的数字前缀（“03 侧脸”）至少出现 3 行时才当作序号，避免误删《7 Years》《1999》这类歌名
    bare_numbered = sum(bool(_BARE_NUM_RE.match(ln)) for ln in lines) >= 3
    out = []
    for s in lines:
        if not s or s.startswith("#"):
            continue
        if not _looks_like_video(s):
            s = _PUNCT_NUM_RE.sub("", s)
            if bare_numbered:
                s = _BARE_NUM_RE.sub("", s)
            s = _TRAILING_DUR_RE.sub("", s).strip()
            s = re.sub(r"\s+(?:vip|svip|sq|hq|mv|独家)$", "", s, flags=re.IGNORECASE).strip()
            if len(s) < 2 or _JUNK_LINE_RE.match(s):
                continue
        out.append(s)
    return "\n".join(out)


_ALIASES = {
    "title": ("title", "name", "song", "歌名", "歌曲", "歌曲名", "曲名", "标题"),
    "artist": ("artist", "singer", "歌手", "艺人", "演唱", "演唱者"),
    "duration": ("duration", "length", "时长"),
    "url": ("url", "link", "bv", "bvid", "链接", "视频", "视频链接"),
}


def parse_csv(text: str) -> list[Entry]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        return []
    header = [h.strip().lower() for h in rows[0]]
    cols: dict[str, int] = {}
    for key, names in _ALIASES.items():
        for i, h in enumerate(header):
            if h in names:
                cols[key] = i
                break
    if "title" not in cols and "url" not in cols:
        raise PlaylistError("CSV 第一行需要表头，至少包含“歌名”(title) 或“链接”(url) 列")

    def get(row, key):
        i = cols.get(key)
        return row[i].strip() if i is not None and i < len(row) else ""

    entries = []
    for row in rows[1:]:
        title, artist, url = get(row, "title"), get(row, "artist"), get(row, "url")
        dur = parse_duration(get(row, "duration"))
        if url:
            try:
                ref = parse_video(url)
                entries.append(Entry(" - ".join(x for x in (title, artist) if x) or url, ref=ref, expected_duration=dur))
                continue
            except InputError:
                pass
        if not title:
            continue
        raw = f"{title} - {artist}" if artist else title
        entries.append(Entry(raw, query=f"{title} {artist}".strip(), expected_duration=dur))
    return entries


def load_file(path: Path) -> list[Entry]:
    text = read_text_file(path)
    return parse_csv(text) if path.suffix.lower() in (".csv", ".tsv") else parse_txt(text)


def is_favlist(text: str) -> bool:
    return bool(FAVLIST_RE.match(text.strip()))


def load_favlist(url: str, extra_args: list[str] | None = None, runner=process.run) -> tuple[str, list[Entry]]:
    """读取公开收藏夹，返回（收藏夹名称，条目）。私密收藏夹会提示需要登录为其所有者。"""
    res = runner(process.ytdlp_command(*(extra_args or []), "-J", "--flat-playlist", "--", url.strip()), timeout=180)
    if not res.ok:
        from bilitune.downloader import classify_error

        kind, msg = classify_error((res.stderr + "\n" + res.stdout).splitlines() or [res.describe_failure()])
        raise PlaylistError(f"无法读取收藏夹（{kind.value}）：{msg or res.describe_failure()}")
    try:
        data = json.loads(res.stdout)
    except ValueError:
        raise PlaylistError("收藏夹信息无法解析") from None
    entries = []
    for e in data.get("entries") or []:
        vid = str(e.get("id") or "")
        if re.fullmatch(r"BV[0-9A-Za-z]{10}", vid):
            title = e.get("title") or vid
            entries.append(Entry(f"{title} [{vid}]" if title != vid else vid, ref=VideoRef(vid)))
    return str(data.get("title") or "收藏夹"), entries
