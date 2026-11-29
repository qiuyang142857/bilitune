import pytest

from bilitune import playlist as pl
from bilitune import process
from bilitune.inputs import VideoRef


def test_txt_parsing_mixes_songs_and_links():
    text = """# 注释
后来 - 刘若英

https://www.bilibili.com/video/BV1X24y1A7MU?vd_source=x
  稻香 周杰伦  
BV1Vk4y1W7xa
A-Lin - 天若有情
https://www.youtube.com/watch?v=x
"""
    es = pl.parse_txt(text)
    assert [e.raw for e in es][:2] == ["后来 - 刘若英", "https://www.bilibili.com/video/BV1X24y1A7MU?vd_source=x"]
    assert es[0].query == "后来 刘若英" and es[0].ref is None
    assert es[1].ref == VideoRef("BV1X24y1A7MU")
    assert es[2].query == "稻香 周杰伦"
    assert es[3].ref == VideoRef("BV1Vk4y1W7xa")
    assert es[4].query == "A-Lin 天若有情"  # 艺名内的横线保留
    assert es[5].ref is None  # 非 B 站链接当作歌名，不会崩溃


@pytest.mark.parametrize(
    "text,expected",
    [("257", 257.0), ("4:17", 257.0), ("1:02:03", 3723.0), ("", None), ("abc", None), ("0", None), ("-3", None), ("1:2:3:4", None)],
)
def test_parse_duration(text, expected):
    assert pl.parse_duration(text) == expected


def test_csv_with_chinese_headers_and_optional_columns():
    text = "歌名,歌手,时长,链接\n后来,刘若英,5:40,\n,,,BV1X24y1A7MU\n不朽,音频怪物,,https://www.bilibili.com/video/BV1X24y1A7MU\n,,,\n只有歌手行,,,\n"
    es = pl.parse_csv(text)
    assert es[0].query == "后来 刘若英" and es[0].expected_duration == 340
    assert es[1].ref == VideoRef("BV1X24y1A7MU")
    assert es[2].ref and es[2].raw == "不朽 - 音频怪物"
    assert es[3].query == "只有歌手行"
    assert len(es) == 4


def test_csv_english_headers_semicolon():
    es = pl.parse_csv("title;artist\nHello;Adele\n")
    assert es[0].query == "Hello Adele"


def test_csv_without_header_is_rejected():
    with pytest.raises(pl.PlaylistError):
        pl.parse_csv("后来,刘若英\n稻香,周杰伦\n")


@pytest.mark.parametrize("enc", ["utf-8", "utf-8-sig", "gb18030"])
def test_file_encodings(tmp_path, enc):
    p = tmp_path / "歌单.csv"
    p.write_bytes("歌名,歌手\n后来,刘若英\n".encode(enc))
    assert pl.load_file(p)[0].query == "后来 刘若英"


def test_missing_file_error(tmp_path):
    with pytest.raises(pl.PlaylistError):
        pl.load_file(tmp_path / "nope.txt")


@pytest.mark.parametrize(
    "url,ok",
    [
        ("https://space.bilibili.com/84912/favlist?fid=1103407912&ftype=create", True),
        ("https://space.bilibili.com/84912/favlist?ftype=create&fid=1103407912", True),
        ("https://www.bilibili.com/medialist/detail/ml1103407912", True),
        ("https://www.bilibili.com/video/BV1X24y1A7MU", False),
        ("/tmp/歌单.txt", False),
    ],
)
def test_is_favlist(url, ok):
    assert pl.is_favlist(url) is ok


def _pr(stdout="", stderr="", code=0):
    return process.ProcessResult(("x",), code, stdout, stderr)


def test_load_favlist_parses_entries_and_skips_invalid():
    out = '{"_type":"playlist","title":"我的收藏","entries":[{"id":"BV1X24y1A7MU","title":"不朽"},{"id":"BV1Vk4y1W7xa"},{"id":"123"}]}'
    name, es = pl.load_favlist("https://space.bilibili.com/1/favlist?fid=2", runner=lambda a, timeout: _pr(out))
    assert name == "我的收藏"
    assert [e.ref.video_id for e in es] == ["BV1X24y1A7MU", "BV1Vk4y1W7xa"]


def test_private_favlist_error_is_explained():
    err = "ERROR: [bilibili:favlist] 2: This is a private favorites list. You need to log in as its owner"
    with pytest.raises(pl.PlaylistError, match="需要登录"):
        pl.load_favlist("https://space.bilibili.com/1/favlist?fid=2", runner=lambda a, timeout: _pr(stderr=err, code=1))


def test_clean_pasted_lines_from_app_copy():
    text = """播放全部
共 32 首
1. 海阔天空 - Beyond   04:00
2、租购 - 薛之谦 VIP
4) 起风了 - 买辣椒也用券 SQ
歌曲
时长
https://www.bilibili.com/video/BV1X24y1A7MU
1
2:05
"""
    assert pl.clean_pasted_lines(text).splitlines() == [
        "海阔天空 - Beyond", "租购 - 薛之谦", "起风了 - 买辣椒也用券", "https://www.bilibili.com/video/BV1X24y1A7MU",
    ]


def test_bare_numbers_only_stripped_when_whole_list_is_numbered():
    # 歌名本身以数字开头时不能误删
    assert pl.clean_pasted_lines("7 Years - Lukas Graham\n1999 - 张三\n稻香 - 周杰伦").splitlines() == [
        "7 Years - Lukas Graham", "1999 - 张三", "稻香 - 周杰伦"]
    numbered = "01 海阔天空 - Beyond\n02 租购 - 薛之谦\n03 侧脸 - 于果\n04 7 Years - Lukas Graham"
    assert pl.clean_pasted_lines(numbered).splitlines() == [
        "海阔天空 - Beyond", "租购 - 薛之谦", "侧脸 - 于果", "7 Years - Lukas Graham"]
