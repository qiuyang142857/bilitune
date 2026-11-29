import os
import stat
import sys

import pytest
from typer.testing import CliRunner

from bilitune import environment
from bilitune.cli import app


@pytest.mark.parametrize(
    "output,expected",
    [
        ("ffmpeg version 9.0.2 Copyright (c) 2000-2026 the FFmpeg developers\nbuilt with clang", "9.0.2"),
        ("ffprobe version N-112345-gabcdef Copyright (c) 2007-2026", "N-112345-gabcdef"),
        ("ffmpeg version 6.1.1-3ubuntu5 Copyright (c) 2000-2023", "6.1.1-3ubuntu5"),
        ("", None),
        ("some unrelated program 1.0", None),
    ],
)
def test_parse_ff_version(output, expected):
    assert environment.parse_ff_version(output) == expected


def _fake_tool(tmp_path, name, script):
    """在临时目录生成一个假的可执行程序（仅 POSIX）。"""
    p = tmp_path / name
    p.write_text(f"#!{sys.executable}\n{script}\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return p


posix_only = pytest.mark.skipif(sys.platform == "win32", reason="假程序使用 shebang，仅 POSIX")


@posix_only
def test_env_override_points_to_working_tool(tmp_path, monkeypatch):
    tool = _fake_tool(tmp_path, "ffmpeg", "print('ffmpeg version 1.2.3 Copyright')")
    monkeypatch.setenv("BILITUNE_FFMPEG", str(tool))
    r = environment.check_ff_tool("ffmpeg")
    assert r.ok and r.version == "1.2.3" and r.path == str(tool)


@posix_only
def test_env_override_accepts_directory(tmp_path, monkeypatch):
    _fake_tool(tmp_path, "ffprobe", "print('ffprobe version 7.0 Copyright')")
    monkeypatch.setenv("BILITUNE_FFPROBE", str(tmp_path))
    assert environment.check_ff_tool("ffprobe").version == "7.0"


def test_env_override_missing_file_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("BILITUNE_FFMPEG", str(tmp_path / "nope"))
    r = environment.check_ff_tool("ffmpeg")
    assert not r.ok and "未找到" in r.detail


@posix_only
def test_tool_that_crashes_is_reported(tmp_path, monkeypatch):
    tool = _fake_tool(tmp_path, "ffmpeg", "import sys; sys.exit(1)")
    monkeypatch.setenv("BILITUNE_FFMPEG", str(tool))
    r = environment.check_ff_tool("ffmpeg")
    assert not r.ok and "无法运行" in r.detail


@posix_only
def test_tool_with_unrecognized_output_is_rejected(tmp_path, monkeypatch):
    tool = _fake_tool(tmp_path, "ffmpeg", "print('hello')")
    monkeypatch.setenv("BILITUNE_FFMPEG", str(tool))
    assert not environment.check_ff_tool("ffmpeg").ok


def test_fallback_search_dirs_used_when_path_is_minimal(tmp_path, monkeypatch):
    """模拟双击启动时 PATH 不含 Homebrew 的情况。"""
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))  # 只含空目录：PATH 里一定找不到（Ubuntu 的 /usr/bin 里就有 ffmpeg）
    monkeypatch.setitem(environment._EXTRA_SEARCH_DIRS, sys.platform, [str(tmp_path)])
    if sys.platform != "win32":
        _fake_tool(tmp_path, "ffmpeg", "print('ffmpeg version 1 x')")
        assert environment.find_executable("ffmpeg") == str(tmp_path / "ffmpeg")


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="需要非 root 的 POSIX 权限语义")
def test_unwritable_dir_is_reported(tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        r = environment.check_writable_dir("下载目录", locked)
        assert not r.ok and "无法写入" in r.detail
    finally:
        locked.chmod(0o700)


def test_doctor_exit_code_nonzero_when_ffmpeg_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("BILITUNE_FFMPEG", str(tmp_path / "missing"))
    monkeypatch.setenv("BILITUNE_DATA_DIR", str(tmp_path / "data"))
    result = CliRunner().invoke(app, ["doctor", "-o", str(tmp_path / "out")])
    assert result.exit_code == 1
    assert "未通过" in result.output


@pytest.mark.integration
def test_real_tools_detected():
    """集成：调用本机真实 yt-dlp / ffmpeg / ffprobe（不联网）。"""
    for r in (environment.check_ytdlp(), environment.check_ff_tool("ffmpeg"), environment.check_ff_tool("ffprobe")):
        assert r.ok, f"{r.name}: {r.detail}"
        assert r.version
