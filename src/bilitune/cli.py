"""命令行入口（Typer）。"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn

from bilitune import __version__, auth, downloader, environment, paths, settings
from bilitune.inputs import InputError, parse_video

app = typer.Typer(
    name="bilitune",
    help="BiliTune：从你有权下载的 B 站视频中提取音频。",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
)
console = Console()


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"BiliTune {__version__}")
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[bool, typer.Option("--version", "-V", help="显示版本号", callback=_version_callback, is_eager=True)] = False,
) -> None:
    pass


@app.command(help="检查运行环境：Python、yt-dlp、FFmpeg、FFprobe 和目录权限。")
def doctor(
    output: Annotated[Path | None, typer.Option("--output", "-o", help="要检查的下载目录")] = None,
) -> None:
    download_dir = (output or paths.default_download_dir()).expanduser()
    results = environment.run_all_checks(download_dir, paths.data_dir())

    table = Table(title="BiliTune 环境检查", show_lines=False)
    table.add_column("项目")
    table.add_column("状态")
    table.add_column("版本")
    table.add_column("位置 / 说明", overflow="fold")
    for r in results:
        status = "[green]正常[/green]" if r.ok else ("[red]缺失[/red]" if r.required else "[yellow]可选[/yellow]")
        info = r.path or ""
        if r.detail:
            info = f"{info}\n{r.detail}" if info else r.detail
        table.add_row(r.name, status, r.version or "-", info)
    console.print(table)

    failed = [r for r in results if r.required and not r.ok]
    if failed:
        console.print(f"[red]有 {len(failed)} 项未通过，请按说明处理后重新运行 bilitune doctor。[/red]")
        raise typer.Exit(code=1)
    console.print("[green]环境正常，可以开始使用。[/green]")


OutputOpt = Annotated[Path | None, typer.Option("--output", "-o", help="保存到哪个文件夹（默认 ~/Music/BiliTune）")]
FormatOpt = Annotated[str, typer.Option("--format", "-f", help="mp3（默认，重新编码）或 m4a（保留 B 站原始 AAC，不重新编码）")]
GuestOpt = Annotated[bool, typer.Option("--guest", help="本次不使用登录信息")]


def _prepare(output: Path | None, audio_format: str, guest: bool) -> tuple[Path, list[str]]:
    if audio_format not in downloader.AUDIO_FORMATS:
        console.print(f"[red]不支持的格式：{audio_format}（可选：{'、'.join(downloader.AUDIO_FORMATS)}）[/red]")
        raise typer.Exit(code=2)
    out_dir = (output or paths.default_download_dir()).expanduser()
    conf = settings.load()
    login_args = [] if guest else auth.cookie_args(conf)
    if login_args:
        console.print(f"[dim]使用登录信息：{conf.cookies_browser or conf.cookies_file}[/dim]")
    else:
        console.print("[dim]未登录模式。运行 bilitune login chrome 可使用你的账号音质。[/dim]")
    return out_dir, login_args


def _download_one(ref, out_dir: Path, audio_format: str, login_args: list[str]) -> bool:
    with Progress(
        TextColumn("{task.description}"), BarColumn(), TaskProgressColumn(), TextColumn("{task.fields[extra]}"),
        console=console, transient=True,
    ) as bar:
        task = bar.add_task("准备中", total=100, extra="")

        def on_progress(p: downloader.Progress) -> None:
            extra = " ".join(x for x in (p.speed, f"剩余 {p.eta}" if p.eta else "") if x)
            bar.update(task, description=p.stage, completed=p.percent or 0, extra=extra)

        result = downloader.download(ref, out_dir, audio_format, on_progress=on_progress, extra_args=login_args)

    if result.ok:
        note = "（已存在，跳过）" if result.skipped else ""
        for f in result.files:
            console.print(f"[green]✓[/green] {f.name}{note}")
        return True
    console.print(f"[red]✗ {result.failure.value if result.failure else '失败'}[/red]：{result.hint}")
    if result.message:
        console.print(f"  [dim]{result.message}[/dim]")
    for f in result.files:
        console.print(f"  [yellow]已完成的部分：{f.name}[/yellow]")
    return False


@app.command(help="下载一个或多个视频的音频，例如：bilitune get BV1X24y1A7MU")
def get(
    links: Annotated[list[str], typer.Argument(help="B 站视频链接、BV 号或 b23.tv 短链，可写多个")],
    output: OutputOpt = None,
    audio_format: FormatOpt = "mp3",
    guest: GuestOpt = False,
) -> None:
    out_dir, login_args = _prepare(output, audio_format, guest)
    refs = []
    failed = 0
    for text in links:
        try:
            refs.append(parse_video(text))
        except InputError as exc:
            console.print(f"[red]✗ {exc}[/red]")
            failed += 1
    for i, ref in enumerate(refs, 1):
        console.print(f"[bold]({i}/{len(refs)})[/bold] {ref.url}")
        if not _download_one(ref, out_dir, audio_format, login_args):
            failed += 1
    console.print(f"保存位置：{out_dir}")
    if failed:
        raise typer.Exit(code=1)


def _fmt_duration(d: float | None) -> str:
    if d is None:
        return "?"
    d = int(d)
    return f"{d // 60}:{d % 60:02d}" if d < 3600 else f"{d // 3600}:{d % 3600 // 60:02d}:{d % 60:02d}"


def _fmt_views(v: int | None) -> str:
    if v is None:
        return "?"
    return f"{v / 10000:.1f}万" if v >= 10000 else str(v)


def _print_candidates(ranked, limit: int | None = None) -> None:
    table = Table(show_lines=False)
    for col in ("#", "标题", "UP 主", "时长", "播放", "得分"):
        table.add_column(col, overflow="fold")
    for i, r in enumerate(ranked[:limit] if limit else ranked, 1):
        c = r.candidate
        title = c.title + (f"\n[dim]{'；'.join(r.reasons)}[/dim]" if r.reasons else "")
        table.add_row(str(i), title, c.uploader, _fmt_duration(c.duration), _fmt_views(c.view_count), f"{r.score:.0f}")
    console.print(table)


@app.command(help="按歌名搜索并自动下载最匹配的音源，例如：bilitune search \"天若有情 A-Lin\"")
def search(
    query: Annotated[list[str], typer.Argument(help="歌名，建议加上歌手，例如：天若有情 A-Lin")],
    pick: Annotated[bool, typer.Option("--pick", "-p", help="列出候选，由我自己选择")] = False,
    list_only: Annotated[bool, typer.Option("--list", "-l", help="只显示候选，不下载")] = False,
    limit: Annotated[int, typer.Option("--limit", "-n", min=1, max=20, help="候选数量")] = 5,
    output: OutputOpt = None,
    audio_format: FormatOpt = "mp3",
    guest: GuestOpt = False,
) -> None:
    from bilitune import search as search_mod

    q = " ".join(query)
    out_dir, login_args = _prepare(output, audio_format, guest)
    with console.status(f"正在 B 站搜索“{q}”…"):
        res = search_mod.search(q, limit=limit, extra_args=login_args)
    if res.failure:
        hint = "B 站暂时限制了搜索请求，请过几分钟再试。" if res.failure is downloader.FailureKind.RATE_LIMITED else ""
        console.print(f"[red]✗ 搜索失败：{res.failure.value}[/red] {hint}")
        if res.message:
            console.print(f"  [dim]{res.message}[/dim]")
        raise typer.Exit(code=1)
    if not res.ranked:
        console.print("[yellow]没有找到结果，换个关键词试试。[/yellow]")
        raise typer.Exit(code=1)

    if list_only:
        _print_candidates(res.ranked)
        return
    if pick:
        _print_candidates(res.ranked)
        n = typer.prompt(f"选择要下载的序号（1-{len(res.ranked)}，0 取消）", type=int, default=1)
        if not 1 <= n <= len(res.ranked):
            console.print("已取消。")
            raise typer.Exit()
        chosen = res.ranked[n - 1]
    else:
        if not res.confident:
            console.print("[yellow]没有足够匹配的结果，未自动下载。可以加上歌手名重新搜索，或用 --pick 自己选：[/yellow]")
            _print_candidates(res.ranked)
            raise typer.Exit(code=1)
        chosen = res.best
        c = chosen.candidate
        console.print(f"自动选择：[bold]{c.title}[/bold]  [dim]{c.uploader} · {_fmt_duration(c.duration)} · {_fmt_views(c.view_count)} 播放[/dim]")
        others = [r for r in res.ranked[1:3] if r.score >= search_mod.MIN_CONFIDENT_SCORE]
        if others:
            console.print("[dim]选错了？用 --pick 自己选。其他候选：" + "；".join(r.candidate.title[:30] for r in others) + "[/dim]")

    ok = _download_one(chosen.candidate.ref, out_dir, audio_format, login_args)
    console.print(f"保存位置：{out_dir}")
    if not ok:
        raise typer.Exit(code=1)


@app.command(help="使用你在浏览器中的 B 站登录状态（不需要输入密码）。例如：bilitune login chrome")
def login(
    browser: Annotated[str | None, typer.Argument(help=f"浏览器：{'、'.join(settings.SUPPORTED_BROWSERS)}")] = None,
    cookies: Annotated[Path | None, typer.Option("--cookies", help="改用 Netscape 格式的 cookies.txt 文件")] = None,
    status: Annotated[bool, typer.Option("--status", help="只查看当前登录状态")] = False,
    logout: Annotated[bool, typer.Option("--logout", help="不再使用登录信息")] = False,
) -> None:
    conf = settings.load()
    if logout:
        settings.save(settings.Settings())
        console.print("已取消登录设置。BiliTune 从未保存你的 Cookie，浏览器里的登录不受影响。")
        return
    if browser or cookies:
        if browser and browser.lower() not in settings.SUPPORTED_BROWSERS:
            console.print(f"[red]不支持的浏览器：{browser}（可选：{'、'.join(settings.SUPPORTED_BROWSERS)}）[/red]")
            raise typer.Exit(code=2)
        conf = settings.Settings(
            cookies_browser=browser.lower() if browser and not cookies else None,
            cookies_file=str(cookies.expanduser().resolve()) if cookies else None,
        )
    elif not status and not conf.login_configured:
        console.print("请指定浏览器，例如：[bold]bilitune login chrome[/bold]")
        console.print("先在该浏览器打开 bilibili.com 并登录你的账号。")
        raise typer.Exit(code=2)

    console.print("正在检测登录状态（macOS 可能弹出钥匙串授权，请点“允许”）…")
    st = auth.check_login(conf)
    color = {"PREMIUM": "green", "LOGGED_IN": "green", "GUEST": "yellow"}.get(st.state.name, "red")
    ok_states = (auth.LoginState.LOGGED_IN, auth.LoginState.PREMIUM)
    if st.state in ok_states:
        console.print(f"[{color}]{st.state.value}[/{color}]：{st.detail}")
        if st.state is auth.LoginState.LOGGED_IN:
            console.print("  [dim]非大会员账号：可用音质与未登录接近；Hi-res / 杜比音轨需要大会员。[/dim]")
    else:
        console.print(f"[{color}]{st.state.value}[/{color}]")
        if st.detail:
            console.print(f"  {st.detail}")
    if (browser or cookies) and st.state in (auth.LoginState.LOGGED_IN, auth.LoginState.PREMIUM):
        settings.save(conf)
        console.print("已保存设置：以后 bilitune get 会自动使用这个登录。（只记住浏览器名称，不保存 Cookie）")
    elif browser or cookies:
        console.print("[yellow]未保存设置。请先在浏览器登录 bilibili.com 后重试。[/yellow]")
        raise typer.Exit(code=1)
    elif st.state not in (auth.LoginState.LOGGED_IN, auth.LoginState.PREMIUM):
        raise typer.Exit(code=1)


def main() -> None:
    app()
