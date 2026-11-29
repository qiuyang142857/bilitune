import json

import pytest
from typer.testing import CliRunner

from bilitune import auth, downloader, settings
from bilitune.auth import LoginState
from bilitune.cli import app
from bilitune.inputs import VideoRef


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("BILITUNE_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


def test_settings_roundtrip_and_never_stores_cookie_values(tmp_path):
    settings.save(settings.Settings(cookies_browser="chrome"))
    raw = json.loads(settings.settings_path().read_text())
    assert raw["cookies_browser"] == "chrome" and raw["cookies_file"] is None
    assert not any("SESSDATA" in str(v) for v in raw.values())
    assert settings.load().cookies_browser == "chrome"


@pytest.mark.parametrize("content", ["", "not json", "[1,2]", '{"cookies_browser": 5}', '{"other": "x"}'])
def test_corrupt_settings_fall_back_to_defaults(content):
    p = settings.settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    assert settings.load() == settings.Settings()


def test_cookie_args():
    assert auth.cookie_args(settings.Settings()) == []
    assert auth.cookie_args(settings.Settings(cookies_browser="edge")) == ["--cookies-from-browser", "edge"]
    assert auth.cookie_args(settings.Settings(cookies_file="/x/c.txt"))[0] == "--cookies"


@pytest.mark.parametrize(
    "stdout,state,detail",
    [
        ('{"isLogin": false, "vipStatus": 0, "vipType": 0, "uname": ""}', LoginState.GUEST, ""),
        ('{"isLogin": true, "vipStatus": 0, "vipType": 0, "uname": "小明"}', LoginState.LOGGED_IN, "小明"),
        ('{"isLogin": true, "vipStatus": 1, "vipType": 2, "uname": "小明"}', LoginState.PREMIUM, "小明"),
        ('ERROR: noise\n{"error": "DownloadError: could not find chrome cookies database"}', LoginState.ERROR, "没找到"),
        ("", LoginState.ERROR, "无法解析"),
    ],
)
def test_interpret_nav(stdout, state, detail):
    st = auth.interpret_nav(stdout)
    assert st.state is state
    assert detail in st.detail


def test_cookie_error_hints():
    assert "完全磁盘访问" in auth.explain_cookie_error("[Errno 1] Operation not permitted: 'Cookies.binarycookies'")
    assert "钥匙串" in auth.explain_cookie_error("Failed to decrypt with keychain")
    assert auth.explain_cookie_error("something else") == ""


def test_check_login_missing_cookie_file_does_not_run(monkeypatch):
    monkeypatch.setattr(auth.process, "run", lambda *a, **k: pytest.fail("不应运行子进程"))
    st = auth.check_login(settings.Settings(cookies_file="/no/such/cookies.txt"))
    assert st.state is LoginState.ERROR


def test_cookie_extraction_failure_is_classified():
    kind, _ = downloader.classify_error(["ERROR: could not find chrome cookies database in '/x'"])
    assert kind is downloader.FailureKind.COOKIES


def test_login_args_go_before_url_separator(tmp_path):
    args = downloader.build_args(VideoRef("BV1X24y1A7MU"), tmp_path, "mp3", None, ["--cookies-from-browser", "chrome"])
    sep = args.index("--")
    assert args.index("--cookies-from-browser") < sep


def _fake_check(state, detail=""):
    return lambda conf: auth.LoginStatus(state, detail)


def test_login_saves_only_when_logged_in(monkeypatch):
    monkeypatch.setattr(auth, "check_login", _fake_check(LoginState.GUEST))
    r = CliRunner().invoke(app, ["login", "chrome"])
    assert r.exit_code == 1 and not settings.load().login_configured

    monkeypatch.setattr(auth, "check_login", _fake_check(LoginState.PREMIUM, "小明"))
    r = CliRunner().invoke(app, ["login", "Chrome"])
    assert r.exit_code == 0 and settings.load().cookies_browser == "chrome"
    assert "小明" in r.output


def test_login_rejects_unknown_browser():
    assert CliRunner().invoke(app, ["login", "netscape"]).exit_code == 2


def test_logout_clears_settings(monkeypatch):
    settings.save(settings.Settings(cookies_browser="chrome"))
    assert CliRunner().invoke(app, ["login", "--logout"]).exit_code == 0
    assert not settings.load().login_configured


def test_get_passes_login_unless_guest(monkeypatch, tmp_path):
    settings.save(settings.Settings(cookies_browser="edge"))
    seen = []

    def fake_download(ref, out_dir, fmt, on_progress=None, extra_args=None):
        seen.append(extra_args)
        return downloader.DownloadResult(ref, True, files=[tmp_path / "a.mp3"])

    monkeypatch.setattr(downloader, "download", fake_download)
    CliRunner().invoke(app, ["get", "BV1X24y1A7MU", "-o", str(tmp_path)])
    CliRunner().invoke(app, ["get", "BV1X24y1A7MU", "-o", str(tmp_path), "--guest"])
    assert seen == [["--cookies-from-browser", "edge"], []]


@pytest.mark.network
def test_navcheck_guest_with_empty_cookie_file(tmp_path):
    """联网：空 Cookie 文件应被 B 站识别为未登录。"""
    f = tmp_path / "cookies.txt"
    f.write_text("# Netscape HTTP Cookie File\n")
    assert auth.check_login(settings.Settings(cookies_file=str(f))).state is LoginState.GUEST
