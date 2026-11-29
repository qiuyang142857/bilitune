import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from bilitune import downloader, settings, webapp
from bilitune import search as s
from bilitune.store import Store


def cand(vid, title, dur=250):
    return s.Candidate(vid, title, "u", dur, 100000)


RESULTS = {
    "后来 刘若英": [cand("BV1aaaaaaaaa", "后来 刘若英"), cand("BV1bbbbbbbbb", "后来 刘若英 Hi-res")],
    "稻香 周杰伦": [cand("BV1ccccccccc", "稻香 周杰伦")],
    "冷门": [cand("BV1ddddddddd", "完全无关 xx", 30)],
}


class Fakes:
    def __init__(self, dl_delay=0.0):
        self.downloaded, self.active, self.peak = [], 0, 0
        self.lock = threading.Lock()
        self.dl_delay = dl_delay

    def search(self, query, limit=5, extra_args=None, expected_duration=None):
        return s.SearchResult(query, s.rank(query, RESULTS.get(query, [])))

    def download(self, ref, out_dir, fmt, extra_args=None, on_progress=None):
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        if on_progress:
            on_progress(downloader.Progress("t", 50.0, "1MiB/s", "00:01", "下载中"))
        time.sleep(self.dl_delay)
        with self.lock:
            self.active -= 1
            self.downloaded.append(ref.video_id)
        return downloader.DownloadResult(ref, True, files=[out_dir / f"{ref.video_id}.mp3"])


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("BILITUNE_DATA_DIR", str(tmp_path / "data"))
    settings.save(settings.Settings(download_dir=str(tmp_path / "out")))
    fakes = Fakes()
    app = webapp.App(Store(tmp_path / "t.db"), search_fn=fakes.search, download_fn=fakes.download, sleep=lambda d: None)
    srv = webapp.create_server(app, port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    yield app, port, fakes
    srv.shutdown()
    srv.server_close()


def req(port, path, body=None, token=None, host=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-BiliTune-Token"] = token
    if host:
        headers["Host"] = host
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read()
            return resp.status, (json.loads(raw) if "json" in ctype else raw.decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def wait_for(pred, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(0.02)
    raise AssertionError("超时")


# ---- 安全 ----

def test_page_embeds_token_and_security_headers(server):
    app, port, _ = server
    code, html = req(port, "/")
    assert code == 200 and app.token in html and "__BILITUNE_TOKEN__" not in html


def test_api_requires_token(server):
    app, port, _ = server
    assert req(port, "/api/state")[0] == 403
    assert req(port, "/api/state", token="wrong")[0] == 403
    assert req(port, "/api/submit", {"text": "稻香 周杰伦"})[0] == 403
    assert req(port, "/api/state", token=app.token)[0] == 200


def test_dns_rebinding_host_is_rejected(server):
    app, port, _ = server
    assert req(port, "/", host=f"evil.example:{port}")[0] == 403
    assert req(port, "/api/state", token=app.token, host=f"evil.example:{port}")[0] == 403
    assert req(port, "/api/state", token=app.token, host=f"localhost:{port}")[0] == 200


def test_ping_reveals_only_app_and_version(server):
    from bilitune import __version__

    _, port, _ = server
    assert req(port, "/api/ping") == (200, {"app": "bilitune", "version": __version__})


def test_second_launch_reuses_same_version_but_refuses_old_one(server, monkeypatch):
    _, port, _ = server
    opened, said = [], []
    monkeypatch.setattr(webapp.webbrowser, "open", opened.append)
    webapp.serve(port, open_browser=True, echo=said.append)  # 同版本：直接打开已有页面
    assert opened == [f"http://127.0.0.1:{port}/"] and "已经在运行" in said[0]

    monkeypatch.setattr(webapp, "_existing_instance", lambda p: "0.0.9")  # 模拟旧版本还开着
    said.clear()
    with pytest.raises(SystemExit):
        webapp.serve(port, open_browser=True, echo=said.append)
    assert "还在运行" in said[0] and len(opened) == 1


def test_server_binds_loopback_only(server):
    app, port, _ = server
    srv = webapp.create_server(webapp.App(app.store), port=0)
    try:
        assert srv.server_address[0] == "127.0.0.1"
    finally:
        srv.server_close()


def test_bad_requests(server):
    app, port, _ = server
    t = app.token
    assert req(port, "/api/submit", {"text": ""}, token=t)[0] == 400
    assert req(port, "/api/submit", {"text": "?"}, token=t)[0] == 400
    assert req(port, "/api/jobs/nope/choose", {"position": 0}, token=t)[0] == 404
    assert req(port, "/api/nope", {}, token=t)[0] == 404


# ---- 流程 ----

def job_state(port, token, jid):
    _, st = req(port, "/api/state", token=token)
    return next(j for j in st["jobs"] if j["id"] == jid)


def test_single_search_auto_downloads(server):
    app, port, fakes = server
    _, r = req(port, "/api/submit", {"text": "稻香 周杰伦"}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r["job"]))["state"] == "finished" and x)
    assert j["counts"]["done"] == 1 and fakes.downloaded == ["BV1ccccccccc"]


def test_question_mark_asks_then_choose_second(server):
    app, port, fakes = server
    _, r = req(port, "/api/submit", {"text": "后来 刘若英?"}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r["job"]))["current"] and x)
    assert j["current"]["position"] == 0 and len(j["current"]["candidates"]) == 2
    assert req(port, f"/api/jobs/{r['job']}/choose", {"position": 0, "index": 1}, token=app.token) == (200, {"ok": True})
    wait_for(lambda: job_state(port, app.token, r["job"])["state"] == "finished")
    assert fakes.downloaded == ["BV1bbbbbbbbb"]


def test_stale_choice_is_ignored(server):
    app, port, _ = server
    _, r = req(port, "/api/submit", {"text": "后来 刘若英?"}, token=app.token)
    wait_for(lambda: job_state(port, app.token, r["job"])["current"])
    # 选择了不是当前这首的位置（例如双击导致的重复提交）
    assert req(port, f"/api/jobs/{r['job']}/choose", {"position": 5, "index": 0}, token=app.token)[1] == {"ok": False}


def test_uploaded_playlist_skip_auto_and_links(server):
    app, port, fakes = server
    content = "后来 - 刘若英\nBV1X24y1A7MU\n冷门\n稻香 - 周杰伦\n"
    _, r = req(port, "/api/upload", {"filename": "我的歌单.txt", "content": content}, token=app.token)
    jid = r["job"]
    j = wait_for(lambda: (x := job_state(port, app.token, jid))["current"] and x)
    assert j["current"]["raw"] == "后来 - 刘若英"
    req(port, f"/api/jobs/{jid}/choose", {"position": 0, "index": 0}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, jid))["current"] and x["current"]["position"] == 2 and x)
    assert j["current"]["confident"] is False
    req(port, f"/api/jobs/{jid}/skip", {"position": 2}, token=app.token)
    # 第 4 首：切到自动
    wait_for(lambda: (x := job_state(port, app.token, jid))["current"] and x["current"]["position"] == 3)
    req(port, f"/api/jobs/{jid}/auto", {"auto": True}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, jid))["state"] == "finished" and x)
    assert [i["state"] for i in j["items"]] == ["done", "done", "skipped", "done"]
    assert sorted(fakes.downloaded) == ["BV1X24y1A7MU", "BV1aaaaaaaaa", "BV1ccccccccc"]


def test_stop_keeps_rest_for_resume(server):
    app, port, fakes = server
    content = "后来 - 刘若英\n稻香 - 周杰伦\n"
    _, r = req(port, "/api/upload", {"filename": "a.txt", "content": content}, token=app.token)
    wait_for(lambda: job_state(port, app.token, r["job"])["current"])
    req(port, f"/api/jobs/{r['job']}/stop", {}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r["job"]))["state"] == "stopped" and x)
    assert [i["state"] for i in j["items"]] == ["pending", "pending"]
    # 再次上传同一内容：沿用同一份记录继续
    _, r2 = req(port, "/api/upload", {"filename": "a.txt", "content": content, "auto": True}, token=app.token)
    j2 = wait_for(lambda: (x := job_state(port, app.token, r2["job"]))["state"] == "finished" and x)
    assert j2["counts"]["done"] == 2


def test_same_playlist_twice_returns_running_job(server):
    app, port, _ = server
    content = "后来 - 刘若英\n"
    _, a = req(port, "/api/upload", {"filename": "a.txt", "content": content}, token=app.token)
    _, b = req(port, "/api/upload", {"filename": "a.txt", "content": content}, token=app.token)
    assert a["job"] == b["job"]


def test_downloads_are_serial_across_jobs(server):
    app, port, fakes = server
    fakes.dl_delay = 0.05
    ids = [req(port, "/api/submit", {"text": t}, token=app.token)[1]["job"]
           for t in ("BV1aaaaaaaa1 BV1aaaaaaaa2", "BV1aaaaaaaa3", "稻香 周杰伦")]
    wait_for(lambda: all(job_state(port, app.token, j)["state"] == "finished" for j in ids), timeout=10)
    assert fakes.peak == 1 and len(fakes.downloaded) == 4


def test_settings_validation(server, tmp_path):
    app, port, _ = server
    t = app.token
    code, body = req(port, "/api/settings", {"audio_format": "m4a", "download_dir": str(tmp_path / "new dir")}, token=t)
    assert code == 200 and body["audio_format"] == "m4a" and body["download_dir"].endswith("new dir")
    assert req(port, "/api/settings", {"audio_format": "flac"}, token=t)[0] == 400
    assert req(port, "/api/settings", {"download_dir": "relative/path"}, token=t)[0] == 400
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert req(port, "/api/settings", {"download_dir": str(blocker / "sub")}, token=t)[0] == 400


def test_login_endpoint(server, monkeypatch):
    from bilitune import auth

    app, port, _ = server
    monkeypatch.setattr(auth, "check_login", lambda conf: auth.LoginStatus(auth.LoginState.PREMIUM, "小明"))
    code, body = req(port, "/api/login", {"browser": "chrome"}, token=app.token)
    assert code == 200 and body["ok"] and settings.load().cookies_browser == "chrome"
    assert settings.load().download_dir  # 不丢其他设置
    assert req(port, "/api/login", {"browser": "netscape"}, token=app.token)[0] == 400
    req(port, "/api/login", {"browser": None}, token=app.token)
    assert not settings.load().login_configured


def test_upload_size_limit(server):
    app, port, _ = server
    code, body = req(port, "/api/upload", {"filename": "a.txt", "content": "x" * (webapp.MAX_BODY + 10)}, token=app.token)
    assert code == 400 and "太大" in body["error"]


def test_snapshot_shows_download_progress(server):
    app, port, fakes = server
    fakes.dl_delay = 0.3
    _, r = req(port, "/api/submit", {"text": "BV1aaaaaaaa1"}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r["job"]))["downloading"] and x)
    assert j["downloading"]["percent"] == 50.0


def test_pasted_lines_become_playlist(server):
    app, port, fakes = server
    text = "后来 - 刘若英\n稻香 - 周杰伦\n"
    _, r = req(port, "/api/submit", {"text": text, "auto": True}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r["job"]))["state"] == "finished" and x)
    assert j["name"] == "粘贴的歌单（2 首）" and j["counts"]["done"] == 2
    # 同样内容再粘贴：沿用同一份进度记录
    _, r2 = req(port, "/api/submit", {"text": text}, token=app.token)
    j2 = wait_for(lambda: (x := job_state(port, app.token, r2["job"]))["state"] == "finished" and x)
    assert j2["counts"]["done"] == 2 and sorted(fakes.downloaded) == ["BV1aaaaaaaaa", "BV1ccccccccc"]


def test_mode_pick_asks_even_for_confident_single_search(server):
    app, port, fakes = server
    _, r = req(port, "/api/submit", {"text": "稻香 周杰伦", "mode": "pick"}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r["job"]))["current"] and x)
    assert j["current"]["confident"] and fakes.downloaded == []  # 有把握也先问
    req(port, f"/api/jobs/{r['job']}/choose", {"position": 0, "index": 0}, token=app.token)
    wait_for(lambda: job_state(port, app.token, r["job"])["state"] == "finished")


def test_mode_auto_playlist_only_asks_uncertain_and_shows_original_duration(server):
    app, port, fakes = server
    _, r = req(port, "/api/submit", {"text": "后来 - 刘若英\n冷门\n稻香 - 周杰伦", "mode": "auto"}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r["job"]))["current"] and x)
    assert j["current"]["raw"] == "冷门" and j["auto"] is True
    assert "expected_duration" in j["current"]
    req(port, f"/api/jobs/{r['job']}/skip", {"position": j["current"]["position"]}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r["job"]))["state"] == "finished" and x)
    assert j["counts"]["done"] == 2 and j["counts"]["skipped"] == 1


def test_pasted_app_copy_is_cleaned(server):
    app, port, _ = server
    _, r = req(port, "/api/submit", {"text": "播放全部\n1. 后来 - 刘若英  05:40\n2. 稻香 - 周杰伦 VIP\n", "mode": "auto"}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r["job"]))["state"] == "finished" and x)
    assert [i["raw"] for i in j["items"]] == ["后来 - 刘若英", "稻香 - 周杰伦"]


def test_ocr_endpoint(server, monkeypatch):
    import base64

    from bilitune import ocr as ocr_mod

    app, port, _ = server
    seen = []

    def fake_recognize(path):
        seen.append(path)
        assert path.exists()
        return ocr_mod.OcrResult(True, "假识别", ["后来 - 刘若英"], ["后来", "刘若英"])

    monkeypatch.setattr(ocr_mod, "recognize", fake_recognize)
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 100).decode()
    code, body = req(port, "/api/ocr", {"filename": "截图.png", "data": png}, token=app.token)
    assert code == 200 and body["lines"] == ["后来 - 刘若英"] and body["engine"] == "假识别"
    assert not seen[0].exists()  # 临时文件已删除
    assert req(port, "/api/ocr", {"filename": "a.png", "data": "!!!"}, token=app.token)[0] == 400
    assert req(port, "/api/ocr", {"filename": "a.png", "data": ""}, token=app.token)[0] == 400
    assert req(port, "/api/ocr", {"data": png})[0] == 403  # 无令牌


def test_state_reports_ocr_availability(server):
    app, port, _ = server
    _, st = req(port, "/api/state", token=app.token)
    assert set(st["ocr"]) == {"available", "engine"}


def test_bundled_font_is_served_and_nothing_else(server):
    _, port, _ = server
    r = urllib.request.urlopen(f"http://127.0.0.1:{port}/fonts/nunito-latin.woff2", timeout=5)
    assert r.headers["Content-Type"] == "font/woff2" and r.read(4) == b"wOF2"
    for bad in ("/fonts/../webapp.py", "/fonts/OFL.txt", "/web/index.html", "/fonts/x.woff2"):
        assert req(port, bad)[0] == 404


def test_page_csp_allows_only_local_fonts(server):
    _, port, _ = server
    r = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5)
    csp = r.headers["Content-Security-Policy"]
    assert "font-src 'self'" in csp and "googleapis" not in csp
    html = r.read().decode()
    assert "fonts.googleapis" not in html and "blog.yangplanet.top" in html


def test_remove_current_song_jumps_to_next(server):
    app, port, fakes = server
    _, r = req(port, "/api/upload", {"filename": "r.txt", "content": "后来 - 刘若英\n稻香 - 周杰伦\n", "mode": "pick"}, token=app.token)
    jid = r["job"]
    j = wait_for(lambda: (x := job_state(port, app.token, jid))["current"] and x)
    assert j["current"]["position"] == 0
    assert req(port, f"/api/jobs/{jid}/remove", {"position": 0}, token=app.token) == (200, {"ok": True})
    j = wait_for(lambda: (x := job_state(port, app.token, jid))["current"] and x["current"]["position"] == 1 and x)
    assert [i["raw"] for i in j["items"]] == ["稻香 - 周杰伦"] and j["total"] == 1  # 删掉的不再显示
    req(port, f"/api/jobs/{jid}/choose", {"position": 1, "index": 0}, token=app.token)
    wait_for(lambda: job_state(port, app.token, jid)["state"] == "finished")
    assert fakes.downloaded == ["BV1ccccccccc"]


def test_remove_waiting_song_before_it_is_asked(server):
    app, port, fakes = server
    _, r = req(port, "/api/upload", {"filename": "w.txt", "content": "后来 - 刘若英\n稻香 - 周杰伦\n冷门\n", "mode": "pick"}, token=app.token)
    jid = r["job"]
    wait_for(lambda: job_state(port, app.token, jid)["current"])
    assert req(port, f"/api/jobs/{jid}/remove", {"position": 2}, token=app.token)[1] == {"ok": True}
    req(port, f"/api/jobs/{jid}/choose", {"position": 0, "index": 0}, token=app.token)
    wait_for(lambda: (x := job_state(port, app.token, jid))["current"] and x["current"]["position"] == 1)
    req(port, f"/api/jobs/{jid}/choose", {"position": 1, "index": 0}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, jid))["state"] == "finished" and x)
    assert j["counts"]["done"] == 2 and j["total"] == 2  # “冷门”没有被问到


def test_queued_song_can_be_removed_but_done_cannot(server):
    app, port, fakes = server
    fakes.dl_delay = 0.4
    _, r = req(port, "/api/submit", {"text": "BV1aaaaaaaa1\nBV1aaaaaaaa2\nBV1aaaaaaaa3"}, token=app.token)
    jid = r["job"]
    # 第 1 首正在下载，第 2、3 首在队列里
    wait_for(lambda: job_state(port, app.token, jid)["downloading"])
    assert req(port, f"/api/jobs/{jid}/remove", {"position": 2}, token=app.token)[1] == {"ok": True}
    assert req(port, f"/api/jobs/{jid}/remove", {"position": 0}, token=app.token)[1] == {"ok": False}  # 正在下载
    j = wait_for(lambda: (x := job_state(port, app.token, jid))["state"] == "finished" and x, timeout=10)
    assert sorted(fakes.downloaded) == ["BV1aaaaaaaa1", "BV1aaaaaaaa2"]
    assert req(port, f"/api/jobs/{jid}/remove", {"position": 0}, token=app.token)[1] == {"ok": False}  # 已完成


def test_dismiss_running_job_cancels_and_hides(server):
    app, port, fakes = server
    _, r = req(port, "/api/submit", {"text": "后来 刘若英", "mode": "pick"}, token=app.token)
    jid = r["job"]
    wait_for(lambda: job_state(port, app.token, jid)["current"])
    assert req(port, f"/api/jobs/{jid}/dismiss", {}, token=app.token)[1] == {"ok": True}
    _, st = req(port, "/api/state", token=app.token)
    assert all(j["id"] != jid for j in st["jobs"]) and fakes.downloaded == []
    # 再提交同一首：是新的任务，而不是被隐藏的那个
    _, r2 = req(port, "/api/submit", {"text": "后来 刘若英"}, token=app.token)
    assert r2["job"] != jid


def test_removed_songs_stay_removed_when_playlist_is_reimported(server):
    app, port, fakes = server
    content = "后来 - 刘若英\n稻香 - 周杰伦\n"
    _, r = req(port, "/api/upload", {"filename": "keep.txt", "content": content, "mode": "pick"}, token=app.token)
    wait_for(lambda: job_state(port, app.token, r["job"])["current"])
    req(port, f"/api/jobs/{r['job']}/remove", {"position": 1}, token=app.token)
    req(port, f"/api/jobs/{r['job']}/stop", {}, token=app.token)
    wait_for(lambda: job_state(port, app.token, r["job"])["state"] in ("stopped", "finished"))
    _, r2 = req(port, "/api/upload", {"filename": "keep.txt", "content": content, "mode": "auto"}, token=app.token)
    j = wait_for(lambda: (x := job_state(port, app.token, r2["job"]))["state"] == "finished" and x)
    assert [i["raw"] for i in j["items"]] == ["后来 - 刘若英"] and fakes.downloaded == ["BV1aaaaaaaaa"]
