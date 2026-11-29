"""用户输入解析：把各种写法的 B 站视频链接规范化。纯函数，不联网（短链解析除外）。"""

from __future__ import annotations

import re
import urllib.parse
import urllib.request
from dataclasses import dataclass

_BV_RE = re.compile(r"(?<![0-9A-Za-z])([Bb][Vv][0-9A-Za-z]{10})(?![0-9A-Za-z])")
_AV_RE = re.compile(r"(?<![0-9A-Za-z])av(\d+)(?![0-9A-Za-z])", re.IGNORECASE)
_VIDEO_HOSTS = {"bilibili.com", "www.bilibili.com", "m.bilibili.com"}
SHORT_HOSTS = {"b23.tv", "www.b23.tv", "bili2233.cn"}


def safe_split(url: str) -> urllib.parse.SplitResult | None:
    """urlsplit 遇到全角字符等非法主机名会抛 ValueError；用户输入一律走这里。"""
    try:
        return urllib.parse.urlsplit(url)
    except ValueError:
        return None


def host_of(url: str) -> str:
    parts = safe_split(url if "://" in url else "https://" + url)
    try:
        return (parts.hostname or "").lower() if parts else ""
    except ValueError:
        return ""


class InputError(ValueError):
    """用户输入无法识别。message 为中文，可直接展示。"""


@dataclass(frozen=True)
class VideoRef:
    video_id: str          # BVxxxxxxxxxx 或 av123
    part: int | None = None  # 分 P 序号（从 1 开始）；None 表示未指定

    @property
    def url(self) -> str:
        base = f"https://www.bilibili.com/video/{self.video_id}"
        return f"{base}?p={self.part}" if self.part else base


def _normalize_bv(bv: str) -> str:
    return "BV" + bv[2:]


def _parse_part(query: dict[str, list[str]]) -> int | None:
    vals = query.get("p")
    if not vals:
        return None
    try:
        n = int(vals[-1])
    except ValueError:
        raise InputError(f"分 P 参数无效：p={vals[-1]}") from None
    if n < 1:
        raise InputError(f"分 P 序号必须从 1 开始：p={n}")
    return n


def parse_video(text: str, resolve_short=None) -> VideoRef:
    """解析单个视频输入。

    支持：BV 号、av 号、www/m 站视频链接（去掉 spm_id_from、vd_source 等跟踪参数，保留 ?p=）、
    b23.tv 短链（需联网解析，可注入 resolve_short 便于测试）。
    """
    s = text.strip().strip("<>\"'")
    if not s:
        raise InputError("请输入 B 站视频链接或 BV 号")

    if "://" not in s and not s.lower().startswith(("www.", "m.", "b23.tv", "bilibili.com")):
        if m := _BV_RE.fullmatch(s):
            return VideoRef(_normalize_bv(m.group(1)))
        if m := _AV_RE.fullmatch(s):
            return VideoRef(f"av{int(m.group(1))}")
        raise InputError(f"无法识别的输入：{s}（请粘贴 B 站视频链接或 BV 号）")

    url = s if "://" in s else "https://" + s
    parsed = safe_split(url)
    if parsed is None:
        raise InputError(f"无法识别的链接：{s}")
    host = host_of(url)

    if host in SHORT_HOSTS:
        resolver = resolve_short or resolve_short_url
        return parse_video(resolver(url), resolve_short=_no_more_short)

    if host not in _VIDEO_HOSTS:
        raise InputError(f"不是 B 站视频链接：{host or s}")

    m = re.match(r"/video/([^/?#]+)", parsed.path)
    if not m:
        raise InputError("这个链接不是单个视频页面（应为 bilibili.com/video/BV…）")
    vid = m.group(1)
    part = _parse_part(urllib.parse.parse_qs(parsed.query))
    if bm := _BV_RE.fullmatch(vid):
        return VideoRef(_normalize_bv(bm.group(1)), part)
    if am := _AV_RE.fullmatch(vid):
        return VideoRef(f"av{int(am.group(1))}", part)
    raise InputError(f"无法识别视频号：{vid}")


def _no_more_short(url: str) -> str:
    raise InputError("短链跳转次数过多")


def resolve_short_url(url: str, timeout: float = 10) -> str:
    """跟随 b23.tv 短链的重定向，返回最终地址。只发起一次普通 HEAD/GET 请求。"""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.geturl()
    except OSError as exc:
        raise InputError(f"短链解析失败（网络错误：{exc}）") from None
