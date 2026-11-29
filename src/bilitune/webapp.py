"""本地网页界面：标准库 http.server，仅监听 127.0.0.1。

安全：
- 只绑定 127.0.0.1；校验 Host 头（防 DNS 重绑定）；
- 每次启动生成随机令牌，嵌入页面，所有 API 必须带 X-BiliTune-Token（其他网站读不到页面，也就拿不到令牌）；
- 不提供任意文件读取；歌单文件由浏览器读取内容后上传文本。
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import secrets
import sys
import threading
import time
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Callable

from bilitune import __version__, auth, batch, downloader, environment, interactive, paths, process, settings
from bilitune import playlist as pl
from bilitune import sources
from bilitune import search as search_mod
from bilitune.inputs import InputError, parse_video
from bilitune.playlist import Entry, PlaylistError
from bilitune.store import Store

APP_ID = "bilitune"
DEFAULT_PORTS = range(8765, 8776)
MAX_BODY = 4 * 1024 * 1024
# 打包的字体（均为 SIL OFL 1.1，许可证见 web/fonts/*-OFL.txt）：Nunito（拉丁字母）+ 思源柔黑体子集（中文，tools/build_cjk_font.py 生成）
STATIC_FILES = {
    "/fonts/nunito-latin.woff2": ("web/fonts/nunito-latin.woff2", "font/woff2"),
    "/fonts/rounded-cjk-400.woff2": ("web/fonts/rounded-cjk-400.woff2", "font/woff2"),
    "/fonts/rounded-cjk-700.woff2": ("web/fonts/rounded-cjk-700.woff2", "font/woff2"),
}
MAX_OCR_BODY = 18 * 1024 * 1024  # 截图以 base64 上传（图片上限 12 MB）


class WebJob:
    """网页里的一个任务（单曲 / 搜索 / 歌单）。前台选择逻辑与终端版 run_choices 相同，只是由网页点击驱动。"""

    def __init__(self, app: "App", name: str, source_key: str, entries: list[Entry], auto: bool):
        self.id = uuid.uuid4().hex[:12]
        self.key = source_key
        self.app = app
        self.name = name
        self.auto = auto
        self.created = time.time()
        self.entries = entries
        conf = settings.load()
        self.out_dir = Path(conf.download_dir).expanduser() if conf.download_dir else paths.default_download_dir()
        self.fmt = conf.audio_format or "mp3"
        pid = app.store.open_playlist(source_key, name, [e.raw for e in entries])
        self.runner = batch.BatchRunner(
            app.store, pid, entries, self.out_dir, self.fmt, auth.cookie_args(conf),
            search_fn=app.search_fn, download_fn=app.download_fn,
            download_lock=app.download_lock, search_lock=app.search_lock, sleep=app.sleep,
        )
        self.current: tuple[int, search_mod.SearchResult] | None = None  # 等待用户选择的（位置，搜索结果）
        self._decision: tuple[str, int] | None = None
        self._cond = threading.Condition()
        self.state = "running"  # running → finishing → finished / stopped
        self.hidden = False     # 用户从页面上删除了这个任务
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self.runner.start()
        self._thread.start()

    # ---- 前台操作 ----
    def decide(self, position: int, action: str, index: int = 0) -> bool:
        with self._cond:
            if not self.current or self.current[0] != position:
                return False
            self._decision = (action, index)
            self._cond.notify_all()
            return True

    def set_auto(self, auto: bool) -> None:
        with self._cond:
            self.auto = auto
            if auto and self.current and self.current[1].confident:
                self._decision = ("choose", 0)
            self._cond.notify_all()

    def remove_item(self, position: int) -> bool:
        item = next((i for i in self.runner.items() if i.position == position), None)
        if item is None:
            return False
        with self._cond:
            if self.current and self.current[0] == position:  # 正在等你选的这首：直接跳到下一首
                self._decision = ("remove", 0)
                self._cond.notify_all()
                return True
        return self.runner.remove(item)

    def dismiss(self) -> None:
        """从页面上删除这个任务：停止选择，取消所有还没下载的歌；正在下载的那一首会下完。"""
        self.hidden = True
        for it in self.runner.items():
            if it.state in ("pending", "chosen"):
                self.runner.remove(it)
        self.stop()

    def stop(self) -> None:
        with self._cond:
            if self.state == "running":
                self.state = "stopping"
            self._decision = ("stop", 0)
            self._cond.notify_all()

    # ---- 后台 ----
    def _run(self) -> None:
        r = self.runner
        try:
            for item in r.needs_choice():
                if self.state != "running":
                    break
                if not r.is_pending(item):
                    continue  # 已被删除
                r.set_cursor(item.position)
                res = None
                while res is None and self.state == "running" and r.is_pending(item):
                    res = r.result_for(item.position, timeout=0.5)
                if res is None:
                    if self.state != "running":
                        break
                    continue  # 等搜索结果时被删除
                if res.failure or not res.ranked:
                    reason = res.failure.value if res.failure else "没有找到结果"
                    r.fail(item, f"搜索失败：{reason}")
                    continue
                if self.auto and res.confident:
                    r.choose(item, res.best.candidate)
                    continue
                with self._cond:
                    self.current = (item.position, res)
                    self._decision = None
                    self._cond.wait_for(lambda: self._decision is not None)
                    action, index = self._decision
                    self.current = None
                if action == "stop":
                    break
                if action == "remove":
                    r.remove(item)
                elif action == "skip":
                    r.skip(item, "用户跳过")
                elif action == "choose" and 0 <= index < len(res.ranked):
                    r.choose(item, res.ranked[index].candidate)
                else:
                    r.skip(item, "无效选择")
            with self._cond:
                if self.state == "running":
                    self.state = "finishing"
            r.finish()
        finally:
            self.state = "stopped" if self.state == "stopping" else "finished"
            self.app.job_changed()

    def snapshot(self) -> dict:
        items = [i for i in self.runner.items() if i.state != "removed"]
        counts = {k: sum(i.state == k for i in items) for k in ("pending", "chosen", "downloading", "done", "failed", "skipped")}
        cur = None
        if self.current:
            pos, res = self.current
            cur = {
                "position": pos,
                "raw": self.entries[pos].raw,
                "confident": res.confident,
                "expected_duration": self.entries[pos].expected_duration,
                "candidates": [
                    {"title": rk.candidate.title, "uploader": rk.candidate.uploader, "duration": rk.candidate.duration,
                     "views": rk.candidate.view_count, "score": rk.score, "reasons": rk.reasons[:3],
                     "url": rk.candidate.ref.url}
                    for rk in res.ranked[:5]
                ],
            }
        prog = self.runner.progress
        return {
            "id": self.id, "name": self.name, "state": self.state, "auto": self.auto, "created": self.created,
            "out_dir": str(self.out_dir), "format": self.fmt, "counts": counts, "total": len(items),
            "waiting_rate_limit": self.runner.rate_limited_wait,
            "downloading": ({"title": self.runner.downloading, "percent": prog.percent if prog else None,
                             "stage": prog.stage if prog else "", "speed": prog.speed if prog else ""}
                            if self.runner.downloading else None),
            "current": cur,
            "items": [{"position": i.position, "raw": i.raw, "state": i.state, "title": i.video_title,
                       "file": i.file, "error": i.error} for i in items],
        }


class App:
    def __init__(self, store: Store | None = None, search_fn: Callable = search_mod.search,
                 download_fn: Callable = downloader.download, sleep: Callable = time.sleep):
        self.store = store or Store()
        self.search_fn = search_fn
        self.download_fn = download_fn
        self.sleep = sleep
        self.token = secrets.token_urlsafe(24)
        self.jobs: dict[str, WebJob] = {}
        self.download_lock = threading.Lock()
        self.search_lock = threading.Lock()
        self.version = 0  # 任务状态变化计数，便于前端判断是否需要刷新
        self.shutdown_cb: Callable[[], None] | None = None

    def job_changed(self) -> None:
        self.version += 1

    # ---- 动作 ----
    def submit(self, text: str, auto_playlist: bool = False, pick: bool = False) -> WebJob:
        """auto_playlist：歌单里有把握的自动选；pick：单曲搜索也让用户自己挑（等同于歌名后加 ?）。"""
        act = interactive.classify(text)
        if act.kind == "search" and pick:
            act = interactive.Action("pick", act.value)
        if act.kind in ("empty", "menu", "quit"):
            raise PlaylistError("请粘贴 B 站链接、QQ 音乐歌单链接、收藏夹链接，或输入歌名")
        if act.kind == "videos":
            entries = []
            for t in act.value:
                try:
                    entries.append(Entry(t, ref=parse_video(t)))
                except InputError as exc:
                    raise PlaylistError(str(exc)) from None
            name = entries[0].raw if len(entries) == 1 else f"{len(entries)} 个视频"
            return self._start(name, f"web:{uuid.uuid4().hex}", entries, auto=True)
        if act.kind == "lines":  # 粘贴的多行歌名：当作歌单
            cleaned = pl.clean_pasted_lines(text)
            entries = pl.parse_txt(cleaned)
            digest = hashlib.sha1(cleaned.encode("utf-8")).hexdigest()[:16]
            return self._start(f"粘贴的歌单（{len(entries)} 首）", f"paste:{digest}", entries, auto=auto_playlist)
        if act.kind in ("search", "pick"):
            q = act.value
            return self._start(f"搜索：{q}", f"web:{uuid.uuid4().hex}", [Entry(q, query=q)], auto=act.kind == "search")
        # playlist
        src = act.value
        if pl.is_favlist(src):
            name, entries = pl.load_favlist(src, auth.cookie_args(settings.load()))
            key = src.strip()
        elif sources.match(src):
            key, name, entries, _ = sources.load(src)
        else:
            raise PlaylistError("网页里请用“导入歌单文件”按钮选择文件")
        return self._start(name, key, entries, auto=auto_playlist)

    def submit_file(self, filename: str, content: str, auto: bool = False) -> WebJob:
        name = Path(filename).stem or "歌单"
        entries = pl.parse_csv(content) if filename.lower().endswith((".csv", ".tsv")) else pl.parse_txt(content)
        digest = hashlib.sha1(content.encode("utf-8")).hexdigest()[:16]
        return self._start(name, f"upload:{name}:{digest}", entries, auto=auto)

    def _start(self, name: str, key: str, entries: list[Entry], auto: bool) -> WebJob:
        if not entries:
            raise PlaylistError("歌单是空的")
        # 同一个歌单正在进行中就直接返回它，避免重复启动
        for j in self.jobs.values():
            if j.state in ("running", "finishing") and j.key == key and not j.hidden:
                return j
        job = WebJob(self, name, key, entries, auto)
        self.jobs[job.id] = job
        job.start()
        self.job_changed()
        return job

    def state(self) -> dict:
        conf = settings.load()
        env = [environment.check_ff_tool("ffmpeg"), environment.check_ff_tool("ffprobe")]
        from bilitune import ocr as ocr_mod

        ocr_ok, ocr_engine = ocr_mod.available()
        return {
            "app": APP_ID, "version": __version__,
            "ocr": {"available": ocr_ok, "engine": ocr_engine},
            "settings": {
                "download_dir": conf.download_dir or str(paths.default_download_dir()),
                "audio_format": conf.audio_format or "mp3",
                "login": conf.cookies_browser or conf.cookies_file,
            },
            "env_problems": [r.detail for r in env if not r.ok],
            "jobs": [j.snapshot() for j in sorted(self.jobs.values(), key=lambda j: j.created, reverse=True) if not j.hidden],
            "history": self.store.history(10),
        }

    def update_settings(self, data: dict) -> dict:
        conf = settings.load()
        changes = {}
        if "audio_format" in data:
            fmt = str(data["audio_format"])
            if fmt not in downloader.AUDIO_FORMATS:
                raise PlaylistError(f"不支持的格式：{fmt}")
            changes["audio_format"] = fmt
        if "download_dir" in data:
            target = Path(str(data["download_dir"]).strip().strip("'\"")).expanduser()
            if not str(target).strip() or not target.is_absolute():
                raise PlaylistError("请填写完整的文件夹路径，例如 /Users/你的名字/Music/BiliTune")
            check = environment.check_writable_dir("下载目录", target)
            if not check.ok:
                raise PlaylistError(check.detail)
            changes["download_dir"] = str(target.resolve())
        settings.save(dataclasses.replace(conf, **changes))
        return self.state()["settings"]

    def login(self, browser: str | None) -> dict:
        conf = settings.load()
        if not browser:
            settings.save(dataclasses.replace(conf, cookies_browser=None, cookies_file=None))
            return {"state": "logged_out", "message": "已取消登录设置"}
        b = browser.lower()
        if b not in settings.SUPPORTED_BROWSERS:
            raise PlaylistError(f"不支持的浏览器：{browser}")
        trial = dataclasses.replace(conf, cookies_browser=b, cookies_file=None)
        st = auth.check_login(trial)
        ok = st.state in (auth.LoginState.LOGGED_IN, auth.LoginState.PREMIUM)
        if ok:
            settings.save(trial)
        return {"state": st.state.name, "ok": ok, "message": st.state.value + (f"：{st.detail}" if st.detail else "")}

    def ocr(self, filename: str, data_b64: str) -> dict:
        """识别截图中的歌名。图片只写入临时文件，识别后立即删除；不联网。"""
        import base64
        import binascii
        import tempfile

        from bilitune import ocr as ocr_mod

        try:
            raw = base64.b64decode(data_b64, validate=True)
        except (binascii.Error, ValueError):
            raise PlaylistError("图片数据无效") from None
        if not raw:
            raise PlaylistError("图片是空的")
        if len(raw) > ocr_mod.MAX_IMAGE_BYTES:
            raise PlaylistError("图片太大（上限 12 MB）")
        suffix = Path(filename).suffix.lower()
        if suffix not in ocr_mod.IMAGE_SUFFIXES:
            suffix = ".png"
        fd, tmp = tempfile.mkstemp(prefix="bilitune-ocr-", suffix=suffix)
        try:
            with open(fd, "wb") as f:
                f.write(raw)
            res = ocr_mod.recognize(Path(tmp))
        finally:
            Path(tmp).unlink(missing_ok=True)
        if not res.ok:
            raise PlaylistError(res.error)
        return {"lines": res.lines, "engine": res.engine, "raw": res.raw}

    def open_folder(self, path: str | None = None) -> None:
        target = Path(path) if path else Path(settings.load().download_dir or paths.default_download_dir())
        if target.is_file():
            target = target.parent
        target.mkdir(parents=True, exist_ok=True)
        if sys.platform == "darwin":
            cmd = ["open", str(target)]
        elif sys.platform == "win32":
            cmd = ["explorer", str(target)]
        else:
            cmd = ["xdg-open", str(target)]
        process.run(cmd, timeout=10)


def _load_page(token: str) -> bytes:
    html = resources.files("bilitune").joinpath("web/index.html").read_text(encoding="utf-8")
    return html.replace("__BILITUNE_TOKEN__", token).encode("utf-8")


def make_handler(app: App, port_ref: list[int]):
    page_cache: dict[str, bytes] = {}

    class Handler(BaseHTTPRequestHandler):
        server_version = "BiliTune"

        def log_message(self, fmt, *args):  # 不在终端刷屏
            pass

        # ---- 工具 ----
        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").lower()
            port = port_ref[0]
            return host in (f"127.0.0.1:{port}", f"localhost:{port}")

        def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy",
                                 "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                                 "img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def _error(self, code: int, message: str) -> None:
            self._json(code, {"error": message})

        def _authorized(self) -> bool:
            if not self._host_ok():
                self._error(HTTPStatus.FORBIDDEN, "bad host")
                return False
            if not secrets.compare_digest(self.headers.get("X-BiliTune-Token", ""), app.token):
                self._error(HTTPStatus.FORBIDDEN, "bad token")
                return False
            return True

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            limit = MAX_OCR_BODY if self.path.split("?", 1)[0] == "/api/ocr" else MAX_BODY
            if n > limit:
                # 先读完再回复，否则浏览器会看到“连接被重置”而不是错误提示；过大的直接断开
                if n <= 4 * MAX_BODY:
                    self.rfile.read(n)
                else:
                    self.close_connection = True
                raise PlaylistError("内容太大（截图上限 12 MB，其他上限 4 MB）")
            raw = self.rfile.read(n) if n else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise PlaylistError("请求格式错误") from None
            if not isinstance(data, dict):
                raise PlaylistError("请求格式错误")
            return data

        # ---- 路由 ----
        def do_GET(self):
            if not self._host_ok():
                return self._error(HTTPStatus.FORBIDDEN, "bad host")
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                if "page" not in page_cache:
                    page_cache["page"] = _load_page(app.token)
                return self._send(200, page_cache["page"], "text/html; charset=utf-8")
            if path in STATIC_FILES:  # 只提供白名单里的打包文件（字体），不能读取任意路径
                rel, ctype = STATIC_FILES[path]
                data = resources.files("bilitune").joinpath(rel).read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/ping":  # 供第二次启动时识别已在运行的实例（只含程序名和版本号）
                return self._json(200, {"app": APP_ID, "version": __version__})
            if path == "/api/state":
                if self._authorized():
                    self._json(200, app.state())
                return
            self._error(HTTPStatus.NOT_FOUND, "not found")

        def do_POST(self):
            if not self._authorized():
                return
            path = self.path.split("?", 1)[0]
            try:
                data = self._body()
                if path == "/api/submit":
                    mode = data.get("mode")  # "auto"：有把握的自动选；"pick"：每首自己挑
                    auto = mode == "auto" if mode else bool(data.get("auto"))
                    job = app.submit(str(data.get("text", "")), auto, pick=mode == "pick")
                    return self._json(200, {"job": job.id})
                if path == "/api/upload":
                    mode = data.get("mode")
                    auto = mode == "auto" if mode else bool(data.get("auto"))
                    job = app.submit_file(str(data.get("filename", "歌单.txt")), str(data.get("content", "")), auto)
                    return self._json(200, {"job": job.id})
                if path.startswith("/api/jobs/"):
                    _, _, _, jid, action = (path.split("/") + [""])[:5]
                    job = app.jobs.get(jid)
                    if not job:
                        return self._error(HTTPStatus.NOT_FOUND, "任务不存在")
                    if action == "choose":
                        ok = job.decide(int(data["position"]), "choose", int(data.get("index", 0)))
                    elif action == "skip":
                        ok = job.decide(int(data["position"]), "skip")
                    elif action == "auto":
                        job.set_auto(bool(data.get("auto", True)))
                        ok = True
                    elif action == "stop":
                        job.stop()
                        ok = True
                    elif action == "remove":
                        ok = job.remove_item(int(data["position"]))
                    elif action == "dismiss":
                        job.dismiss()
                        ok = True
                    else:
                        return self._error(HTTPStatus.NOT_FOUND, "未知操作")
                    app.job_changed()
                    return self._json(200, {"ok": ok})
                if path == "/api/ocr":
                    return self._json(200, app.ocr(str(data.get("filename", "screenshot.png")), str(data.get("data", ""))))
                if path == "/api/settings":
                    return self._json(200, app.update_settings(data))
                if path == "/api/login":
                    return self._json(200, app.login(data.get("browser")))
                if path == "/api/open-folder":
                    app.open_folder(data.get("path"))
                    return self._json(200, {"ok": True})
                if path == "/api/shutdown":
                    self._json(200, {"ok": True})
                    if app.shutdown_cb:
                        threading.Thread(target=app.shutdown_cb, daemon=True).start()
                    return
                self._error(HTTPStatus.NOT_FOUND, "not found")
            except (PlaylistError, InputError) as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))
            except (KeyError, ValueError, TypeError):
                self._error(HTTPStatus.BAD_REQUEST, "参数错误")

    return Handler


def _existing_instance(port: int) -> str | None:
    """端口上已在运行的 BiliTune 的版本号；不是 BiliTune 或没有在运行时返回 None。"""
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1) as r:
            data = json.loads(r.read().decode())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("app") != APP_ID:
        return None
    return str(data.get("version") or "未知")


def create_server(app: App, port: int | None = None) -> ThreadingHTTPServer:
    port_ref = [0]
    handler = make_handler(app, port_ref)
    ports = [port] if port else list(DEFAULT_PORTS) + [0]
    last_exc: OSError | None = None
    for p in ports:
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), handler)
        except OSError as exc:
            last_exc = exc
            continue
        srv.daemon_threads = True
        port_ref[0] = srv.server_address[1]
        return srv
    raise OSError(f"无法启动网页服务：{last_exc}")


def serve(port: int | None = None, open_browser: bool = True, echo: Callable[[str], None] = print) -> None:
    for p in ([port] if port else DEFAULT_PORTS):
        running = _existing_instance(p)
        if running is None:
            continue
        url = f"http://127.0.0.1:{p}/"
        if running != __version__:
            # 旧版本还开着：不要悄悄打开旧页面（用户会以为更新没生效）
            echo(f"另一个版本的 BiliTune（{running}）还在运行，所以这次打开的新版本（{__version__}）没有启动。")
            echo("请先关闭旧的 BiliTune 窗口（或在旧网页里点“设置 → 退出 BiliTune”），然后重新双击启动。")
            raise SystemExit(1)
        echo(f"BiliTune 已经在运行：{url}")
        if open_browser:
            webbrowser.open(url)
        return
    app = App()
    srv = create_server(app, port)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    app.shutdown_cb = srv.shutdown
    echo(f"BiliTune 网页界面：{url}")
    echo("浏览器没有自动打开的话，请手动打开上面的地址。关闭这个窗口即可退出。")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        for j in app.jobs.values():
            j.runner.abort()
        srv.server_close()
        app.store.close()
        echo("BiliTune 已退出。")
