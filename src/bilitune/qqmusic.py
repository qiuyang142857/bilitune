"""QQ 音乐公开歌单导入：只读取歌名、歌手、时长，用来在 B 站搜索。

不会从 QQ 音乐下载任何音频。仅支持“公开可见”的歌单；接口为 QQ 音乐网页端使用的公开接口，
非官方文档，可能随时变化（2026-11-29 实测可用）。
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from typing import Callable

from bilitune.playlist import Entry, PlaylistError

_UA = "Mozilla/5.0"
_API = (
    "https://c.y.qq.com/qzone/fcg-bin/fcg_ucc_getcdinfo_byids_cp.fcg"
    "?type=1&json=1&utf8=1&onlysong=0&format=json&disstid={id}"
)
_SHORT_HOST_RE = re.compile(r"^c\d*\.y\.qq\.com$")
_ID_PATTERNS = [
    re.compile(r"/playlist/(\d+)"),                 # y.qq.com/n/ryqq/playlist/123
    re.compile(r"/taoge\.html.*?[?&]id=(\d+)"),     # i.y.qq.com/n2/m/share/details/taoge.html?id=123
    re.compile(r"[?&](?:disstid|dissid)=(\d+)"),
]


def is_qq_link(text: str) -> bool:
    host = (urllib.parse.urlsplit(text.strip()).hostname or "").lower()
    return host == "y.qq.com" or host.endswith(".y.qq.com")


def _default_fetch(url: str, referer: str | None = None, timeout: float = 15) -> tuple[str, str]:
    """返回（最终地址，正文）。"""
    headers = {"User-Agent": _UA}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.geturl(), resp.read().decode("utf-8", errors="replace")
    except OSError as exc:
        raise PlaylistError(f"无法访问 QQ 音乐（网络错误：{exc}）") from None


def playlist_id(url: str, fetch: Callable = _default_fetch) -> str:
    u = url.strip()
    host = (urllib.parse.urlsplit(u).hostname or "").lower()
    if _SHORT_HOST_RE.match(host) and "/u" in urllib.parse.urlsplit(u).path:
        final, _ = fetch(u)  # 分享短链会 302 跳转到详情页
        final_host = (urllib.parse.urlsplit(final).hostname or "").lower()
        if not (final_host == "y.qq.com" or final_host.endswith(".qq.com")):
            raise PlaylistError("短链没有跳转到 QQ 音乐页面")
        u = final
    for pat in _ID_PATTERNS:
        if m := pat.search(u):
            return m.group(1)
    if "songDetail" in u or "/songdetail/" in u.lower():
        raise PlaylistError("这是单曲分享链接，请分享整个歌单，或直接用 bilitune search 搜歌名")
    raise PlaylistError("无法从链接中识别 QQ 音乐歌单编号")


def _clean_name(name: str) -> str:
    """去掉括号里的附注（如“(Live)”“(天空是蔚蓝色)”），只保留主歌名用于搜索。"""
    cleaned = re.sub(r"\s*[\(（\[【][^\)）\]】]*[\)）\]】]", "", name).strip()
    return cleaned or name.strip()


def parse_playlist_json(text: str) -> tuple[str, list[Entry]]:
    try:
        data = json.loads(text)
    except ValueError:
        raise PlaylistError("QQ 音乐返回的内容无法解析") from None
    if data.get("code") not in (0, None):
        raise PlaylistError(f"QQ 音乐返回错误（code {data.get('code')}）")
    cds = data.get("cdlist") or []
    if not cds:
        raise PlaylistError("没有找到这个歌单，可能是私密歌单或已删除")
    cd = cds[0]
    entries: list[Entry] = []
    for s in cd.get("songlist") or []:
        name = (s.get("songname") or s.get("name") or "").strip()
        if not name:
            continue
        singers = [x.get("name", "").strip() for x in s.get("singer") or [] if x.get("name")]
        raw = f"{name} - {'/'.join(singers)}" if singers else name
        query = f"{_clean_name(name)} {_clean_name(singers[0])}" if singers else _clean_name(name)
        dur = s.get("interval")
        entries.append(Entry(raw, query=query, expected_duration=float(dur) if isinstance(dur, (int, float)) and dur > 0 else None))
    name = (cd.get("dissname") or "QQ 音乐歌单").strip()
    return name, entries


def load(url: str, fetch: Callable = _default_fetch) -> tuple[str, str, list[Entry]]:
    """返回（歌单编号，歌单名，条目）。"""
    pid = playlist_id(url, fetch)
    _, body = fetch(_API.format(id=pid), referer="https://y.qq.com/")
    name, entries = parse_playlist_json(body)
    return pid, name, entries
