"""网易云音乐公开歌单导入：只读取歌名、歌手、时长，用来在 B 站搜索。

不会从网易云音乐下载任何音频。接口为网页端使用的公开接口（非官方文档，2026-11-29 实测可用）。
"""

from __future__ import annotations

import json
import re
from typing import Callable

from bilitune import net
from bilitune.inputs import host_of
from bilitune.playlist import Entry, PlaylistError
from bilitune.qqmusic import _clean_name

_REFERER = "https://music.163.com/"
_DETAIL = "https://music.163.com/api/v6/playlist/detail?id={id}&n=100000"
_SONGS = "https://music.163.com/api/song/detail/?ids=[{ids}]"
_HOSTS = {"music.163.com", "y.music.163.com", "m.music.163.com", "163cn.tv"}
_BATCH = 200


def is_link(text: str) -> bool:
    t = text.strip()
    return "://" in t and host_of(t) in _HOSTS


def playlist_id(url: str, fetch: Callable = net.fetch) -> str:
    u = url.strip()
    if host_of(u) == "163cn.tv":  # App 分享短链
        u, _ = fetch(u)
        if host_of(u) not in _HOSTS - {"163cn.tv"}:
            raise PlaylistError("短链没有跳转到网易云音乐页面")
    # 歌单链接可能把参数放在 # 后面：music.163.com/#/playlist?id=123
    if re.search(r"/(song|album|artist|mv|dj)\b", u) and "playlist" not in u:
        raise PlaylistError("这不是歌单链接。请分享整个歌单，或直接用歌名搜索")
    if m := re.search(r"playlist[^?#]*[?&](?:[^#]*&)?id=(\d+)", u) or re.search(r"/playlist/(\d+)", u):
        return m.group(1)
    raise PlaylistError("无法从链接中识别网易云音乐歌单编号")


def _entry(name: str, artists: list[str], duration_ms) -> Entry | None:
    name = (name or "").strip()
    if not name:
        return None
    artists = [a.strip() for a in artists if a and a.strip()]
    raw = f"{name} - {'/'.join(artists)}" if artists else name
    query = f"{_clean_name(name)} {_clean_name(artists[0])}" if artists else _clean_name(name)
    dur = duration_ms / 1000 if isinstance(duration_ms, (int, float)) and duration_ms > 0 else None
    return Entry(raw, query=query, expected_duration=dur)


def parse_detail(text: str) -> tuple[str, list[Entry], list[int]]:
    """返回（歌单名，已包含的歌曲，需要另外查询的歌曲编号）。"""
    try:
        data = json.loads(text)
    except ValueError:
        raise PlaylistError("网易云音乐返回的内容无法解析") from None
    code = data.get("code")
    p = data.get("playlist")
    if code in (401, 403, 404) or not p:
        raise PlaylistError("没有找到这个歌单，可能是私密歌单或已删除")
    if code != 200:
        raise PlaylistError(f"网易云音乐返回错误（code {code}）")
    tracks = p.get("tracks") or []
    entries = [e for t in tracks if (e := _entry(t.get("name"), [a.get("name", "") for a in t.get("ar") or []], t.get("dt")))]
    have = {t.get("id") for t in tracks}
    missing = [x["id"] for x in p.get("trackIds") or [] if x.get("id") not in have]
    return (p.get("name") or "网易云音乐歌单").strip(), entries, missing


def parse_songs(text: str) -> dict[int, Entry]:
    try:
        data = json.loads(text)
    except ValueError:
        raise PlaylistError("网易云音乐返回的内容无法解析") from None
    out = {}
    for s in data.get("songs") or []:
        e = _entry(s.get("name"), [a.get("name", "") for a in s.get("artists") or s.get("ar") or []],
                   s.get("duration") or s.get("dt"))
        if e:
            out[s.get("id")] = e
    return out


def load(url: str, fetch: Callable = net.fetch) -> tuple[str, str, list[Entry]]:
    pid = playlist_id(url, fetch)
    _, body = fetch(_DETAIL.format(id=pid), referer=_REFERER)
    name, entries, missing = parse_detail(body)
    # 歌单较长时详情接口只返回部分歌曲，其余按编号分批补全（保持原顺序）
    for i in range(0, len(missing), _BATCH):
        batch = missing[i:i + _BATCH]
        _, body = fetch(_SONGS.format(ids=",".join(str(x) for x in batch)), referer=_REFERER)
        found = parse_songs(body)
        entries.extend(found[x] for x in batch if x in found)
    if not entries:
        raise PlaylistError("歌单是空的")
    return pid, name, entries
