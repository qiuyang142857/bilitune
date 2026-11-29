"""中文交互界面：一个输入框，粘贴什么都行。

  B 站视频链接 / BV 号（可多个，空格分隔） → 直接下载
  QQ 音乐歌单、B 站收藏夹链接、拖入的 .txt/.csv 文件 → 歌单批量下载
  其他文字 → 当作歌名搜索并自动下载最匹配的
  ? → 菜单（下载位置、格式、登录、历史、环境检查）
"""

from __future__ import annotations

import dataclasses
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import typer

from bilitune import downloader, environment, paths, playlist as pl, settings, sources
from bilitune.inputs import SHORT_HOSTS, InputError, host_of, parse_video

PLAYLIST_SUFFIXES = (".txt", ".csv", ".tsv")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".heic", ".bmp", ".gif", ".tif", ".tiff", ".webp")


@dataclass(frozen=True)
class Action:
    kind: str            # "videos" | "playlist" | "image" | "lines" | "search" | "pick" | "menu" | "quit" | "empty"
    value: object = None


def _as_path(text: str, suffixes: tuple[str, ...] = PLAYLIST_SUFFIXES) -> Path | None:
    """识别拖入终端的文件路径：可能带引号，或用反斜杠转义空格（macOS 终端）。"""
    t = text.strip()
    candidates = [t]
    try:
        parts = shlex.split(t)
        if len(parts) == 1:
            candidates.append(parts[0])
    except ValueError:
        pass
    candidates.append(t.strip("'\""))
    for c in candidates:
        if not c:
            continue
        p = Path(c).expanduser()
        if p.suffix.lower() in suffixes and p.is_file():
            return p
    return None


def _no_network(url: str) -> str:
    raise InputError("分类时不解析短链")


def _is_video(text: str) -> bool:
    """只判断格式，不联网（b23.tv 短链在真正下载时才解析）。"""
    t = text.strip()
    if host_of(t) in SHORT_HOSTS:
        return True
    try:
        parse_video(t, resolve_short=_no_network)
        return True
    except InputError:
        return False


def classify(text: str) -> Action:
    t = text.strip()
    if not t:
        return Action("empty")
    if t in ("?", "？", "菜单", "menu", "m"):
        return Action("menu")
    if t.lower() in ("q", "quit", "exit", "退出", "0"):
        return Action("quit")
    if pl.is_favlist(t):
        return Action("playlist", t)
    if url := sources.extract(t):  # QQ 音乐 / 网易云音乐链接或 App 分享文字
        return Action("playlist", url)
    if path := _as_path(t):
        return Action("playlist", str(path))
    if path := _as_path(t, IMAGE_SUFFIXES):  # 拖入的歌单截图
        return Action("image", str(path))
    # 一个或多个视频（空格/逗号分隔）
    pieces = [p for p in re.split(r"[\s,，]+", t) if p]
    if pieces and all(_is_video(p) for p in pieces):
        return Action("videos", pieces)
    # 多行文字（从任意音乐 App 复制的歌名列表）：当作歌单
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    if len(lines) >= 2:
        return Action("lines", t)
    # 一段文字里夹着链接（例如 B 站 App “分享”复制出来的“【标题】 https://b23.tv/xxx”）
    if m := re.search(r"https?://\S+", t):
        url = m.group(0)
        if pl.is_favlist(url):
            return Action("playlist", url)
        if _is_video(url):
            return Action("videos", [url])
    # 看起来是歌单文件路径但找不到：交给歌单流程报“找不到文件”，而不是拿去搜索
    if t.strip("'\"").lower().endswith(PLAYLIST_SUFFIXES) and ("/" in t or "\\" in t):
        return Action("playlist", t.strip("'\""))
    # 歌名后加 ? → 自己选版本
    if len(t) > 1 and t[-1] in "?？":
        return Action("pick", t[:-1].strip())
    return Action("search", t)


def _call(fn: Callable, *args, **kwargs) -> None:
    """调用 CLI 子命令函数；吞掉它们的 typer.Exit，回到输入框。"""
    try:
        fn(*args, **kwargs)
    except typer.Exit:
        pass
    except KeyboardInterrupt:
        from bilitune.cli import console

        console.print("\n[yellow]已取消。[/yellow]")


def _header(console) -> None:
    conf = settings.load()
    out = conf.download_dir or str(paths.default_download_dir())
    fmt = (conf.audio_format or "mp3").upper()
    login = f"登录：{conf.cookies_browser or conf.cookies_file}" if conf.login_configured else "未登录"
    console.print(f"[dim]保存到 {out} · {fmt} · {login}[/dim]")


def _menu(console, input_fn) -> None:
    from bilitune import cli

    while True:
        console.print(
            "\n[bold]菜单[/bold]\n"
            "  1. 更改下载位置\n"
            "  2. 切换格式（MP3 / M4A 原始音频）\n"
            "  3. 用浏览器登录 B 站\n"
            "  4. 查看歌单历史\n"
            "  5. 检查运行环境\n"
            "  6. 使用说明\n"
            "  回车 返回"
        )
        choice = input_fn("选择 > ").strip()
        conf = settings.load()
        if choice == "1":
            raw = input_fn("新的下载文件夹（可把文件夹拖进来，回车取消）> ").strip()
            if raw:
                try:
                    target = Path(shlex.split(raw)[0] if raw[0] in "'\"" or "\\ " in raw else raw).expanduser()
                except ValueError:
                    target = Path(raw.strip("'\"")).expanduser()
                check = environment.check_writable_dir("下载目录", target)
                if check.ok:
                    settings.save(dataclasses.replace(conf, download_dir=str(target.resolve())))
                    console.print(f"[green]已设置：{target.resolve()}[/green]")
                else:
                    console.print(f"[red]{check.detail}[/red]")
        elif choice == "2":
            new = "m4a" if (conf.audio_format or "mp3") == "mp3" else "mp3"
            settings.save(dataclasses.replace(conf, audio_format=new))
            note = "保留 B 站原始 AAC，不重新编码" if new == "m4a" else "兼容性最好"
            console.print(f"[green]已切换为 {new.upper()}（{note}）[/green]")
        elif choice == "3":
            b = input_fn("浏览器（chrome / edge / safari / firefox，回车取消）> ").strip().lower()
            if b:
                _call(cli.login, browser=b, cookies=None, status=False, logout=False)
        elif choice == "4":
            _call(cli.history)
        elif choice == "5":
            _call(cli.doctor, output=None)
        elif choice == "6":
            console.print(HELP_TEXT)
        else:
            return


HELP_TEXT = """
[bold]可以直接粘贴：[/bold]
  • B 站视频链接或 BV 号（多个用空格隔开）—— 直接下载
  • 一首歌的名字，例如 “天若有情 A-Lin” —— 自动找最匹配的版本下载
  • 歌名后面加 ?，例如 “天若有情 A-Lin?” —— 列出候选，自己选
  • QQ 音乐 / 网易云音乐歌单分享链接（或 App 复制的分享文字）、B 站公开收藏夹链接 —— 批量下载
  • 歌单文件：把 .txt / .csv 文件拖进这个窗口，然后回车
  • 歌单截图：把截图文件拖进这个窗口，会识别出歌名（系统自带识别，不联网）
[bold]歌单选择时：[/bold] 回车=推荐  数字=换一个  s=跳过  a=剩下自动  q=退出
[bold]中途退出：[/bold] 再次导入同一个歌单会从上次的位置继续。
"""


def _ocr_then_download(console, image: Path, input_fn) -> None:
    from bilitune import cli
    from bilitune import ocr as ocr_mod

    with console.status("正在识别截图…"):
        res = ocr_mod.recognize(image)
    if not res.ok:
        console.print(f"[red]✗ {res.error}[/red]")
        return
    console.print(f"识别出 [bold]{len(res.lines)}[/bold] 首（{res.engine}）：")
    for i, line in enumerate(res.lines, 1):
        console.print(f"  {i:>2}. {line}")
    saved = cli.save_ocr_lines(image, res.lines)
    console.print(f"[dim]有错字的话，可以修改这个文件后把它拖进来：{saved}[/dim]")
    ans = input_fn("现在开始下载这些歌吗？[Y/n] ").strip().lower()
    if ans in ("", "y", "yes", "是", "好"):
        _call(cli.playlist, source=str(saved), auto=False, retry=False, show=3, output=None, audio_format=None, guest=False)


def main_loop(input_fn: Callable[[str], str] = input) -> None:
    from bilitune import cli

    console = cli.console
    console.print("[bold]BiliTune[/bold] · 从你有权下载的 B 站视频中保存音乐")
    missing = [r for r in (environment.check_ff_tool("ffmpeg"), environment.check_ff_tool("ffprobe")) if not r.ok]
    if missing:
        for r in missing:
            console.print(f"[red]✗ {r.detail}[/red]")
        console.print("[yellow]安装完成后重新打开 BiliTune。[/yellow]")
    _header(console)
    console.print("[dim]粘贴链接、拖入歌单文件或输入歌名后回车。输入 ? 打开菜单，q 退出。[/dim]")

    while True:
        try:
            text = input_fn("\n> ")
        except (EOFError, KeyboardInterrupt):
            console.print("\n再见！")
            return
        act = classify(text)
        if act.kind == "empty":
            continue
        if act.kind == "quit":
            console.print("再见！")
            return
        if act.kind == "menu":
            try:
                _menu(console, input_fn)
            except (EOFError, KeyboardInterrupt):
                pass
            _header(console)
            continue
        if act.kind == "videos":
            _call(cli.get, links=act.value, output=None, audio_format=None, guest=False)
        elif act.kind == "playlist":
            _call(cli.playlist, source=act.value, auto=False, retry=False, show=3, output=None, audio_format=None, guest=False)
        elif act.kind == "image":
            _ocr_then_download(console, Path(act.value), input_fn)
        elif act.kind == "lines":
            console.print("[yellow]终端里一次只能输入一行。多首歌请存成 .txt 文件拖进来，或使用网页界面（bilitune web）直接粘贴。[/yellow]")
        elif act.kind in ("search", "pick"):
            _call(cli.search, query=[act.value], pick=act.kind == "pick", list_only=False, limit=5, output=None, audio_format=None, guest=False)
