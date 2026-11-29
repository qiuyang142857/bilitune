"""命令行入口（Typer）。"""

from __future__ import annotations

import dataclasses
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
    no_args_is_help=False,
    add_completion=False,
    rich_markup_mode="rich",
)
console = Console()


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"BiliTune {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    version: Annotated[bool, typer.Option("--version", "-V", help="显示版本号", callback=_version_callback, is_eager=True)] = False,
) -> None:
    """不带子命令运行时进入中文交互界面。"""
    if ctx.invoked_subcommand is None:
        from bilitune import interactive

        interactive.main_loop()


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
FormatOpt = Annotated[str | None, typer.Option("--format", "-f", help="mp3（默认，重新编码）或 m4a（保留 B 站原始 AAC，不重新编码）")]
GuestOpt = Annotated[bool, typer.Option("--guest", help="本次不使用登录信息")]


def _prepare(output: Path | None, audio_format: str | None, guest: bool) -> tuple[Path, list[str], str]:
    conf = settings.load()
    audio_format = audio_format or conf.audio_format or "mp3"
    if audio_format not in downloader.AUDIO_FORMATS:
        console.print(f"[red]不支持的格式：{audio_format}（可选：{'、'.join(downloader.AUDIO_FORMATS)}）[/red]")
        raise typer.Exit(code=2)
    out_dir = (output or (Path(conf.download_dir) if conf.download_dir else paths.default_download_dir())).expanduser()
    login_args = [] if guest else auth.cookie_args(conf)
    if login_args:
        console.print(f"[dim]使用登录信息：{conf.cookies_browser or conf.cookies_file}[/dim]")
    else:
        console.print("[dim]未登录模式。运行 bilitune login chrome 可使用你的账号音质。[/dim]")
    return out_dir, login_args, audio_format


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
    audio_format: FormatOpt = None,
    guest: GuestOpt = False,
) -> None:
    out_dir, login_args, audio_format = _prepare(output, audio_format, guest)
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
    audio_format: FormatOpt = None,
    guest: GuestOpt = False,
) -> None:
    from bilitune import search as search_mod

    q = " ".join(query)
    out_dir, login_args, audio_format = _prepare(output, audio_format, guest)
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
            console.print("[dim]选错了？在歌名后加 ? 可以自己选（命令行用 --pick）。其他候选：" + "；".join(r.candidate.title[:30] for r in others) + "[/dim]")

    ok = _download_one(chosen.candidate.ref, out_dir, audio_format, login_args)
    console.print(f"保存位置：{out_dir}")
    if not ok:
        raise typer.Exit(code=1)


def _status_line(runner) -> str:
    items = runner.items()
    done = sum(i.state == "done" for i in items)
    failed = sum(i.state == "failed" for i in items)
    queued = runner.pending_downloads
    parts = [f"已完成 {done}/{len(items)}"]
    if queued:
        parts.append(f"下载队列 {queued}")
    if failed:
        parts.append(f"失败 {failed}")
    return " · ".join(parts)


def _flush_events(runner) -> None:
    import queue as _q

    while True:
        try:
            ev = runner.events.get_nowait()
        except _q.Empty:
            return
        if ev.kind == "done":
            console.print(f"  [green]✓ 下载完成[/green] [dim]{ev.text}[/dim]")
        else:
            console.print(f"  [red]✗ 下载失败[/red] [dim]{ev.text}[/dim]")


def run_choices(runner, auto: bool, show: int, input_fn=input) -> bool:
    """前台选择循环。返回 False 表示用户中途退出。"""
    todo = runner.needs_choice()
    total = len(todo)
    for n, item in enumerate(todo, 1):
        runner.set_cursor(item.position)
        _flush_events(runner)
        res = runner.result_for(item.position, timeout=0)
        if res is None:
            with console.status(f"正在搜索“{item.raw}”…") as st:
                while res is None:
                    res = runner.result_for(item.position, timeout=0.5)
                    wait = runner.rate_limited_wait
                    st.update(f"B 站暂时限制了搜索，等待 {wait:.0f} 秒后重试“{item.raw}”…" if wait else f"正在搜索“{item.raw}”…")
        _flush_events(runner)
        head = f"[bold]({n}/{total})[/bold] {item.raw}"
        if res.failure or not res.ranked:
            reason = res.failure.value if res.failure else "没有找到结果"
            console.print(f"{head}  [red]✗ 搜索失败：{reason}[/red]")
            runner.fail(item, f"搜索失败：{reason}" + (f"（{res.message}）" if res.message else ""))
            continue
        best = res.best.candidate
        if auto and res.confident:
            console.print(f"{head}  [green]→[/green] {best.title}  [dim]{_fmt_duration(best.duration)}[/dim]")
            runner.choose(item, best)
            continue

        console.print(f"\n{head}   [dim]{_status_line(runner)}[/dim]")
        shown = res.ranked[:show]
        for i, r in enumerate(shown, 1):
            c = r.candidate
            mark = "[green]★[/green]" if i == 1 and res.confident else " "
            note = f"  [yellow]{'；'.join(r.reasons[:2])}[/yellow]" if r.reasons else ""
            console.print(f"  {mark}{i}. {c.title}  [dim]{c.uploader} · {_fmt_duration(c.duration)} · {_fmt_views(c.view_count)}[/dim]{note}")
        if not res.confident:
            console.print("  [yellow]没有很确定的匹配，请确认[/yellow]")
        while True:
            try:
                ans = input_fn(f"  回车=1  1-{len(shown)}=选择  s=跳过  a=之后自动  q=退出 > ").strip().lower()
            except EOFError:
                ans = "q"
            if ans in ("", "1") or (ans.isdigit() and 1 <= int(ans) <= len(shown)):
                chosen = shown[int(ans or 1) - 1].candidate
                runner.choose(item, chosen)
                break
            if ans == "s":
                runner.skip(item, "用户跳过")
                break
            if ans == "a":
                auto = True
                runner.choose(item, shown[0].candidate)
                console.print("  [dim]已切换为自动模式：之后只有不确定的歌才会询问。[/dim]")
                break
            if ans == "q":
                return False
            console.print("  [dim]请输入回车、数字、s、a 或 q[/dim]")
    return True


@app.command(help="批量下载歌单：TXT / CSV 文件、公开收藏夹、QQ 音乐或网易云音乐歌单链接。只需选版本，搜索和下载在后台进行。")
def playlist(
    source: Annotated[str, typer.Argument(help="歌单文件路径、B 站公开收藏夹链接，或 QQ 音乐 / 网易云音乐歌单分享链接")],
    auto: Annotated[bool, typer.Option("--auto", help="匹配度高的歌自动选择，只询问不确定的")] = False,
    retry: Annotated[bool, typer.Option("--retry", help="重新处理上次失败或跳过的歌")] = False,
    show: Annotated[int, typer.Option("--show", min=1, max=10, help="每首显示几个候选")] = 3,
    output: OutputOpt = None,
    audio_format: FormatOpt = None,
    guest: GuestOpt = False,
) -> None:
    from bilitune import batch, playlist as pl, sources
    from bilitune.store import Store

    out_dir, login_args, audio_format = _prepare(output, audio_format, guest)
    try:
        if pl.is_favlist(source):
            with console.status("正在读取收藏夹…"):
                name, entries = pl.load_favlist(source, login_args)
            key = source.strip()
        elif src := sources.match(source):
            with console.status(f"正在读取{src.label}歌单…"):
                key, name, entries, _ = sources.load(source)
            console.print(f"[dim]已从{src.label}读取歌名和歌手，将在 B 站搜索对应音源。[/dim]")
        else:
            path = Path(source).expanduser()
            if not path.is_file():
                console.print(f"[red]找不到歌单文件：{path}[/red]")
                raise typer.Exit(code=2)
            entries = pl.load_file(path)
            name, key = path.stem, str(path.resolve())
    except pl.PlaylistError as exc:
        console.print(f"[red]✗ {exc}[/red]")
        raise typer.Exit(code=1)
    if not entries:
        console.print("[yellow]歌单是空的。[/yellow]")
        raise typer.Exit(code=1)

    store = Store()
    pid = store.open_playlist(key, name, [e.raw for e in entries])
    if retry:
        store.reset_failed(pid)
    runner = batch.BatchRunner(store, pid, entries, out_dir, audio_format, login_args)
    before = runner.items()
    done_before = sum(i.state == "done" for i in before)
    console.print(f"歌单“{name}”：共 {len(entries)} 首" + (f"，上次已完成 {done_before} 首" if done_before else ""))

    runner.start()
    try:
        finished = run_choices(runner, auto, show)
        if not finished:
            console.print("已停止选择，等待已选好的歌下载完成…（再按 Ctrl+C 立即退出）")
        if runner.pending_downloads:
            with console.status("") as st:
                def tick():
                    _flush_events(runner)
                    cur = runner.downloading
                    st.update(f"后台下载中 · {_status_line(runner)}" + (f" · {cur[:30]}" if cur else ""))
                runner.finish(on_tick=tick)
        else:
            runner.finish()
        _flush_events(runner)
    except KeyboardInterrupt:
        runner.abort()
        console.print("\n[yellow]已中断。进度已保存，重新运行同一命令即可继续。[/yellow]")
        raise typer.Exit(code=130)

    items = runner.items()
    counts = {k: sum(i.state == k for i in items) for k in ("done", "failed", "skipped", "pending", "chosen")}
    console.print(
        f"\n[bold]完成[/bold]：成功 {counts['done']} · 失败 {counts['failed']} · 跳过 {counts['skipped']}"
        + (f" · 未处理 {counts['pending'] + counts['chosen']}" if counts['pending'] + counts['chosen'] else "")
    )
    for i in items:
        if i.state == "failed":
            console.print(f"  [red]✗[/red] {i.raw}  [dim]{i.error or ''}[/dim]")
    if counts["pending"] + counts["chosen"]:
        console.print(f"  [dim]继续未处理的歌：重新运行 bilitune playlist {source!r}[/dim]")
    if counts["failed"] or counts["skipped"]:
        console.print(f"  [dim]重试失败和跳过的歌：bilitune playlist {source!r} --retry[/dim]")
    console.print(f"保存位置：{out_dir}")
    store.close()
    if counts["failed"]:
        raise typer.Exit(code=1)


@app.command(help="打开网页界面（在浏览器里操作，不需要命令）")
def web(
    port: Annotated[int | None, typer.Option("--port", help="端口（默认 8765 起自动选择）")] = None,
    no_browser: Annotated[bool, typer.Option("--no-browser", help="不自动打开浏览器")] = False,
) -> None:
    from bilitune import webapp

    try:
        webapp.serve(port, open_browser=not no_browser, echo=console.print)
    except OSError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)


def save_ocr_lines(image: Path, lines: list[str]) -> Path:
    """把识别结果存成歌单 TXT（数据目录/ocr/），用户可以先修改再下载；同一张图得到同一个文件，便于续传。"""
    import hashlib

    digest = hashlib.sha1("\n".join(lines).encode("utf-8")).hexdigest()[:8]
    target = paths.data_dir() / "ocr" / f"{image.stem}-{digest}.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# 从截图识别（可修改后重新导入）：" + image.name + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return target


@app.command(help="从歌单截图里识别歌名（系统自带文字识别，不联网），例如：bilitune ocr 截图.png")
def ocr(
    image: Annotated[Path, typer.Argument(help="截图文件（PNG / JPG 等）")],
    download: Annotated[bool, typer.Option("--download", "-d", help="识别后直接按歌单下载")] = False,
    auto: Annotated[bool, typer.Option("--auto", help="和 --download 一起用：有把握的自动选")] = False,
    show_raw: Annotated[bool, typer.Option("--raw", help="同时显示识别出的原始文字")] = False,
) -> None:
    from bilitune import ocr as ocr_mod

    image = image.expanduser()
    with console.status("正在识别截图…"):
        res = ocr_mod.recognize(image)
    if show_raw and res.boxes:
        console.print("[dim]原始文字（y / x / 字高）：[/dim]")
        for b in sorted(res.boxes, key=lambda b: (round(b.y, 3), b.x)):
            console.print(f"  {b.y:.3f} {b.x:.3f} h={b.h:.3f}  {b.text}", style="dim", markup=False, highlight=False)
    if not res.ok:
        console.print(f"[red]✗ {res.error}[/red]")
        raise typer.Exit(code=1)
    console.print(f"识别出 [bold]{len(res.lines)}[/bold] 首（{res.engine}）：")
    for i, line in enumerate(res.lines, 1):
        console.print(f"  {i:>2}. {line}")
    saved = save_ocr_lines(image, res.lines)
    console.print(f"[dim]已保存为歌单文件，可修改错字后再导入：{saved}[/dim]")
    if download:
        playlist(source=str(saved), auto=auto, retry=False, show=3, output=None, audio_format=None, guest=False)


@app.command(help="查看歌单下载历史")
def history() -> None:
    from bilitune.store import Store

    import datetime as _dt

    rows = Store().history()
    if not rows:
        console.print("还没有歌单记录。")
        return
    table = Table()
    for col in ("歌单", "完成", "失败", "跳过", "最近", "来源"):
        table.add_column(col, overflow="fold")
    for r in rows:
        when = _dt.datetime.fromtimestamp(r["updated"]).strftime("%m-%d %H:%M")
        table.add_row(r["name"], f"{r['done'] or 0}/{r['total']}", str(r["failed"] or 0), str(r["skipped"] or 0), when, r["source"])
    console.print(table)


@app.command(help="使用你在浏览器中的 B 站登录状态（不需要输入密码）。例如：bilitune login chrome")
def login(
    browser: Annotated[str | None, typer.Argument(help=f"浏览器：{'、'.join(settings.SUPPORTED_BROWSERS)}")] = None,
    cookies: Annotated[Path | None, typer.Option("--cookies", help="改用 Netscape 格式的 cookies.txt 文件")] = None,
    status: Annotated[bool, typer.Option("--status", help="只查看当前登录状态")] = False,
    logout: Annotated[bool, typer.Option("--logout", help="不再使用登录信息")] = False,
) -> None:
    conf = settings.load()
    if logout:
        settings.save(dataclasses.replace(conf, cookies_browser=None, cookies_file=None))
        console.print("已取消登录设置。BiliTune 从未保存你的 Cookie，浏览器里的登录不受影响。")
        return
    if browser or cookies:
        if browser and browser.lower() not in settings.SUPPORTED_BROWSERS:
            console.print(f"[red]不支持的浏览器：{browser}（可选：{'、'.join(settings.SUPPORTED_BROWSERS)}）[/red]")
            raise typer.Exit(code=2)
        conf = dataclasses.replace(
            conf,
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


def _ensure_utf8_output() -> None:
    """Windows 下输出被重定向（日志文件、管道、CI）时默认用 cp1252/GBK，打印中文会抛 UnicodeEncodeError。
    真正的控制台窗口不受影响（Python 走 Unicode 控制台 API），所以只处理非终端输出。"""
    import sys

    for stream in (sys.stdout, sys.stderr):
        enc = (getattr(stream, "encoding", "") or "").lower().replace("-", "")
        if enc != "utf8" and hasattr(stream, "reconfigure") and not stream.isatty():
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def main() -> None:
    _ensure_utf8_output()
    app()
