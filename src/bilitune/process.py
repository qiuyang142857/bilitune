"""外部进程调用的唯一入口。

所有外部程序（yt-dlp、ffmpeg、ffprobe）都经由这里启动：
参数列表 + shell=False，失败统一转成 ProcessResult，而不是抛出异常。
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

# 忽略用户/系统的全局 yt-dlp 配置文件，保证行为可预测。
# 参数名已在 yt-dlp 2026.11.23 的 --help 中核对。
YTDLP_BASE_ARGS: tuple[str, ...] = ("--ignore-config", "--color", "never")


def child_env() -> dict[str, str]:
    """子进程环境：强制 Python 子进程（yt-dlp 等）用 UTF-8 输出。

    Windows 上管道输出默认使用系统代码页（中文系统为 GBK），而我们按 UTF-8 读取，
    会导致中文标题和文件路径乱码、最终文件判定失败。Python 3.15 起默认 UTF-8，3.11–3.14 需要显式设置。
    """
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


@dataclass(frozen=True)
class ProcessResult:
    args: tuple[str, ...]
    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    error: str | None = None  # 未能正常运行时的原因：找不到程序、超时等

    @property
    def ok(self) -> bool:
        return self.error is None and self.returncode == 0

    def describe_failure(self) -> str:
        if self.error:
            return self.error
        tail = (self.stderr or self.stdout).strip().splitlines()[-3:]
        detail = " / ".join(tail) if tail else "无输出"
        return f"退出码 {self.returncode}：{detail}"


def run(args: list[str], timeout: float = 30) -> ProcessResult:
    """运行外部程序并收集输出。永不抛出 OSError / TimeoutExpired。"""
    targs = tuple(str(a) for a in args)
    try:
        cp = subprocess.run(
            list(targs),
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            env=child_env(),
        )
    except FileNotFoundError:
        return ProcessResult(targs, None, error=f"找不到程序：{targs[0]}")
    except PermissionError:
        return ProcessResult(targs, None, error=f"没有执行权限：{targs[0]}")
    except subprocess.TimeoutExpired:
        return ProcessResult(targs, None, error=f"运行超时（>{timeout:g} 秒）")
    except OSError as exc:
        return ProcessResult(targs, None, error=f"无法启动：{exc}")
    return ProcessResult(targs, cp.returncode, cp.stdout or "", cp.stderr or "")


def ytdlp_command(*extra: str) -> list[str]:
    """用当前解释器调用 yt-dlp：[sys.executable, -m, yt_dlp, --ignore-config, ...]。"""
    return [sys.executable, "-m", "yt_dlp", *YTDLP_BASE_ARGS, *extra]


def stream(args: list[str], on_line=None, keep_lines: int = 200) -> ProcessResult:
    """运行长时间外部程序，逐行回调输出（stderr 合并到 stdout）。永不抛出 OSError。"""
    from collections import deque

    targs = tuple(str(a) for a in args)
    tail: deque[str] = deque(maxlen=keep_lines)
    try:
        proc = subprocess.Popen(
            list(targs),
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=child_env(),
        )
    except FileNotFoundError:
        return ProcessResult(targs, None, error=f"找不到程序：{targs[0]}")
    except PermissionError:
        return ProcessResult(targs, None, error=f"没有执行权限：{targs[0]}")
    except OSError as exc:
        return ProcessResult(targs, None, error=f"无法启动：{exc}")
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.rstrip("\r\n")
            tail.append(line)
            if on_line:
                on_line(line)
        proc.wait()
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    return ProcessResult(targs, proc.returncode, "\n".join(tail), "")
