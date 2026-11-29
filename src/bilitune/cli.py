"""命令行入口（Typer）。"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn

from bilitune import __version__, downloader, environment, paths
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


@app.command(help="下载一个或多个视频的音频，例如：bilitune get BV1X24y1A7MU")
def get(
    links: Annotated[list[str], typer.Argument(help="B 站视频链接、BV 号或 b23.tv 短链，可写多个")],
    output: Annotated[Path | None, typer.Option("--output", "-o", help="保存到哪个文件夹（默认 ~/Music/BiliTune）")] = None,
    audio_format: Annotated[str, typer.Option("--format", "-f", help="mp3（默认，重新编码）或 m4a（保留 B 站原始 AAC，不重新编码）")] = "mp3",
) -> None:
    if audio_format not in downloader.AUDIO_FORMATS:
        console.print(f"[red]不支持的格式：{audio_format}（可选：{'、'.join(downloader.AUDIO_FORMATS)}）[/red]")
        raise typer.Exit(code=2)
    out_dir = (output or paths.default_download_dir()).expanduser()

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
        with Progress(
            TextColumn("{task.description}"), BarColumn(), TaskProgressColumn(), TextColumn("{task.fields[extra]}"),
            console=console, transient=True,
        ) as bar:
            task = bar.add_task("准备中", total=100, extra="")

            def on_progress(p: downloader.Progress) -> None:
                extra = " ".join(x for x in (p.speed, f"剩余 {p.eta}" if p.eta else "") if x)
                bar.update(task, description=p.stage, completed=p.percent or 0, extra=extra)

            result = downloader.download(ref, out_dir, audio_format, on_progress=on_progress)

        if result.ok:
            note = "（已存在，跳过）" if result.skipped else ""
            for f in result.files:
                console.print(f"[green]✓[/green] {f.name}{note}")
        else:
            failed += 1
            console.print(f"[red]✗ {result.failure.value if result.failure else '失败'}[/red]：{result.hint}")
            if result.message:
                console.print(f"  [dim]{result.message}[/dim]")
            for f in result.files:
                console.print(f"  [yellow]已完成的部分：{f.name}[/yellow]")

    console.print(f"保存位置：{out_dir}")
    if failed:
        raise typer.Exit(code=1)


def main() -> None:
    app()
