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
