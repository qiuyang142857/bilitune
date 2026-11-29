"""使用用户自己的 B 站登录状态。

BiliTune 不接触账号密码，也不复制、不保存 Cookie：每次运行时让 yt-dlp
直接从用户的浏览器（--cookies-from-browser）或用户提供的 cookies.txt 读取。
登录只用于获取该账号本来就有权访问的音质，不做任何绕过。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from bilitune import process
from bilitune.settings import Settings



class LoginState(str, Enum):
    NOT_CONFIGURED = "未设置登录"
    GUEST = "未登录（浏览器里没有有效的 B 站登录）"
    LOGGED_IN = "已登录"
    PREMIUM = "已登录（大会员）"
    ERROR = "读取登录信息失败"


@dataclass(frozen=True)
class LoginStatus:
    state: LoginState
    detail: str = ""  # 已登录时为用户昵称，失败时为原因


def cookie_args(s: Settings) -> list[str]:
    if s.cookies_file:
        return ["--cookies", str(Path(s.cookies_file).expanduser())]
    if s.cookies_browser:
        return ["--cookies-from-browser", s.cookies_browser]
    return []


_COOKIE_ERROR_HINTS = [
    (("operation not permitted", "permission denied") , "macOS 拒绝读取浏览器数据：读取 Safari 需要在“系统设置 → 隐私与安全性 → 完全磁盘访问权限”中允许终端。"),
    (("could not find", "no such file", "not found"), "没找到该浏览器的 Cookie 数据库，请确认浏览器已安装并至少打开过一次。"),
    (("decrypt", "keyring", "keychain", "safe storage"), "无法解密浏览器 Cookie。macOS 弹出“钥匙串”授权时请点“允许”。"),
]


def explain_cookie_error(text: str) -> str:
    low = text.lower()
    for needles, hint in _COOKIE_ERROR_HINTS:
        if any(n in low for n in needles):
            return hint
    return ""


def nav_command(s: Settings) -> list[str]:
    import sys
    if s.cookies_file:
        return [sys.executable, "-m", "bilitune._navcheck", "file", str(Path(s.cookies_file).expanduser())]
    return [sys.executable, "-m", "bilitune._navcheck", "browser", str(s.cookies_browser)]


def interpret_nav(stdout: str) -> LoginStatus:
    """解析 _navcheck 的 JSON 输出。"""
    try:
        data = json.loads(stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return LoginStatus(LoginState.ERROR, "登录检测输出无法解析")
    if "error" in data:
        return LoginStatus(LoginState.ERROR, explain_cookie_error(data["error"]) or data["error"])
    if not data.get("isLogin"):
        return LoginStatus(LoginState.GUEST)
    name = data.get("uname") or ""
    if data.get("vipStatus") == 1:
        return LoginStatus(LoginState.PREMIUM, name)
    return LoginStatus(LoginState.LOGGED_IN, name)


def check_login(s: Settings, timeout: float = 120) -> LoginStatus:
    if not s.login_configured:
        return LoginStatus(LoginState.NOT_CONFIGURED, "运行 bilitune login chrome（或 edge / safari）进行设置")
    if s.cookies_file and not Path(s.cookies_file).expanduser().is_file():
        return LoginStatus(LoginState.ERROR, f"找不到 Cookie 文件：{s.cookies_file}")
    res = process.run(nav_command(s), timeout=timeout)
    if res.error:
        return LoginStatus(LoginState.ERROR, res.error)
    return interpret_nav(res.stdout)
