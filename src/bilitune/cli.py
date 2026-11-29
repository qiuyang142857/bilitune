"""命令行入口（Typer）。"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from bilitune import __version__, environment, paths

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


def main() -> None:
    app()
