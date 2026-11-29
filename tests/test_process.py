import sys

from bilitune import process


def test_missing_program_does_not_raise():
    res = process.run(["bilitune-definitely-missing-program"])
    assert not res.ok
    assert res.returncode is None
    assert "找不到程序" in res.describe_failure()


def test_nonzero_exit_reports_stderr_tail():
    res = process.run([sys.executable, "-c", "import sys; print('boom', file=sys.stderr); sys.exit(3)"])
    assert not res.ok
    assert res.returncode == 3
    assert "退出码 3" in res.describe_failure()
    assert "boom" in res.describe_failure()


def test_timeout_is_reported():
    res = process.run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.5)
    assert not res.ok
    assert "超时" in res.describe_failure()


def test_non_utf8_output_does_not_crash():
    res = process.run([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'\\xff\\xfe ok')"])
    assert res.ok
    assert "ok" in res.stdout


def test_arguments_are_not_shell_interpreted(tmp_path):
    marker = tmp_path / "pwned"
    res = process.run([sys.executable, "-c", "import sys; print(sys.argv[1])", f"; touch {marker}"])
    assert res.ok
    assert not marker.exists()


def test_ytdlp_command_uses_current_interpreter_and_ignores_config():
    cmd = process.ytdlp_command("--version")
    assert cmd[:3] == [sys.executable, "-m", "yt_dlp"]
    assert "--ignore-config" in cmd
    assert cmd[-1] == "--version"


def test_child_python_output_is_utf8_on_every_platform():
    """Windows 中文系统下子进程默认按 GBK 输出；必须强制 UTF-8，否则歌名和文件路径会乱码。"""
    code = "import sys; print('天若有情 [BV1X24y1A7MU].mp3'); print(sys.stdout.encoding)"
    for fn in (process.run, process.stream):
        res = fn([sys.executable, "-c", code]) if fn is process.run else fn([sys.executable, "-c", code], None)
        assert res.ok
        lines = res.stdout.strip().splitlines()
        assert lines[0] == "天若有情 [BV1X24y1A7MU].mp3"
        assert lines[1].lower().replace("-", "") == "utf8"


def test_cli_output_survives_non_utf8_redirect(tmp_path):
    """模拟 Windows 重定向输出（cp1252）：打印中文不能崩溃。"""
    import os
    import subprocess

    env = dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0", BILITUNE_DATA_DIR=str(tmp_path))
    cp = subprocess.run([sys.executable, "-m", "bilitune", "doctor", "-o", str(tmp_path / "out")],
                        capture_output=True, env=env, timeout=120)
    out = cp.stdout.decode("utf-8", errors="strict")
    assert "环境检查" in out and "UnicodeEncodeError" not in cp.stderr.decode("utf-8", "replace")
