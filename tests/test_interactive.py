import pytest

from bilitune import cli, interactive, settings
from bilitune.interactive import Action, classify


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("BILITUNE_DATA_DIR", str(tmp_path / "data"))


@pytest.mark.parametrize(
    "text,kind",
    [
        ("", "empty"), ("   ", "empty"), ("?", "menu"), ("？", "menu"), ("q", "quit"), ("退出", "quit"),
        ("BV1X24y1A7MU", "videos"),
        ("BV1X24y1A7MU BV1Vk4y1W7xa", "videos"),
        ("https://www.bilibili.com/video/BV1X24y1A7MU?vd_source=x", "videos"),
        ("【天若有情】 https://b23.tv/abc123", "videos"),     # App 分享文本
        ("b23.tv/abc", "videos"),
        ("https://c6.y.qq.com/base/fcgi-bin/u?__=xUtTFmcDqmpo", "playlist"),
        ("https://space.bilibili.com/1/favlist?fid=2", "playlist"),
        ("/no/such/歌单.txt", "playlist"),                    # 由歌单流程报“找不到文件”
        ("天若有情 A-Lin", "search"),
        ("BV1X24y1A7MU 好听", "search"),                       # 混合文字不当作链接
        ("天若有情 A-Lin?", "pick"),
        ("天若有情？", "pick"),
    ],
)
def test_classify(text, kind):
    assert classify(text).kind == kind


def test_classify_never_touches_network(monkeypatch):
    import bilitune.inputs as inputs
    monkeypatch.setattr(inputs, "resolve_short_url", lambda *a, **k: pytest.fail("分类时不应联网"))
    assert classify("https://b23.tv/x").kind == "videos"


@pytest.mark.parametrize("style", ["plain", "escaped", "single", "double"])
def test_dragged_file_paths(tmp_path, style):
    import sys
    if style == "escaped" and sys.platform == "win32":
        pytest.skip("反斜杠转义空格是 macOS 终端的拖入格式；Windows 用引号")
    f = tmp_path / "my lists" / "歌 单.txt"
    f.parent.mkdir()
    f.write_text("后来 - 刘若英\n", encoding="utf-8")
    raw = {"plain": str(f), "escaped": str(f).replace(" ", "\\ "), "single": f"'{f}'", "double": f'"{f} "'.replace(" \"", "\"")}[style]
    act = classify(raw)
    assert act == Action("playlist", str(f))


def scripted(*answers):
    it = iter(answers)

    def fn(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise EOFError
    return fn


@pytest.fixture
def calls(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "get", lambda **kw: seen.append(("get", kw["links"])))
    monkeypatch.setattr(cli, "search", lambda **kw: seen.append(("search", kw["query"], kw["pick"])))
    monkeypatch.setattr(cli, "playlist", lambda **kw: seen.append(("playlist", kw["source"])))
    monkeypatch.setattr(interactive.environment, "check_ff_tool", lambda name: interactive.environment.CheckResult(name, True))
    return seen


def test_main_loop_dispatches_and_survives_command_exits(calls, monkeypatch):
    import typer

    def failing_get(**kw):
        calls.append(("get", kw["links"]))
        raise typer.Exit(code=1)  # 子命令失败不应退出交互界面

    monkeypatch.setattr(cli, "get", failing_get)
    interactive.main_loop(scripted("BV1X24y1A7MU", "", "稻香", "稻香?", "https://y.qq.com/n/ryqq/playlist/1", "q"))
    assert calls == [
        ("get", ["BV1X24y1A7MU"]),
        ("search", ["稻香"], False),
        ("search", ["稻香"], True),
        ("playlist", "https://y.qq.com/n/ryqq/playlist/1"),
    ]


def test_ctrl_c_inside_command_returns_to_prompt(calls, monkeypatch):
    def interrupted(**kw):
        raise KeyboardInterrupt
    monkeypatch.setattr(cli, "search", interrupted)
    interactive.main_loop(scripted("稻香", "BV1X24y1A7MU"))  # 之后 EOF 正常退出
    assert calls == [("get", ["BV1X24y1A7MU"])]


def test_menu_changes_are_saved_and_keep_login(calls, tmp_path):
    settings.save(settings.Settings(cookies_browser="chrome"))
    target = tmp_path / "out dir"
    interactive.main_loop(scripted("?", "1", str(target), "2", "", "q"))
    conf = settings.load()
    assert conf.download_dir == str(target.resolve()) and target.is_dir()
    assert conf.audio_format == "m4a"
    assert conf.cookies_browser == "chrome"  # 改设置不应清掉登录


def test_menu_rejects_unwritable_dir(calls, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    interactive.main_loop(scripted("?", "1", str(blocker / "sub"), "", "q"))
    assert settings.load().download_dir is None


def test_saved_settings_are_used_by_commands(monkeypatch, tmp_path):
    from typer.testing import CliRunner
    from bilitune import downloader

    settings.save(settings.Settings(download_dir=str(tmp_path / "songs"), audio_format="m4a"))
    seen = []
    monkeypatch.setattr(downloader, "download", lambda ref, out, fmt, **kw: seen.append((out, fmt)) or downloader.DownloadResult(ref, True, files=[out / "a.m4a"]))
    CliRunner().invoke(cli.app, ["get", "BV1X24y1A7MU"])
    CliRunner().invoke(cli.app, ["get", "BV1X24y1A7MU", "-f", "mp3", "-o", str(tmp_path / "x")])
    assert seen == [(tmp_path / "songs", "m4a"), (tmp_path / "x", "mp3")]


def test_logout_keeps_other_settings(monkeypatch):
    from typer.testing import CliRunner

    settings.save(settings.Settings(cookies_browser="chrome", download_dir="/x", audio_format="m4a"))
    CliRunner().invoke(cli.app, ["login", "--logout"])
    conf = settings.load()
    assert not conf.login_configured and conf.download_dir == "/x" and conf.audio_format == "m4a"


def test_no_args_starts_interactive(monkeypatch):
    from typer.testing import CliRunner

    started = []
    monkeypatch.setattr(interactive, "main_loop", lambda: started.append(1))
    r = CliRunner().invoke(cli.app, [])
    assert r.exit_code == 0 and started == [1]


def test_dragged_screenshot_is_recognized_then_downloaded(calls, tmp_path, monkeypatch):
    from bilitune import ocr as ocr_mod

    img = tmp_path / "歌单 截图.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")
    assert classify(f"'{img}'") == Action("image", str(img))
    monkeypatch.setattr(ocr_mod, "recognize", lambda p: ocr_mod.OcrResult(True, "假识别", ["后来 - 刘若英", "稻香 - 周杰伦"]))
    interactive.main_loop(scripted(str(img), "", "q"))  # 回车 = 确认下载
    kind, source = calls[0]
    assert kind == "playlist" and source.endswith(".txt")
    from pathlib import Path
    text = Path(source).read_text(encoding="utf-8")
    assert "后来 - 刘若英" in text and "稻香 - 周杰伦" in text
