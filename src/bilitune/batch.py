"""批量下载流水线：后台预搜索 + 后台串行下载，前台只负责“选版本”。

    搜索线程（提前搜索后面几首） → 前台选择（回车即选最佳） → 下载线程（并发 1）

用户在选第 N 首时，第 N+1..N+lookahead 首已经在搜索，前面选好的正在下载，
所以选择之后立即切到下一首，不需要等待。
"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from bilitune import downloader
from bilitune import search as search_mod
from bilitune.inputs import InputError, parse_video
from bilitune.playlist import Entry
from bilitune.store import Item, Store


@dataclass(frozen=True)
class Event:
    kind: str        # "done" | "failed"
    position: int
    text: str


class BatchRunner:
    def __init__(
        self,
        store: Store,
        playlist_id: int,
        entries: list[Entry],
        out_dir: Path,
        audio_format: str = "mp3",
        login_args: list[str] | None = None,
        search_fn: Callable = search_mod.search,
        download_fn: Callable = downloader.download,
        lookahead: int = 3,
        search_gap: float = 1.5,
        rate_limit_backoff: tuple[float, ...] = (30.0, 60.0),
        download_lock: threading.Lock | None = None,
        search_lock: threading.Lock | None = None,
        limit: int = 5,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.store = store
        self.pid = playlist_id
        self.entries = entries
        self.out_dir = out_dir
        self.fmt = audio_format
        self.login_args = login_args or []
        self.search_fn = search_fn
        self.download_fn = download_fn
        self.lookahead = lookahead
        self.search_gap = search_gap
        self.rate_limit_backoff = rate_limit_backoff
        # 多个任务同时存在时（网页界面），共用锁保证全局下载并发 1、搜索串行
        self.download_lock = download_lock or threading.Lock()
        self.search_lock = search_lock or threading.Lock()
        self.progress: downloader.Progress | None = None
        self.limit = limit
        self.sleep = sleep

        self.events: queue.Queue[Event] = queue.Queue()
        self._dl_queue: queue.Queue[Item | None] = queue.Queue()
        self._results: dict[int, search_mod.SearchResult] = {}
        self._cond = threading.Condition()
        self._cursor = 0
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.queued = 0
        self.finished = 0
        self.downloading: str | None = None
        self._searching_done = False
        self.rate_limited_wait = 0.0  # 正在因 412 等待的秒数（供界面提示）

    # ---- 生命周期 ----
    def items(self) -> list[Item]:
        return self.store.items(self.pid)

    def start(self) -> None:
        # 已经是链接的条目、上次已选好但没下完的条目：直接排队下载
        for it in self.items():
            entry = self.entries[it.position]
            if it.state == "pending" and entry.ref is not None:
                self.store.update(it.id, "chosen", video_url=entry.ref.url, video_title=entry.label)
                self._enqueue(it.id)
            elif it.state == "chosen":
                self._enqueue(it.id)
        for target in (self._search_loop, self._download_loop):
            t = threading.Thread(target=target, daemon=True)
            t.start()
            self._threads.append(t)

    def finish(self, on_tick: Callable[[], None] | None = None) -> None:
        """不再有新的选择：等后台下载全部完成。"""
        self._stop_search()
        self._dl_queue.put(None)
        dl = self._threads[1] if len(self._threads) > 1 else None
        while dl and dl.is_alive():
            dl.join(timeout=0.2)
            if on_tick:
                on_tick()

    def abort(self) -> None:
        """中断：停止搜索，正在下载的一首会在下次运行时重新下载。"""
        self._stop.set()
        self._stop_search()
        self._dl_queue.put(None)

    def _stop_search(self) -> None:
        with self._cond:
            self._searching_done = True  # 让搜索线程退出等待并结束
            self._cond.notify_all()

    # ---- 前台接口 ----
    def needs_choice(self) -> list[Item]:
        return [it for it in self.items() if it.state == "pending" and self.entries[it.position].ref is None]

    def set_cursor(self, position: int) -> None:
        with self._cond:
            self._cursor = position
            self._cond.notify_all()

    def result_for(self, position: int, timeout: float | None = None) -> search_mod.SearchResult | None:
        with self._cond:
            self._cond.wait_for(lambda: position in self._results, timeout=timeout)
            return self._results.get(position)

    def choose(self, item: Item, cand: search_mod.Candidate) -> None:
        self.store.update(item.id, "chosen", video_url=cand.ref.url, video_title=cand.title)
        self._enqueue(item.id)

    def skip(self, item: Item, reason: str = "") -> None:
        self.store.update(item.id, "skipped", error=reason or None)

    def remove(self, item: Item) -> bool:
        """从列表删除（未下载的才可以）。已在下载队列里的会在轮到时被跳过。"""
        return self.store.remove(item.id)

    def is_pending(self, item: Item) -> bool:
        cur = self.store.get(item.id)
        return bool(cur and cur.state == "pending")

    def fail(self, item: Item, reason: str) -> None:
        self.store.update(item.id, "failed", error=reason)

    @property
    def pending_downloads(self) -> int:
        return self.queued - self.finished

    # ---- 后台线程 ----
    def _enqueue(self, item_id: int) -> None:
        self.queued += 1
        self._dl_queue.put(item_id)

    def _search_loop(self) -> None:
        todo = [it for it in self.needs_choice()]
        first = True
        for it in todo:
            with self._cond:
                self._cond.wait_for(lambda: it.position <= self._cursor + self.lookahead or self._searching_done)
                if self._stop.is_set() or self._searching_done:
                    return
            if not self.is_pending(it):
                continue  # 用户已删除或已处理：不再搜索
            if not first:
                self.sleep(self.search_gap)  # 拉开请求间隔，减少触发 B 站 412
            first = False
            entry = self.entries[it.position]
            res = self._search_one(entry)
            # 批量时被 412 限流：比单次搜索等得更久再试，仍失败才记为失败（不做规避，只是放慢）
            for wait in self.rate_limit_backoff:
                if res.failure is not downloader.FailureKind.RATE_LIMITED or self._stop.is_set():
                    break
                self.rate_limited_wait = wait
                self.sleep(wait)
                self.rate_limited_wait = 0.0
                res = self._search_one(entry)
            with self._cond:
                self._results[it.position] = res
                self._cond.notify_all()

    def _search_one(self, entry: Entry) -> search_mod.SearchResult:
        try:
            with self.search_lock:
                return self.search_fn(entry.query, limit=self.limit, extra_args=self.login_args,
                                      expected_duration=entry.expected_duration)
        except Exception as exc:  # 不能让后台线程静默死掉，前台会一直等
            return search_mod.SearchResult(entry.query, failure=downloader.FailureKind.UNKNOWN, message=str(exc))

    def _on_progress(self, p: downloader.Progress) -> None:
        self.progress = downloader.Progress(p.title, p.percent, p.speed, p.eta, p.stage)

    def _download_loop(self) -> None:
        while True:
            item_id = self._dl_queue.get()
            if item_id is None or self._stop.is_set():
                return
            it = next((x for x in self.items() if x.id == item_id), None)
            if it is None or it.state != "chosen" or not it.video_url:
                self.finished += 1
                continue
            try:
                ref = parse_video(it.video_url)
                with self.download_lock:
                    if self._stop.is_set():
                        return
                    self.store.update(it.id, "downloading")
                    self.downloading = it.video_title or it.raw
                    self.progress = downloader.Progress()
                    result = self.download_fn(ref, self.out_dir, self.fmt, extra_args=self.login_args,
                                              on_progress=self._on_progress)
            except InputError as exc:
                result = downloader.DownloadResult(None, False, failure=downloader.FailureKind.UNSUPPORTED, message=str(exc))
            except Exception as exc:
                result = downloader.DownloadResult(None, False, failure=downloader.FailureKind.UNKNOWN, message=str(exc))
            self.downloading = None
            self.progress = None
            if self._stop.is_set():
                return  # 中断：保持 downloading，下次打开时恢复为 chosen
            if result.ok:
                files = "; ".join(str(f) for f in result.files)
                self.store.update(it.id, "done", file=files, error=None)
                name = result.files[0].name if result.files else it.raw
                self.events.put(Event("done", it.position, name + ("（已存在）" if result.skipped else "")))
            else:
                reason = (result.failure.value if result.failure else "失败") + (f"：{result.message}" if result.message else "")
                self.store.update(it.id, "failed", error=reason)
                self.events.put(Event("failed", it.position, f"{it.raw} — {reason}"))
            self.finished += 1
