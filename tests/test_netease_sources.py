import json

import pytest

from bilitune import netease, sources
from bilitune.interactive import classify
from bilitune.playlist import PlaylistError

# 结构取自 2026-11-29 真实接口（热歌榜），删减字段；第 3 首只在 trackIds 中，需要补查
DETAIL = json.dumps({
    "code": 200,
    "playlist": {
        "name": "热歌榜",
        "tracks": [
            {"id": 1, "name": "海屿你", "ar": [{"name": "马也_Crabbit"}], "dt": 295940},
            {"id": 2, "name": "我不难过 (Live)", "ar": [{"name": "孙燕姿"}, {"name": "某人"}], "dt": 320400},
        ],
        "trackIds": [{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}],
    },
}, ensure_ascii=False)
SONGS = json.dumps({"songs": [
    {"id": 4, "name": "第四首", "artists": [{"name": "歌手四"}], "duration": 200000},
    {"id": 3, "name": "降温", "artists": [{"name": "Zzh"}], "duration": 199229},
]}, ensure_ascii=False)


def test_parse_detail_and_missing_ids():
    name, es, missing = netease.parse_detail(DETAIL)
    assert name == "热歌榜" and missing == [3, 4]
    assert es[0].raw == "海屿你 - 马也_Crabbit" and es[0].query == "海屿你 马也_Crabbit"
    assert es[0].expected_duration == pytest.approx(295.94)
    assert es[1].query == "我不难过 孙燕姿"  # 去掉 (Live)，只用第一位歌手


def test_load_fills_missing_tracks_in_original_order():
    calls = []

    def fetch(url, referer=None):
        calls.append(url)
        return url, (DETAIL if "playlist/detail" in url else SONGS)

    pid, name, es = netease.load("https://music.163.com/#/playlist?id=3778678", fetch)
    assert pid == "3778678"
    assert [e.raw.split(" - ")[0] for e in es] == ["海屿你", "我不难过 (Live)", "降温", "第四首"]
    assert "ids=[3,4]" in calls[1]


@pytest.mark.parametrize(
    "url",
    [
        "https://music.163.com/#/playlist?id=3778678",
        "https://music.163.com/playlist?id=3778678&userid=1",
        "https://y.music.163.com/m/playlist?id=3778678&uct2=x",
        "https://music.163.com/#/my/m/music/playlist?id=3778678",
    ],
)
def test_playlist_id_forms(url):
    assert netease.playlist_id(url, fetch=lambda u, referer=None: pytest.fail("不应联网")) == "3778678"


def test_short_link_followed_and_foreign_redirect_rejected():
    assert netease.playlist_id("https://163cn.tv/abc", lambda u, referer=None: ("https://y.music.163.com/m/playlist?id=42", "")) == "42"
    with pytest.raises(PlaylistError):
        netease.playlist_id("https://163cn.tv/abc", lambda u, referer=None: ("https://evil.example/?id=1", ""))


def test_song_link_and_private_playlist_errors():
    with pytest.raises(PlaylistError, match="不是歌单"):
        netease.playlist_id("https://music.163.com/#/song?id=1", lambda u, referer=None: ("", ""))
    with pytest.raises(PlaylistError, match="私密"):
        netease.parse_detail('{"code": 401}')
    with pytest.raises(PlaylistError, match="无法解析"):
        netease.parse_detail("<html>")


def test_sources_extract_from_share_text():
    share = "分享歌单: 热歌榜 https://163cn.tv/abc12 (来自@网易云音乐)"
    assert sources.extract(share) == "https://163cn.tv/abc12"
    assert sources.match(share).label == "网易云音乐"
    assert sources.match("https://c6.y.qq.com/base/fcgi-bin/u?__=x").label == "QQ 音乐"
    assert sources.match("https://www.bilibili.com/video/BV1X24y1A7MU") is None
    assert sources.match("https://evil-music.163.com.example/playlist?id=1") is None


def test_sources_load_uses_prefixed_key(monkeypatch):
    monkeypatch.setattr(sources, "SOURCES", [sources.Source("netease", "网易云音乐", netease.is_link,
                                                             lambda u: ("9", "名", []))])
    key, name, es, src = sources.load("https://music.163.com/#/playlist?id=9")
    assert key == "netease:9" and src.key == "netease"


@pytest.mark.parametrize(
    "text,kind",
    [
        ("分享歌单: 热歌榜 https://163cn.tv/abc12 (来自@网易云音乐)", "playlist"),
        ("https://music.163.com/#/playlist?id=3778678", "playlist"),
        ("后来 - 刘若英\n稻香 周杰伦\n", "lines"),
        ("BV1X24y1A7MU\nBV1Vk4y1W7xa", "videos"),
        ("\n天若有情\n", "search"),
    ],
)
def test_classify_new_inputs(text, kind):
    assert classify(text).kind == kind


@pytest.mark.network
def test_real_netease_playlist():
    pid, name, es = netease.load("https://music.163.com/#/playlist?id=3778678")
    assert pid == "3778678" and len(es) > 10
