import pytest
from typer.testing import CliRunner

from bilitune import downloader, process
from bilitune import search as s
from bilitune.cli import app
from bilitune.search import Candidate

SEP = "\x1f"


def line(*fields):
    return SEP.join(str(f) for f in fields)


# 2026-11-29 真实搜索“天若有情 A-Lin”得到的候选（顺序为 B 站原始顺序）
REAL_TIANRUO = [
    Candidate("BV19z4y1b7Ks", "【Hi-Res无损】A-Lin-天若有情「天若有情亦无情 爱到最后要分离」动态歌词", "索性自挂东南枝", 257.45, 2404572),
    Candidate("BV1EN411U7mo", "天若有情ALin伴奏合拍天若有情ALin你唱歌能打多少分", "水桥晓红", 60.371, 7031),
    Candidate("BV1Mj411C7SP", "天若有情-A_Lin黄丽玲【歌词排版】天若有情亦无情 万丈红尘我等你", "後來MrNuo", 257.407, 8192),
    Candidate("BV1Ht4F6ME5W", "【左右双声道】天若有情 希林娜依高&姚晓棠 和声分离", "缺馨燕儿", 259.8, 748),
    Candidate("BV1gN411H793", "【单循推荐】《天若有情》“天若有情亦无情，爱到最后要分离”（无损音质）", "蜗牛不知道-", 3404.051, 256082),
]


@pytest.mark.parametrize(
    "q,expected",
    [
        ("天若有情 A-Lin", ["天若有情", "alin"]),
        ("不朽 - 音频怪物", ["不朽", "音频怪物"]),
        ("G.E.M. 光年之外", ["gem", "光年之外"]),
        ("ＡＢＣ　歌", ["abc", "歌"]),  # 全角
        ("  ", []),
    ],
)
def test_query_tokens(q, expected):
    assert s.query_tokens(q) == expected


def test_parse_search_output_is_defensive():
    out = "\n".join([
        "WARNING: noise",
        line("BV19z4y1b7Ks", "歌", "UP", "257.45", "2404572"),
        line("BV19z4y1b7Ks", "重复", "UP", "1", "1"),          # 重复 id
        line("BV1Mj411C7SP", "歌2", "NA", "NA", "NA"),          # 缺字段
        line("av123", "非 BV", "UP", "1", "1"),
        "BV1Ht4F6ME5W" + SEP + "字段不够",
        line("BV1Ht4F6ME5W", "标题\t含制表符", "UP", "inf", "12.0"),
    ])
    got = s.parse_search_output(out)
    assert [c.video_id for c in got] == ["BV19z4y1b7Ks", "BV1Mj411C7SP", "BV1Ht4F6ME5W"]
    assert got[1].uploader == "" and got[1].duration is None and got[1].view_count is None
    assert got[2].duration is None and got[2].view_count == 12


def test_real_results_rank_original_first():
    ranked = s.rank("天若有情 A-Lin", REAL_TIANRUO)
    assert ranked[0].candidate.video_id == "BV19z4y1b7Ks"
    bottom = {r.candidate.video_id for r in ranked[-3:]}
    assert bottom == {"BV1EN411U7mo", "BV1Ht4F6ME5W", "BV1gN411H793"}  # 伴奏 / 和声分离 / 一小时循环


@pytest.mark.parametrize(
    "title,reason",
    [
        ("奥特曼版《孤勇者》", "改编版本"),
        ("孤勇者 钢琴版", "钢琴"),
        ("孤勇者 翻唱", "翻唱"),
        ("孤勇者【伴奏】", "伴奏"),
    ],
)
def test_adaptations_are_penalized(title, reason):
    orig = s.score("孤勇者", Candidate("BV1aaaaaaaaa", "孤勇者", "", 256, 10000))
    alt = s.score("孤勇者", Candidate("BV1bbbbbbbbb", title, "", 256, 10000))
    assert alt.score < orig.score
    assert any(reason in r for r in alt.reasons)


def test_word_in_query_is_not_penalized():
    r = s.score("孤勇者 伴奏", Candidate("BV1aaaaaaaaa", "孤勇者【伴奏】", "", 256, 100))
    assert not any("伴奏" in x for x in r.reasons)


def test_ok_versions_not_penalized():
    r = s.score("孤勇者", Candidate("BV1aaaaaaaaa", "孤勇者（完整版）", "", 256, 100))
    assert not any("改编" in x for x in r.reasons)


def test_expected_duration_prefers_close_match():
    a = Candidate("BV1aaaaaaaaa", "歌 歌手", "", 200, 1000)
    b = Candidate("BV1bbbbbbbbb", "歌 歌手", "", 260, 1000)
    assert s.rank("歌 歌手", [a, b], expected_duration=258)[0].candidate is b


def test_irrelevant_results_are_not_confident():
    res = s.SearchResult("天若有情 A-Lin", s.rank("天若有情 A-Lin", [Candidate("BV1aaaaaaaaa", "完全无关的视频", "x", 30, 5)]))
    assert not res.confident


# ---- search() 的外部进程行为 ----

def fake_runner(results):
    calls = []

    def run(args, timeout=None):
        calls.append(args)
        return results[min(len(calls) - 1, len(results) - 1)]

    run.calls = calls
    return run


def pr(stdout="", stderr="", code=0, error=None):
    return process.ProcessResult(("x",), code, stdout, stderr, error)


def test_search_command_shape():
    run = fake_runner([pr(line("BV19z4y1b7Ks", "天若有情 A-Lin", "u", 257, 10))])
    s.search("天若有情 A-Lin", limit=3, extra_args=["--cookies-from-browser", "chrome"], runner=run, sleep=lambda d: None)
    args = run.calls[0]
    assert "--ignore-config" in args and "--no-playlist" in args
    assert args[-1] == "bilisearch3:天若有情 A-Lin"
    assert args.index("--cookies-from-browser") < len(args) - 1


def test_412_is_retried_with_delays_then_succeeds():
    slept = []
    run = fake_runner([
        pr(stderr="ERROR: q: Unable to download JSON metadata: HTTP Error 412: Precondition Failed", code=1),
        pr(line("BV19z4y1b7Ks", "天若有情 A-Lin", "u", 257, 10)),
    ])
    res = s.search("天若有情 A-Lin", runner=run, sleep=slept.append)
    assert res.failure is None and res.best.candidate.video_id == "BV19z4y1b7Ks"
    assert slept == [5.0]


def test_412_gives_up_after_retries():
    slept = []
    run = fake_runner([pr(stderr="ERROR: HTTP Error 412: Precondition Failed", code=1)])
    res = s.search("x", runner=run, sleep=slept.append)
    assert res.failure is downloader.FailureKind.RATE_LIMITED
    assert slept == [5.0, 15.0] and len(run.calls) == 3


def test_other_errors_are_not_retried():
    run = fake_runner([pr(stderr="ERROR: Unable to download webpage: timed out", code=1)])
    res = s.search("x", runner=run, sleep=lambda d: pytest.fail("不应重试"))
    assert res.failure is downloader.FailureKind.NETWORK and len(run.calls) == 1


def test_no_results_and_bad_input():
    assert s.search("x", runner=fake_runner([pr("")]), sleep=lambda d: None).ranked == []
    assert s.search("   ").failure is downloader.FailureKind.UNSUPPORTED
    env = s.search("x", runner=fake_runner([pr(error="找不到程序：python", code=None)]), sleep=lambda d: None)
    assert env.failure is downloader.FailureKind.ENVIRONMENT


# ---- CLI ----

@pytest.fixture
def cli_env(monkeypatch, tmp_path):
    monkeypatch.setenv("BILITUNE_DATA_DIR", str(tmp_path / "data"))
    downloaded = []

    def fake_download(ref, out_dir, fmt, on_progress=None, extra_args=None):
        downloaded.append(ref.video_id)
        return downloader.DownloadResult(ref, True, files=[tmp_path / f"{ref.video_id}.mp3"])

    monkeypatch.setattr(downloader, "download", fake_download)
    return downloaded


def _patch_search(monkeypatch, cands, query="天若有情 A-Lin"):
    monkeypatch.setattr(s, "search", lambda q, **kw: s.SearchResult(q, s.rank(q, cands)))


def test_cli_search_auto_downloads_best(monkeypatch, cli_env, tmp_path):
    _patch_search(monkeypatch, REAL_TIANRUO)
    r = CliRunner().invoke(app, ["search", "天若有情", "A-Lin", "-o", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert cli_env == ["BV19z4y1b7Ks"] and "自动选择" in r.output


def test_cli_search_low_confidence_does_not_download(monkeypatch, cli_env, tmp_path):
    _patch_search(monkeypatch, [Candidate("BV1aaaaaaaaa", "完全无关", "x", 30, 1)])
    r = CliRunner().invoke(app, ["search", "天若有情", "-o", str(tmp_path)])
    assert r.exit_code == 1 and cli_env == []


def test_cli_search_list_and_pick(monkeypatch, cli_env, tmp_path):
    _patch_search(monkeypatch, REAL_TIANRUO)
    assert CliRunner().invoke(app, ["search", "天若有情 A-Lin", "--list"]).exit_code == 0
    assert cli_env == []
    r = CliRunner().invoke(app, ["search", "天若有情 A-Lin", "--pick", "-o", str(tmp_path)], input="2\n")
    assert r.exit_code == 0 and cli_env == [s.rank("天若有情 A-Lin", REAL_TIANRUO)[1].candidate.video_id]
    r = CliRunner().invoke(app, ["search", "天若有情 A-Lin", "--pick", "-o", str(tmp_path)], input="0\n")
    assert r.exit_code == 0 and len(cli_env) == 1


@pytest.mark.network
def test_real_search_finds_original():
    res = s.search("天若有情 A-Lin", limit=5)
    if res.failure is downloader.FailureKind.RATE_LIMITED:
        pytest.skip("B 站 412 限流")
    assert res.confident and "天若有情" in res.best.candidate.title


# 2026-11-29 用 QQ 音乐歌单实测时自动选错的两个例子
def test_drum_score_video_is_not_chosen():
    cands = [
        Candidate("BV1jWBqYvEDq", "租购【薛之谦】动态鼓谱", "鼓谱up", 270, 50000),
        Candidate("BV16a4zeBEL6", "薛之谦《租购》百万豪装录音棚大声听【Hi-res】", "JLRS-LeoFM", 257, 40000),
    ]
    assert s.rank("租购 薛之谦", cands, expected_duration=270)[0].candidate.video_id == "BV16a4zeBEL6"


def test_game_instrument_cover_and_live_are_not_confident():
    cands = [
        Candidate("BV143411j7fz", "【sky光遇】海阔天空 beyond 光遇琴谱超长超还原完整版 sky studio 语瞳原创", "Sky光遇琴谱_瞳", 313.8, 89023),
        Candidate("BV1a6T9zgEw1", "【罕见完整版】BEYOND《海阔天空》1993 劲歌金曲 黄家驹神级现场", "thebards", 228.2, 6486),
    ]
    res = s.SearchResult("海阔天空 BEYOND", s.rank("海阔天空 BEYOND", cands, expected_duration=239))
    assert not res.confident  # 没有原版录音时应当询问用户，而不是自信地选错


def test_calculator_performance_is_penalized():
    r = s.score("海屿你 马也_Crabbit", Candidate("BV1aaaaaaaaa", "计算器弹奏 海屿你 马也_Crabbit", "", 77, 700))
    assert any("弹奏" in x for x in r.reasons)
