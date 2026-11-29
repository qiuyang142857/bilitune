"""在独立子进程中查询 B 站登录状态（由 auth.check_login 调用）。

yt-dlp 命令行没有“查询账号状态”的功能，因此这里使用 yt-dlp 的 Python API
加载用户浏览器 Cookie，请求 https://api.bilibili.com/x/web-interface/nav。
只输出 isLogin / vipStatus / vipType / uname，从不输出 Cookie 内容。

用法：python -m bilitune._navcheck browser <名称>  |  python -m bilitune._navcheck file <路径>
"""

from __future__ import annotations

import json
import sys

NAV_URL = "https://api.bilibili.com/x/web-interface/nav"


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("browser", "file"):
        print(json.dumps({"error": "用法错误"}))
        return 2
    import yt_dlp
    from yt_dlp.networking import Request

    opts: dict = {"quiet": True, "no_warnings": True, "noprogress": True}
    if argv[0] == "browser":
        opts["cookiesfrombrowser"] = (argv[1], None, None, None)
    else:
        opts["cookiefile"] = argv[1]
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            with ydl.urlopen(Request(NAV_URL, headers={"Referer": "https://www.bilibili.com/"})) as resp:
                data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # 统一转成 JSON 错误，由父进程解释
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    d = data.get("data") or {}
    print(json.dumps({
        "isLogin": bool(d.get("isLogin")),
        "vipStatus": d.get("vipStatus") or 0,
        "vipType": d.get("vipType") or 0,
        "uname": d.get("uname") or "",
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
