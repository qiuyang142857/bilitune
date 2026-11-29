import pytest

from bilitune.inputs import InputError, VideoRef, parse_video


@pytest.mark.parametrize(
    "text,expected",
    [
        ("BV1X24y1A7MU", VideoRef("BV1X24y1A7MU")),
        ("  BV1X24y1A7MU \n", VideoRef("BV1X24y1A7MU")),
        ("bv1X24y1A7MU", VideoRef("BV1X24y1A7MU")),
        ("av170001", VideoRef("av170001")),
        ("AV170001", VideoRef("av170001")),
        # 用户实际粘贴的形式：带尾斜杠与跟踪参数
        ("https://www.bilibili.com/video/BV1Vk4y1W7xa/?spm_id_from=333.337.search-card.all.click&vd_source=abc",
         VideoRef("BV1Vk4y1W7xa")),
        ("https://www.bilibili.com/video/BV1X24y1A7MU?spm_id_from=333.788.videopod.sections&vd_source=abc",
         VideoRef("BV1X24y1A7MU")),
        ("https://www.bilibili.com/video/BV1X24y1A7MU?p=3&vd_source=abc", VideoRef("BV1X24y1A7MU", 3)),
        ("https://m.bilibili.com/video/BV1X24y1A7MU", VideoRef("BV1X24y1A7MU")),
        ("www.bilibili.com/video/av170001/", VideoRef("av170001")),
        ("http://bilibili.com/video/BV1X24y1A7MU#reply", VideoRef("BV1X24y1A7MU")),
        ("<https://www.bilibili.com/video/BV1X24y1A7MU>", VideoRef("BV1X24y1A7MU")),
    ],
)
def test_parse_video(text, expected):
    assert parse_video(text) == expected


def test_url_strips_tracking_and_keeps_part():
    assert VideoRef("BV1X24y1A7MU").url == "https://www.bilibili.com/video/BV1X24y1A7MU"
    assert VideoRef("BV1X24y1A7MU", 2).url == "https://www.bilibili.com/video/BV1X24y1A7MU?p=2"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "hello",
        "BV123",  # 太短
        "BV1X24y1A7MUX",  # 太长
        "https://www.youtube.com/watch?v=abc",
        "https://evil.example/video/BV1X24y1A7MU",
        "https://www.bilibili.com/",  # 不是视频页
        "https://space.bilibili.com/123/favlist?fid=1",  # 收藏夹不走单视频入口
        "https://www.bilibili.com/video/BV1X24y1A7MU?p=0",
        "https://www.bilibili.com/video/BV1X24y1A7MU?p=abc",
        "https://天若有情？",          # 全角字符主机名：urlsplit 会抛 ValueError
        "www.天若有情？.com/video/BV1X24y1A7MU",
    ],
)
def test_parse_video_rejects(text):
    with pytest.raises(InputError):
        parse_video(text)


def test_short_link_is_resolved_with_injected_resolver():
    seen = []

    def fake(url):
        seen.append(url)
        return "https://www.bilibili.com/video/BV1X24y1A7MU?p=2&share_source=copy"

    assert parse_video("https://b23.tv/abcd123", resolve_short=fake) == VideoRef("BV1X24y1A7MU", 2)
    assert seen == ["https://b23.tv/abcd123"]


def test_short_link_resolving_to_non_bilibili_is_rejected():
    with pytest.raises(InputError):
        parse_video("b23.tv/x", resolve_short=lambda u: "https://evil.example/")


def test_short_link_redirect_loop_is_stopped():
    with pytest.raises(InputError):
        parse_video("https://b23.tv/x", resolve_short=lambda u: "https://b23.tv/y")
