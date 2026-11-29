"""歌曲搜索与自动选源。

用 yt-dlp 的 `bilisearchN:关键词` 取得候选（已在 2026.11.23 源码核对），
再按“标题匹配 + 时长 + 关键词 + 播放量”打分，默认直接选第一名。
"""

from __future__ import annotations

import math
import re
import time
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Callable

from bilitune import process
from bilitune.downloader import FailureKind, classify_error
from bilitune.inputs import VideoRef

_SEP = "\x1f"  # 字段分隔符：标题里几乎不可能出现
_FIELDS = ("id", "title", "uploader", "duration", "view_count")
_TEMPLATE = _SEP.join(f"%({f})s" for f in _FIELDS)

# 标题里出现这些词通常说明不是原曲；用户搜索词里包含时不扣分。
NEGATIVE_WORDS = {
    "伴奏": 40, "纯伴奏": 40, "karaoke": 40, "ktv": 30, "翻唱": 35, "cover": 35, "教学": 45, "教程": 45,
    "reaction": 45, "反应": 30, "合拍": 40, "打多少分": 45, "弹唱": 30, "钢琴": 25, "吉他": 25, "古筝": 25,
    "dj": 25, "remix": 25, "混剪": 30, "鬼畜": 40, "片段": 25, "cut": 20, "抖音": 15, "女声版": 25, "男声版": 25,
    "和声分离": 30, "左右双声道": 30, "纯音乐": 25, "八音盒": 30, "1小时": 35, "一小时": 35, "单曲循环": 30,
    "单循": 25, "循环": 20, "live": 25, "现场": 25, "演唱会": 25, "劲歌金曲": 20, "试听": 20, "降调": 25, "升调": 25,
    # 乐谱 / 演奏教学类：音频通常不是原曲
    "鼓谱": 50, "架子鼓": 45, "爵士鼓": 45, "打鼓": 40, "乐谱": 45, "曲谱": 45, "简谱": 45, "吉他谱": 45,
    "琴谱": 50, "光遇": 45, "sky studio": 45, "还原": 20, "复刻": 20,
    "指弹": 35, "弹奏": 35, "计算器": 40, "扒谱": 45, "动态谱": 45, "演奏": 20, "唱歌技巧": 45, "怎么唱": 45,
}
# “奥特曼版”“女声版”“钢琴版”之类的改编版本；这些“版”不扣分
_VERSION_RE = re.compile(r"(\w{1,6})版")
_OK_VERSIONS = {"完整", "正式", "官方", "原", "高音质", "无损", "录音室", "电影", "电视剧", "剧", "mv", "歌词", "高清", "纯享"}
OFFICIAL_UPLOADER_WORDS = ("官方", "official", "music", "唱片", "records", "娱乐")

POSITIVE_WORDS = {"官方": 6, "mv": 5, "原唱": 6, "完整版": 4, "无损": 3, "hi-res": 3, "hires": 3, "歌词": 2}

# 置信度阈值：低于它时不自动下载
MIN_CONFIDENT_SCORE = 50.0


@dataclass(frozen=True)
class Candidate:
    video_id: str
    title: str
    uploader: str = ""
    duration: float | None = None
    view_count: int | None = None

    @property
    def ref(self) -> VideoRef:
        return VideoRef(self.video_id)


@dataclass
class Ranked:
    candidate: Candidate
    score: float
    reasons: list[str] = field(default_factory=list)


@dataclass
class SearchResult:
    query: str
    ranked: list[Ranked] = field(default_factory=list)
    failure: FailureKind | None = None
    message: str = ""

    @property
    def best(self) -> Ranked | None:
        return self.ranked[0] if self.ranked else None

    @property
    def confident(self) -> bool:
        return bool(self.best and self.best.score >= MIN_CONFIDENT_SCORE)


def normalize(text: str) -> str:
    """小写、全角转半角、去掉空白和标点，便于“A-Lin” 与 “A_Lin” 互相匹配。"""
    t = unicodedata.normalize("NFKC", text).lower()
    return "".join(ch for ch in t if ch.isalnum())


def query_tokens(query: str) -> list[str]:
    # 只按空白、逗号、斜杠和“空格包围的横线”切分；A-Lin、G.E.M. 这类艺名保持完整
    parts = re.split(r"\s+[-–—]\s+|[\s/|,，、]+", unicodedata.normalize("NFKC", query))
    toks = [normalize(p) for p in parts]
    return [t for t in toks if t]


def _to_float(s: str) -> float | None:
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def parse_search_output(stdout: str) -> list[Candidate]:
    out: list[Candidate] = []
    seen: set[str] = set()
    for line in stdout.splitlines():
        parts = line.split(_SEP)
        if len(parts) != len(_FIELDS):
            continue
        vid, title, uploader, duration, views = parts
        if not re.fullmatch(r"BV[0-9A-Za-z]{10}", vid) or vid in seen:
            continue
        seen.add(vid)
        dur = _to_float(duration)
        vc = _to_float(views)
        out.append(Candidate(vid, title, "" if uploader == "NA" else uploader, dur, int(vc) if vc is not None else None))
    return out


def score(query: str, c: Candidate, expected_duration: float | None = None) -> Ranked:
    reasons: list[str] = []
    title_n = normalize(c.title)
    toks = query_tokens(query)
    q_n = normalize(query)

    # 1. 标题匹配（最多 60 分）：搜索词各部分是否出现在标题或 UP 主名中
    hay = title_n + normalize(c.uploader)
    hit = [t for t in toks if t in hay]
    coverage = len(hit) / len(toks) if toks else 0
    s = 50 * coverage + 10 * SequenceMatcher(None, q_n, title_n).ratio()
    if coverage < 1 and toks:
        reasons.append(f"标题缺少：{'、'.join(t for t in toks if t not in hit)}")

    # 2. 时长（最多 ±30）
    d = c.duration
    if d is None:
        reasons.append("时长未知")
    elif expected_duration:
        diff = abs(d - expected_duration)
        # 歌单提供了原曲时长（如 QQ 音乐）：差太多基本不是同一版本
        s += 20 if diff <= 5 else 10 if diff <= 15 else -15 if diff <= 30 else -35
        if diff > 15:
            reasons.append(f"时长相差 {diff:.0f} 秒")
    elif d < 60:
        s -= 30
        reasons.append("太短，可能是片段")
    elif d > 900:
        s -= 30
        reasons.append("太长，可能是合集或循环")
    elif 120 <= d <= 480:
        s += 10

    # 3. 关键词
    low = unicodedata.normalize("NFKC", c.title).lower()
    q_low = unicodedata.normalize("NFKC", query).lower()
    for w, pen in NEGATIVE_WORDS.items():
        if w in low and w not in q_low:
            s -= pen
            reasons.append(f"含“{w}”")
    for w, bonus in POSITIVE_WORDS.items():
        if w in low:
            s += bonus
    for m in _VERSION_RE.finditer(low):
        word = m.group(1)
        if not any(word.endswith(ok) for ok in _OK_VERSIONS) and f"{word}版" not in q_low and not any(
            f"{word}版".endswith(neg) for neg in NEGATIVE_WORDS
        ):
            s -= 20
            reasons.append(f"可能是改编版本（{word}版）")
            break
    up = c.uploader.lower()
    if any(w in up for w in OFFICIAL_UPLOADER_WORDS):
        s += 8

    # 4. 播放量（最多约 +20）：热门的更可能是原曲
    if c.view_count:
        s += min(20.0, 3 * math.log10(c.view_count + 1))
    return Ranked(c, round(s, 1), reasons)


def rank(query: str, cands: list[Candidate], expected_duration: float | None = None) -> list[Ranked]:
    return sorted((score(query, c, expected_duration) for c in cands), key=lambda r: r.score, reverse=True)


def search(
    query: str,
    limit: int = 5,
    extra_args: list[str] | None = None,
    expected_duration: float | None = None,
    runner: Callable = process.run,
    sleep: Callable[[float], None] = time.sleep,
    retry_delays: tuple[float, ...] = (5.0, 15.0),
) -> SearchResult:
    q = query.strip()
    if not q:
        return SearchResult(q, failure=FailureKind.UNSUPPORTED, message="搜索词为空")
    limit = max(1, min(limit, 20))
    args = process.ytdlp_command(
        *(extra_args or []),
        "--no-playlist",      # 多 P 视频只取第 1 P 的信息
        "--ignore-errors",    # 个别候选失败不影响其它候选
        "--socket-timeout", "30",
        "-O", _TEMPLATE,
        f"bilisearch{limit}:{q}",
    )
    attempts = (0.0, *retry_delays)
    res = None
    for i, delay in enumerate(attempts):
        if delay:
            sleep(delay)  # B 站 412 风控：按普通客户端的做法稍后重试，不做任何规避
        res = runner(args, timeout=180)
        if res.error:
            return SearchResult(q, failure=FailureKind.ENVIRONMENT, message=res.error)
        cands = parse_search_output(res.stdout)
        if cands:
            return SearchResult(q, rank(q, cands, expected_duration))
        kind, msg = classify_error((res.stderr + "\n" + res.stdout).splitlines())
        if kind is not FailureKind.RATE_LIMITED:
            break
    if res is not None and res.returncode == 0:
        return SearchResult(q, failure=None, message="没有找到结果")
    return SearchResult(q, failure=kind, message=msg)
