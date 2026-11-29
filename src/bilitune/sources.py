"""外部音乐平台歌单来源（只读取歌名/歌手/时长）。新增平台只需在 SOURCES 里登记。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from bilitune import netease, qqmusic
from bilitune.playlist import Entry


@dataclass(frozen=True)
class Source:
    key: str                     # 记录进度用的前缀
    label: str                   # 中文名
    is_link: Callable[[str], bool]
    load: Callable[[str], tuple[str, str, list[Entry]]]  # → (歌单编号, 歌单名, 条目)


SOURCES = [
    Source("qqmusic", "QQ 音乐", qqmusic.is_qq_link, qqmusic.load),
    Source("netease", "网易云音乐", netease.is_link, netease.load),
]


def extract(text: str) -> str | None:
    """从链接或 App 分享文字（如“分享歌单: xx https://163cn.tv/abc (来自@网易云音乐)”）中取出支持的歌单链接。"""
    import re

    t = text.strip()
    for cand in [t, *re.findall(r"https?://[^\s，。（）()]+", t)]:
        if any(s.is_link(cand) for s in SOURCES):
            return cand
    return None


def match(text: str) -> Source | None:
    url = extract(text)
    return next((s for s in SOURCES if s.is_link(url)), None) if url else None


def load(text: str) -> tuple[str, str, list[Entry], Source]:
    """返回（进度记录键, 歌单名, 条目, 来源）。调用前应先用 match 判断。"""
    url = extract(text)
    src = match(text)
    if src is None or url is None:
        raise ValueError("not a supported playlist link")
    pid, name, entries = src.load(url)
    return f"{src.key}:{pid}", name, entries, src
