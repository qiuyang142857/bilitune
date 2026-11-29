"""把 OCR 识别出的文字块整理成“歌名 - 歌手”列表。纯函数，便于测试。

典型音乐 App 歌单截图：每首歌一行大字（歌名），下面一行小字（“歌手 - 专辑”或“歌手”），
左边有序号、右边有时长，还夹着 VIP/SQ 标记和“播放全部”“共 N 首”等界面文字。
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass


@dataclass(frozen=True)
class Box:
    text: str
    x: float  # 0–1，左上角为原点
    y: float
    w: float
    h: float

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


_BADGE_RE = re.compile(r"^\s*(?:(?:vip|svip|sq|hq|hi-?res|mv|独家|杜比|dolby|无损|原唱|试听)\s*[\]］】|)）>」]?\s*)+", re.IGNORECASE)
_JUNK_RE = re.compile(
    r"^(?:[\d\s:：.·•]+|▶?\s*(?:播放全部|全部播放|随机播放|顺序播放|批量操作|多选|排序|下载|更多|收藏|分享|评论|管理|搜索)\s*(?:\(\d+\))?|"
    r"共\s*\d+\s*首.*|\d+\s*首|vip|svip|sq|hq|mv|hi-?res|歌曲|歌手|专辑|时长|标题|#)$",
    re.IGNORECASE,
)
_CJK = r"㐀-鿿豈-﫿"


def clean_text(t: str) -> str:
    t = t.replace("　", " ").strip()
    # Windows OCR 会在中文字之间插入空格：“海 阔 天 空” → “海阔天空”
    t = re.sub(rf"(?<=[{_CJK}])\s+(?=[{_CJK}])", "", t)
    t = re.sub(r"^[>»›▶►•·,，.。:：;；|'\"`~\-_=+*]+\s*", "", t)  # 图标被识别成的杂符号（▶→“>”、序号→“,”）
    t = _BADGE_RE.sub("", t)
    t = re.sub(r"\s+\d{1,2}:\d{2}$", "", t)  # 行尾时长
    return re.sub(r"\s+", " ", t).strip(" |·•")


def is_junk(t: str) -> bool:
    return len(t) < 1 or bool(_JUNK_RE.match(t)) or (len(t) == 1 and not re.match(rf"[{_CJK}A-Za-z]", t))


def merge_rows(boxes: list[Box]) -> list[Box]:
    """垂直方向重叠的文字块合并为一行（从左到右拼接）。"""
    rows: list[list[Box]] = []
    for b in sorted(boxes, key=lambda b: b.cy):
        for row in rows:
            ref = row[0]
            if abs(b.cy - ref.cy) < min(b.h, ref.h) * 0.5:
                row.append(b)
                break
        else:
            rows.append([b])
    merged = []
    for row in rows:
        row.sort(key=lambda b: b.x)
        x0 = min(b.x for b in row)
        y0 = min(b.y for b in row)
        x1 = max(b.x + b.w for b in row)
        h = max(b.h for b in row)
        # 同一行相距较远的块（歌名 … 歌手）用“ - ”分隔；挨得很近的是同一句被拆开，用空格
        text = row[0].text
        for prev, cur in zip(row, row[1:]):
            gap = cur.x - (prev.x + prev.w)
            text += (" - " if gap > 2 * max(prev.h, cur.h) else " ") + cur.text
        merged.append(Box(text, x0, y0, x1 - x0, h))
    return sorted(merged, key=lambda b: b.y)


def _artist_part(sub: str) -> str:
    """“歌手 - 专辑”“歌手 · 专辑”只取歌手。

    Windows OCR 常把“-”识别成汉字“一”（“周杰伦一魔杰座”）：两边各至少 2 个字时才当作分隔符，
    避免拆坏“王一博”这类名字。
    """
    # Windows 会把 VIP/SQ 等小标记识别成零散的单字（“〔 刁 BEYOND”），去掉开头的单字碎片
    sub = re.sub(r"^(?:[^\sA-Za-z0-9]\s+|\S\s+(?=\S\s))+(?=\S{2,})", "", sub.strip())
    head = re.split(r"\s*[-–—·•|]\s*", sub, maxsplit=1)[0].strip()
    m = re.match(rf"^([{_CJK}A-Za-z]{{2,}})\s*一\s*([{_CJK}A-Za-z]{{2,}}.*)$", head)
    return m.group(1) if m else head


def _split_sizes(rows: list[Box]) -> float | None:
    """若字号明显分为大小两档（歌名/歌手），返回分界值；否则 None。

    用 Otsu 法找使两组差异最大的分界，再要求大字平均比小字大 6% 以上，
    且两档数量接近（每首歌一大一小），避免把全是同字号的列表硬拆。
    """
    hs = sorted(b.h for b in rows)
    n = len(hs)
    if n < 2:
        return None
    best, best_i = -1.0, None
    for i in range(1, n):
        a, b = hs[:i], hs[i:]
        w0, w1 = len(a) / n, len(b) / n
        score = w0 * w1 * (statistics.mean(b) - statistics.mean(a)) ** 2
        if score > best:
            best, best_i = score, i
    small, big = hs[:best_i], hs[best_i:]
    if statistics.mean(big) < statistics.mean(small) * 1.06:
        return None
    if min(len(small), len(big)) < max(1, 0.4 * max(len(small), len(big))):
        return None
    return (small[-1] + big[0]) / 2


def _otsu(values: list[float]) -> tuple[float, list[float], list[float]] | None:
    vs = sorted(values)
    n = len(vs)
    if n < 2:
        return None
    best, best_i = -1.0, None
    for i in range(1, n):
        a, b = vs[:i], vs[i:]
        score = (len(a) / n) * (len(b) / n) * (statistics.mean(b) - statistics.mean(a)) ** 2
        if score > best:
            best, best_i = score, i
    return (vs[best_i - 1] + vs[best_i]) / 2, vs[:best_i], vs[best_i:]


def _pair_by_spacing(rows: list[Box]) -> list[str] | None:
    """字号分不开时（Windows OCR 的行高受小标记影响），按行距配对：
    歌名和下面的歌手行挨得很近，两首歌之间的间距明显更大。"""
    if len(rows) < 4:
        return None
    gaps = [rows[i + 1].y - (rows[i].y + rows[i].h) for i in range(len(rows) - 1)]
    res = _otsu(gaps)
    if res is None:
        return None
    cut, small, big = res
    if not small or not big or statistics.mean(big) < max(0.01, statistics.mean(small)) * 2.5:
        return None
    out: list[str] = []
    group = [rows[0]]
    for r, gap in zip(rows[1:], gaps):
        if gap < cut:
            group.append(r)
        else:
            out.extend(_group_to_lines(group))
            group = [r]
    out.extend(_group_to_lines(group))
    return out


def _group_to_lines(group: list[Box]) -> list[str]:
    if len(group) == 2:
        artist = _artist_part(group[1].text)
        return [f"{group[0].text} - {artist}" if artist else group[0].text]
    return [g.text for g in group]


def to_song_lines(boxes: list[Box]) -> list[str]:
    cleaned = []
    for b in boxes:
        t = clean_text(b.text)
        if t and not is_junk(t):
            cleaned.append(Box(t, b.x, b.y, b.w, b.h))
    rows = merge_rows(cleaned)
    rows = [Box(clean_text(r.text), r.x, r.y, r.w, r.h) for r in rows]
    rows = [r for r in rows if r.text and not is_junk(r.text)]
    if not rows:
        return []
    cut = _split_sizes(rows)
    if cut is None:
        return _pair_by_spacing(rows) or [r.text for r in rows]

    out: list[str] = []
    i = 0
    while i < len(rows):
        r = rows[i]
        if r.h >= cut:
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            if nxt and nxt.h < cut and nxt.y - (r.y + r.h) < r.h * 1.5:
                artist = _artist_part(nxt.text)
                out.append(f"{r.text} - {artist}" if artist else r.text)
                i += 2
                continue
            out.append(r.text)
        # 没有歌名可以配对的小字（例如页面副标题）直接丢弃
        i += 1
    return out
