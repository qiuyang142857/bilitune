"""运行环境检测：Python、yt-dlp、FFmpeg、FFprobe、输出目录。"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from bilitune import process

MIN_PYTHON = (3, 11)

# 双击启动（.command / 桌面快捷方式）时 PATH 往往不含 Homebrew 目录，
# 所以在 PATH 找不到时再查这些常见安装位置。
_EXTRA_SEARCH_DIRS = {
    "darwin": ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"],
    "linux": ["/usr/local/bin", "/usr/bin", "/snap/bin"],
    "win32": [],
}


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    required: bool = True
    path: str | None = None
    version: str | None = None
    detail: str = ""


def find_executable(name: str, env_var: str | None = None) -> str | None:
    """按顺序查找：环境变量指定路径 → PATH → 常见安装目录。"""
    if env_var:
        override = os.environ.get(env_var)
        if override:
            p = Path(override).expanduser()
            if p.is_dir():
                p = p / (name + (".exe" if sys.platform == "win32" else ""))
            return str(p) if p.is_file() else None
    found = shutil.which(name)
    if found:
        return found
    for d in _EXTRA_SEARCH_DIRS.get(sys.platform, []):
        found = shutil.which(name, path=d)
        if found:
            return found
    return None


_FF_VERSION_RE = re.compile(r"\bversion\s+(\S+)")


def parse_ff_version(output: str) -> str | None:
    """从 `ffmpeg -version` 首行解析版本号，例如 'ffmpeg version 9.0.2 Copyright ...'。"""
    first = output.strip().splitlines()[0] if output.strip() else ""
    m = _FF_VERSION_RE.search(first)
    return m.group(1) if m else None


def check_python() -> CheckResult:
    v = sys.version_info
    ok = (v.major, v.minor) >= MIN_PYTHON
    detail = "" if ok else f"需要 Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} 或更高"
    return CheckResult("Python", ok, path=sys.executable, version=f"{v.major}.{v.minor}.{v.micro}", detail=detail)


def check_ytdlp(timeout: float = 60) -> CheckResult:
    res = process.run(process.ytdlp_command("--version"), timeout=timeout)
    if not res.ok:
        return CheckResult("yt-dlp", False, detail=f"无法运行 yt-dlp（{res.describe_failure()}）。请在虚拟环境中执行 pip install yt-dlp")
    version = res.stdout.strip().splitlines()[-1] if res.stdout.strip() else None
    return CheckResult("yt-dlp", bool(version), path=f"{sys.executable} -m yt_dlp", version=version)


def check_ff_tool(name: str, timeout: float = 15) -> CheckResult:
    env_var = f"BILITUNE_{name.upper()}"
    path = find_executable(name, env_var)
    if not path:
        return CheckResult(name, False, detail=_install_hint(name))
    res = process.run([path, "-hide_banner", "-version"], timeout=timeout)
    if not res.ok:
        return CheckResult(name, False, path=path, detail=f"找到了但无法运行（{res.describe_failure()}）")
    version = parse_ff_version(res.stdout)
    if not version:
        return CheckResult(name, False, path=path, detail="无法识别版本输出，可能不是 FFmpeg")
    return CheckResult(name, True, path=path, version=version)


def check_writable_dir(label: str, path: Path) -> CheckResult:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix=".bilitune-write-test-"):
            pass
    except OSError as exc:
        return CheckResult(label, False, path=str(path), detail=f"无法写入：{exc.strerror or exc}")
    return CheckResult(label, True, path=str(path))


def _install_hint(name: str) -> str:
    if sys.platform == "darwin":
        hint = "macOS 可执行 brew install ffmpeg（同时包含 ffprobe）"
    elif sys.platform == "win32":
        hint = "Windows 可执行 winget install Gyan.FFmpeg，然后重新打开窗口"
    else:
        hint = "Linux 可用发行版包管理器安装 ffmpeg，例如 sudo apt install ffmpeg"
    return f"未找到 {name}。{hint}；或设置环境变量 BILITUNE_{name.upper()} 指向程序路径"


def run_all_checks(download_dir: Path, data_dir: Path) -> list[CheckResult]:
    return [
        check_python(),
        check_ytdlp(),
        check_ff_tool("ffmpeg"),
        check_ff_tool("ffprobe"),
        check_writable_dir("下载目录", download_dir),
        check_writable_dir("数据目录", data_dir),
    ]
