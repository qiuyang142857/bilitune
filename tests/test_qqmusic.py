import json

import pytest

from bilitune import qqmusic
from bilitune.playlist import PlaylistError

# 结构取自 2026-11-29 真实接口返回（已删减无关字段）
REAL_JSON = json.dumps({
    "code": 0, "subcode": 0,
    "cdlist": [{
        "dissname": "yao1415926",
        "songnum": 4,
        "songlist": [
            {"songname": "海阔天空", "singer": [{"name": "BEYOND"}], "interval": 239},
            {"songname": "清空", "singer": [{"name": "王忻辰"}, {"name": "苏星婕"}], "interval": 177},
            {"songname": "MOM (天空是蔚蓝色)", "singer": [{"name": "朵拉爱梦"}], "interval": 214},
            {"songname": "Kiss the Rain", "singer": [{"name": "李闰珉 (李闰珉)"}], "interval": 300},
            {"songname": "", "singer": []},
            {"songname": "无歌手", "singer": [], "interval": 0},
        ],
    }],
}, ensure_ascii=False)


def test_parse_real_structure():
    name, es = qqmusic.parse_playlist_json(REAL_JSON)
    assert name == "yao1415926"
    assert [e.raw for e in es] == ["海阔天空 - BEYOND", "清空 - 王忻辰/苏星婕", "MOM (天空是蔚蓝色) - 朵拉爱梦",
                                   "Kiss the Rain - 李闰珉 (李闰珉)", "无歌手"]
    assert es[0].query == "海阔天空 BEYOND" and es[0].expected_duration == 239
    assert es[1].query == "清空 王忻辰"          # 多位歌手只用第一位搜索
    assert es[2].query == "MOM 朵拉爱梦"         # 去掉括号附注
    assert es[3].query == "Kiss the Rain 李闰珉"
    assert es[4].expected_duration is None and es[4].ref is None


@pytest.mark.parametrize(
    "body,msg",
    [("not json", "无法解析"), ('{"code": -1}', "code -1"), ('{"code": 0, "cdlist": []}', "私密")],
)
def test_parse_errors(body, msg):
    with pytest.raises(PlaylistError, match=msg):
        qqmusic.parse_playlist_json(body)


@pytest.mark.parametrize(
    "url,pid",
    [
        ("https://i.y.qq.com/n2/m/share/details/taoge.html?ADTAG=pc_v17&channelId=10036163&id=9781175234&openinqqmusic=1", "9781175234"),
        ("https://y.qq.com/n/ryqq/playlist/9781175234", "9781175234"),
        ("https://y.qq.com/n/yqq/playlist/9781175234.html", "9781175234"),
    ],
)
def test_playlist_id_from_urls(url, pid):
    assert qqmusic.playlist_id(url, fetch=lambda u: pytest.fail("不应联网")) == pid


def test_short_link_is_followed():
    seen = []

    def fetch(u, referer=None):
        seen.append(u)
        return "https://i.y.qq.com/n2/m/share/details/taoge.html?id=9781175234", ""

    assert qqmusic.playlist_id("https://c6.y.qq.com/base/fcgi-bin/u?__=xUtTFmcDqmpo", fetch) == "9781175234"
    assert len(seen) == 1


def test_short_link_to_foreign_host_is_rejected():
    with pytest.raises(PlaylistError):
        qqmusic.playlist_id("https://c6.y.qq.com/base/fcgi-bin/u?__=x", lambda u, referer=None: ("https://evil.example/?id=1", ""))


def test_song_link_gives_helpful_error():
    with pytest.raises(PlaylistError, match="单曲"):
        qqmusic.playlist_id("https://i.y.qq.com/v8/playsong.html?songDetail=1", lambda u: ("", ""))


def test_is_qq_link():
    assert qqmusic.is_qq_link("https://c6.y.qq.com/base/fcgi-bin/u?__=xUtTFmcDqmpo")
    assert qqmusic.is_qq_link("https://y.qq.com/n/ryqq/playlist/1")
    assert not qqmusic.is_qq_link("https://www.bilibili.com/video/BV1X24y1A7MU")
    assert not qqmusic.is_qq_link("https://evil-y.qq.com.example/")


def test_load_sends_referer_and_uses_id():
    calls = []

    def fetch(u, referer=None):
        calls.append((u, referer))
        return u, REAL_JSON

    pid, name, es = qqmusic.load("https://y.qq.com/n/ryqq/playlist/9781175234", fetch)
    assert pid == "9781175234" and len(es) == 5
    assert "disstid=9781175234" in calls[0][0] and calls[0][1] == "https://y.qq.com/"


@pytest.mark.network
def test_real_qq_playlist():
    pid, name, es = qqmusic.load("https://c6.y.qq.com/base/fcgi-bin/u?__=xUtTFmcDqmpo")
    assert pid == "9781175234" and len(es) >= 1
