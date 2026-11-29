"""最小的 HTTP GET（标准库）。只用于读取公开歌单信息，不用于下载音频。"""

from __future__ import annotations

import urllib.request

from bilitune.playlist import PlaylistError

UA = "Mozilla/5.0"


def fetch(url: str, referer: str | None = None, timeout: float = 15) -> tuple[str, str]:
    """返回（跟随重定向后的最终地址，正文）。网络错误转换为中文 PlaylistError。"""
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.geturl(), resp.read().decode("utf-8", errors="replace")
    except OSError as exc:
        raise PlaylistError(f"无法访问歌单页面（网络错误：{exc}）") from None
