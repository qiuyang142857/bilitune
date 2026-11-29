import threading
import time

import pytest

from bilitune import batch, downloader
from bilitune import search as s
from bilitune.cli import run_choices
from bilitune.inputs import VideoRef
from bilitune.playlist import Entry
from bilitune.store import Store


@pytest.fixture
def store(tmp_path):
    st = Store(tmp_path / "t.db")
    yield st
    st.close()


def test_open_playlist_keeps_state_for_unchanged_lines(store):
    pid = store.open_playlist("src", "歌单", ["a", "b", "c"])
    items = store.items(pid)
    store.update(items[0].id, "done", file="/x/a.mp3")
    store.update(items[1].id, "downloading", video_url="https://www.bilibili.com/video/BV1X24y1A7MU")
    # 第 3 行被修改、新增第 4 行
    pid2 = store.open_playlist("src", "歌单", ["a", "b", "c2", "d"])
    assert pid2 == pid
    states = [(i.raw, i.state) for i in store.items(pid)]
    assert states == [("a", "done"), ("b", "chosen"), ("c2", "pending"), ("d", "pending")]  # 中断的下载恢复为 chosen
    store.open_playlist("src", "歌单", ["a"])
    assert [i.raw for i in store.items(pid)] == ["a"]  # 删掉的行被移除


def test_reset_failed(store):
    pid = store.open_playlist("src", "n", ["a", "b"])
    a, b = store.items(pid)
    store.update(a.id, "failed", error="x")
    store.update(b.id, "failed", video_url="https://www.bilibili.com/video/BV1X24y1A7MU", error="y")
    assert store.reset_failed(pid) == 2
    assert [i.state for i in store.items(pid)] == ["pending", "chosen"]


def test_update_rejects_bad_state_and_fields(store):
    pid = store.open_playlist("src", "n", ["a"])
    it = store.items(pid)[0]
    with pytest.raises(ValueError):
        store.update(it.id, "weird")
    with pytest.raises(ValueError):
        store.update(it.id, "done", raw="hack")


def test_history_counts(store):
    pid = store.open_playlist("src", "n", ["a", "b"])
    store.update(store.items(pid)[0].id, "done")
    h = store.history()[0]
    assert h["total"] == 2 and h["done"] == 1


# ---- 流水线 ----

def cand(vid, title):
    return s.Candidate(vid, title, "u", 250, 100000)


CANDS = {
    "后来 刘若英": [cand("BV1aaaaaaaaa", "后来 刘若英"), cand("BV1bbbbbbbbb", "后来 刘若英 Hi-res")],
    "稻香 周杰伦": [cand("BV1ccccccccc", "稻香 周杰伦")],
    "冷门": [cand("BV1ddddddddd", "完全无关 xx")],
}


class Fakes:
    def __init__(self, fail_ids=(), search_delay=0.0, download_delay=0.0):
        self.searched, self.downloaded = [], []
        self.fail_ids = set(fail_ids)
        self.search_delay, self.download_delay = search_delay, download_delay
        self.lock = threading.Lock()

    def search(self, query, limit=5, extra_args=None, expected_duration=None):
        time.sleep(self.search_delay)
        with self.lock:
            self.searched.append(query)
        if query == "限流":
            return s.SearchResult(query, failure=downloader.FailureKind.RATE_LIMITED, message="412")
        return s.SearchResult(query, s.rank(query, CANDS.get(query, [])))

    def download(self, ref, out_dir, fmt, extra_args=None, on_progress=None):
        time.sleep(self.download_delay)
        with self.lock:
            self.downloaded.append(ref.video_id)
        if ref.video_id in self.fail_ids:
            return downloader.DownloadResult(ref, False, failure=downloader.FailureKind.NETWORK, message="timed out")
        return downloader.DownloadResult(ref, True, files=[out_dir / f"{ref.video_id}.mp3"])


def make_runner(store, tmp_path, entries, fakes, **kw):
    pid = store.open_playlist("src", "n", [e.raw for e in entries])
    return batch.BatchRunner(store, pid, entries, tmp_path, search_fn=fakes.search, download_fn=fakes.download,
                             search_gap=0, sleep=lambda d: None, **kw)


def scripted(*answers):
    it = iter(answers)
    return lambda prompt: next(it)


ENTRIES = [
    Entry("后来 - 刘若英", query="后来 刘若英"),
    Entry("BV1X24y1A7MU", ref=VideoRef("BV1X24y1A7MU")),
    Entry("稻香 - 周杰伦", query="稻香 周杰伦"),
    Entry("冷门", query="冷门"),
]


def test_choose_skip_and_links_go_straight_to_download(store, tmp_path):
    f = Fakes()
    r = make_runner(store, tmp_path, ENTRIES, f)
    r.start()
    assert run_choices(r, auto=False, show=3, input_fn=scripted("2", "", "s")) is True
    r.finish()
    states = {i.raw: (i.state, i.video_url) for i in r.items()}
    assert states["后来 - 刘若英"][0] == "done" and states["后来 - 刘若英"][1].endswith("BV1bbbbbbbbb")  # 选了第 2 个
    assert states["BV1X24y1A7MU"][0] == "done"  # 链接无需选择
    assert states["稻香 - 周杰伦"][0] == "done"
    assert states["冷门"][0] == "skipped"
    assert f.downloaded[0] == "BV1X24y1A7MU"  # 链接一开始就排队，最先下载
    assert sorted(f.downloaded) == ["BV1X24y1A7MU", "BV1bbbbbbbbb", "BV1ccccccccc"]


def test_auto_mode_only_asks_when_unsure(store, tmp_path):
    f = Fakes()
    r = make_runner(store, tmp_path, ENTRIES, f)
    r.start()
    asked = []
    run_choices(r, auto=True, show=3, input_fn=lambda p: asked.append(p) or "1")
    r.finish()
    assert len(asked) == 1  # 只有“冷门”不确定
    assert all(i.state == "done" for i in r.items())


def test_a_switches_to_auto_for_the_rest(store, tmp_path):
    f = Fakes()
    r = make_runner(store, tmp_path, [ENTRIES[0], ENTRIES[2]], f)
    r.start()
    asked = []
    run_choices(r, auto=False, show=3, input_fn=lambda p: asked.append(p) or "a")
    r.finish()
    assert len(asked) == 1 and all(i.state == "done" for i in r.items())


def test_quit_leaves_rest_pending_and_resume_continues(store, tmp_path):
    f = Fakes()
    r = make_runner(store, tmp_path, ENTRIES, f)
    r.start()
    assert run_choices(r, auto=False, show=3, input_fn=scripted("", "q")) is False
    r.finish()
    assert [i.state for i in r.items()] == ["done", "done", "pending", "pending"]

    f2 = Fakes()
    r2 = make_runner(store, tmp_path, ENTRIES, f2)
    r2.start()
    run_choices(r2, auto=False, show=3, input_fn=scripted("", "1"))
    r2.finish()
    assert f2.downloaded == ["BV1ccccccccc", "BV1ddddddddd"]  # 已完成的不再下载
    assert f2.searched == ["稻香 周杰伦", "冷门"]


def test_eof_on_input_behaves_like_quit(store, tmp_path):
    def eof(prompt):
        raise EOFError
    r = make_runner(store, tmp_path, [ENTRIES[0]], Fakes())
    r.start()
    assert run_choices(r, auto=False, show=3, input_fn=eof) is False
    r.finish()


def test_search_and_download_failures_are_recorded(store, tmp_path):
    f = Fakes(fail_ids={"BV1aaaaaaaaa"})
    entries = [Entry("后来", query="后来 刘若英"), Entry("限流", query="限流")]
    r = make_runner(store, tmp_path, entries, f)
    r.start()
    run_choices(r, auto=False, show=3, input_fn=scripted(""))
    r.finish()
    a, b = r.items()
    assert a.state == "failed" and "网络错误" in a.error
    assert b.state == "failed" and "B 站暂时拒绝" in b.error


def test_search_exception_does_not_hang(store, tmp_path):
    f = Fakes()
    def boom(*a, **k):
        raise RuntimeError("bug")
    r = make_runner(store, tmp_path, [ENTRIES[0]], f)
    r.search_fn = boom
    r.start()
    run_choices(r, auto=False, show=3, input_fn=scripted(""))
    r.finish()
    assert r.items()[0].state == "failed"


def test_prefetch_runs_ahead_while_user_is_choosing(store, tmp_path):
    """用户还在看第 1 首时，后面的歌已经在搜索 —— 选完立刻能看到下一首。"""
    f = Fakes(search_delay=0.05)
    entries = [Entry(f"歌{i}", query="后来 刘若英") for i in range(6)]
    r = make_runner(store, tmp_path, entries, f, lookahead=3)
    r.start()
    first = r.result_for(0, timeout=5)
    assert first is not None
    deadline = time.time() + 5
    while len(f.searched) < 4 and time.time() < deadline:
        time.sleep(0.01)
    time.sleep(0.2)
    assert len(f.searched) == 4  # 第 0 首 + 前瞻 3 首，不会无限制地搜完整个歌单
    run_choices(r, auto=True, show=3, input_fn=scripted())
    r.finish()
    assert len(f.searched) == 6 and all(i.state == "done" for i in r.items())


def test_downloads_are_serial(store, tmp_path):
    active, peak = [0], [0]
    lock = threading.Lock()
    f = Fakes()
    def dl(ref, out_dir, fmt, extra_args=None, on_progress=None):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.02)
        with lock:
            active[0] -= 1
        return downloader.DownloadResult(ref, True, files=[out_dir / "x.mp3"])
    entries = [Entry(f"BV1aaaaaaaa{i}", ref=VideoRef(f"BV1aaaaaaaa{i}")) for i in range(5)]
    r = make_runner(store, tmp_path, entries, f)
    r.download_fn = dl
    r.start()
    r.finish()
    assert peak[0] == 1 and all(i.state == "done" for i in r.items())


def test_rate_limited_search_backs_off_then_succeeds(store, tmp_path):
    calls = []

    def flaky(query, limit=5, extra_args=None, expected_duration=None):
        calls.append(query)
        if len(calls) == 1:
            return s.SearchResult(query, failure=downloader.FailureKind.RATE_LIMITED, message="412")
        return s.SearchResult(query, s.rank(query, CANDS["后来 刘若英"]))

    slept = []
    pid = store.open_playlist("src", "n", ["后来"])
    r = batch.BatchRunner(store, pid, [Entry("后来", query="后来 刘若英")], tmp_path, search_fn=flaky,
                          download_fn=Fakes().download, search_gap=0, sleep=slept.append, rate_limit_backoff=(30.0, 60.0))
    r.start()
    run_choices(r, auto=True, show=3, input_fn=scripted())
    r.finish()
    assert slept == [30.0] and len(calls) == 2 and r.items()[0].state == "done"


def test_rate_limited_search_gives_up_after_backoff(store, tmp_path):
    def always_412(query, **kw):
        return s.SearchResult(query, failure=downloader.FailureKind.RATE_LIMITED, message="412")

    slept = []
    pid = store.open_playlist("src", "n", ["后来"])
    r = batch.BatchRunner(store, pid, [Entry("后来", query="后来 刘若英")], tmp_path, search_fn=always_412,
                          download_fn=Fakes().download, search_gap=0, sleep=slept.append, rate_limit_backoff=(30.0, 60.0))
    r.start()
    run_choices(r, auto=True, show=3, input_fn=scripted())
    r.finish()
    assert slept == [30.0, 60.0] and r.items()[0].state == "failed"


def test_store_remove_only_undownloaded(store):
    pid = store.open_playlist("src", "n", ["a", "b", "c", "d"])
    a, b, c, d = store.items(pid)
    store.update(b.id, "downloading")
    store.update(c.id, "done")
    store.update(d.id, "failed", error="x")
    assert store.remove(a.id) and store.remove(d.id)
    assert not store.remove(b.id) and not store.remove(c.id)
    assert [i.state for i in store.items(pid)] == ["removed", "downloading", "done", "removed"]
    assert store.reset_failed(pid) == 0  # --retry 不会把删除的找回来
    assert store.history()[0]["total"] == 2


def test_search_skips_removed_songs(store, tmp_path):
    f = Fakes()
    r = make_runner(store, tmp_path, [ENTRIES[0], ENTRIES[2]], f)
    store.remove(r.items()[1].id)  # 开始前就删掉第 2 首
    r.start()
    run_choices(r, auto=True, show=3, input_fn=scripted())
    r.finish()
    assert f.searched == ["后来 刘若英"]
