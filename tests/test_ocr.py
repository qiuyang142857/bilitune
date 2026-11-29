import json
import shutil
import sys
from pathlib import Path

import pytest

from bilitune import ocr
from bilitune.ocr.layout import Box, clean_text, is_junk, to_song_lines

FIX = Path(__file__).parent / "fixtures"


def boxes_from_fixture():
    return [Box(o["text"], o["x"], o["y"], o["w"], o["h"]) for o in json.loads((FIX / "ocr_boxes_macos.json").read_text(encoding="utf-8"))]


def test_real_macos_output_becomes_song_list():
    """2026-11-29 macOS Vision 对 fixtures/playlist_screenshot.png 的真实输出（含识别错字“夜空中最亮星”）。"""
    assert to_song_lines(boxes_from_fixture()) == [
        "海阔天空 - BEYOND", "稻香 - 周杰伦", "Kiss the Rain - Yiruma", "起风了 - 买辣椒也用券", "夜空中最亮星 - 逃跑计划",
    ]


def test_real_windows_output_pairs_by_spacing():
    """2026-11-29 CI 上 Windows OCR（zh-Hans-CN）对同一截图的真实输出：字高受 VIP/SQ 标记影响无法区分歌名/歌手，
    靠行距配对；“-”被识别成“一”，VIP 标记被识别成“〔 刁”。"""
    bs = [Box(o["text"], o["x"], o["y"], o["w"], o["h"])
          for o in json.loads((FIX / "ocr_boxes_windows.json").read_text(encoding="utf-8"))]
    lines = to_song_lines(bs)
    assert lines[:3] == ["海阔天空 - BEYOND", "稻香 - 周杰伦", "Ki ss the Rain - Yiruma"]
    assert lines[4] == "夜空中最亮的星 - 逃跑计划" and len(lines) == 5


def test_evenly_spaced_single_lines_are_not_paired():
    bs = [Box(f"歌{i} - 歌手{i}", 0.1, 0.1 * i, 0.5, 0.04) for i in range(1, 7)]
    assert to_song_lines(bs) == [f"歌{i} - 歌手{i}" for i in range(1, 7)]


@pytest.mark.parametrize(
    "raw,clean",
    [
        ("海 阔 天 空", "海阔天空"),                 # Windows OCR 在汉字间插空格
        ("Kiss the Rain", "Kiss the Rain"),         # 英文空格保留
        ("SQ］买辣椒也用券", "买辣椒也用券"),           # 音质标记
        ("VIP BEYOND - 乐与怒", "BEYOND - 乐与怒"),
        ("稻香 03:43", "稻香"),
        ("> 播放全部", "播放全部"),                   # tesseract 把 ▶ 识别成 >
        (", 稻香", "稻香"),
        ("-乐与怒", "乐与怒"),
    ],
)
def test_clean_text(raw, clean):
    assert clean_text(raw) == clean


@pytest.mark.parametrize("t", ["03:59", "1", "▶ 播放全部", "共5首", "共 32 首", "VIP", "SQ", "随机播放", "·"])
def test_junk(t):
    assert is_junk(clean_text(t)) or clean_text(t) == ""


def test_single_size_list_keeps_each_line():
    """一行一首（“歌名 - 歌手”同字号）的列表：不配对。"""
    bs = [Box(f"歌{i} - 歌手{i}", 0.1, 0.1 * i, 0.5, 0.04) for i in range(1, 6)]
    assert to_song_lines(bs) == [f"歌{i} - 歌手{i}" for i in range(1, 6)]


def test_title_and_artist_on_same_row_are_joined():
    bs = [Box("后来", 0.1, 0.2, 0.2, 0.04), Box("刘若英", 0.5, 0.205, 0.2, 0.035), Box("05:40", 0.85, 0.2, 0.1, 0.03),
          Box("稻香", 0.1, 0.3, 0.2, 0.04), Box("周杰伦", 0.5, 0.305, 0.2, 0.035)]
    assert to_song_lines(bs) == ["后来 - 刘若英", "稻香 - 周杰伦"]


def test_close_fragments_on_same_row_join_with_space():
    bs = [Box("Kiss the", 0.1, 0.2, 0.15, 0.04), Box("Rain", 0.26, 0.2, 0.08, 0.04)]
    assert to_song_lines(bs) == ["Kiss the Rain"]


def test_windows_style_spaced_chinese_with_pairs():
    bs = [Box("海 阔 天 空", 0.1, 0.10, 0.3, 0.05), Box("BEYOND - 乐 与 怒", 0.1, 0.16, 0.4, 0.035),
          Box("稻 香", 0.1, 0.25, 0.2, 0.05), Box("周 杰 伦", 0.1, 0.31, 0.2, 0.035)]
    assert to_song_lines(bs) == ["海阔天空 - BEYOND", "稻香 - 周杰伦"]


@pytest.mark.parametrize(
    "sub,artist",
    [("周杰伦一魔杰座", "周杰伦"), ("逃跑计划一世界", "逃跑计划"), ("BEYOND 一乐与怒", "BEYOND"),
     ("〔 刁 BEYOND 一乐与怒", "BEYOND"), ("G.E.M. 邓紫棋", "G.E.M. 邓紫棋"),
     ("王一博", "王一博"), ("李一桐 - 专辑", "李一桐"), ("Yiruma", "Yiruma")],
)
def test_artist_part_handles_windows_dash_as_yi(sub, artist):
    from bilitune.ocr.layout import _artist_part
    assert _artist_part(sub) == artist


def test_only_junk_gives_nothing():
    assert to_song_lines([Box("播放全部", 0, 0, 0.3, 0.04), Box("03:59", 0.8, 0.1, 0.1, 0.03)]) == []


def test_parse_tesseract_tsv():
    head = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = [head,
            "1\t1\t0\t0\t0\t0\t0\t0\t1000\t2000\t-1\t",
            "5\t1\t1\t1\t1\t1\t100\t200\t80\t40\t95\tKiss",
            "5\t1\t1\t1\t1\t2\t190\t200\t60\t40\t95\tthe",
            "5\t1\t1\t1\t2\t1\t100\t260\t120\t25\t90\tYiruma",
            "5\t1\t1\t1\t3\t1\t100\t300\t50\t25\t90\t "]
    bs = ocr.parse_tesseract_tsv("\n".join(rows))
    assert [b.text for b in bs] == ["Kiss the", "Yiruma"]
    assert bs[0].x == pytest.approx(0.1) and bs[0].h == pytest.approx(0.02)
    assert ocr.parse_tesseract_tsv("garbage") == []


@pytest.mark.parametrize(
    "head,ok",
    [(b"\x89PNG\r\n\x1a\n" + b"\0" * 8, True), (b"\xff\xd8\xff\xe0" + b"\0" * 12, True), (b"GIF89a" + b"\0" * 10, True),
     (b"\0\0\0\x18ftypheic" + b"\0" * 4, True), (b"RIFF\0\0\0\0WEBPVP8 ", True), (b"not an image....", False), (b"", False)],
)
def test_looks_like_image(head, ok):
    assert ocr.looks_like_image(head) is ok


def test_recognize_rejects_bad_files(tmp_path):
    assert "找不到" in ocr.recognize(tmp_path / "nope.png").error
    fake = tmp_path / "fake.png"
    fake.write_bytes(b"not an image at all")
    assert "不是图片" in ocr.recognize(fake).error


def _ocr_ready() -> bool:
    ok, _ = ocr.available()
    if sys.platform.startswith("linux"):
        return ok and bool(shutil.which("tesseract"))
    return ok


@pytest.mark.integration
@pytest.mark.skipif(not _ocr_ready(), reason="本机没有可用的系统文字识别")
def test_real_ocr_on_fixture():
    """集成：用本机系统文字识别处理测试截图。"""
    res = ocr.recognize(FIX / "playlist_screenshot.png")
    if not res.ok and ("中文语言包" in res.error or "识别语言" in res.error):
        pytest.skip(res.error)  # 例如 CI 的英文 Windows / 未装中文包的 tesseract
    assert res.ok, res.error
    joined = "\n".join(res.lines)
    assert "Yiruma" in joined
    if sys.platform == "darwin":
        assert "稻香 - 周杰伦" in res.lines, res.lines  # macOS：歌名与歌手配对（已实测）
        assert "Kiss the Rain - Yiruma" in res.lines
    elif "zh" in res.engine:
        # Windows 中文 OCR（CI 实测）：按行距配对歌名与歌手
        assert "稻香 - 周杰伦" in res.lines and "海阔天空 - BEYOND" in res.lines, res.lines
    elif "chi_sim" in res.engine:
        # tesseract 的行高不稳定、偶尔漏行，歌名/歌手配对只能尽力而为；至少中文歌名要识别正确
        assert "海阔天空" in joined and "稻香" in joined, res.lines


def test_windows_script_has_no_case_insensitive_variable_clash():
    """PowerShell 变量名不区分大小写：CI 实测 $W（图片宽度）被循环变量 $w 覆盖，导致除法报错。"""
    import re

    text = (Path(ocr.__file__).parent / "windows_ocr.ps1").read_text(encoding="ascii")
    names = re.findall(r"\$([A-Za-z_]\w*)", text)
    by_lower = {}
    for n in names:
        by_lower.setdefault(n.lower(), set()).add(n)
    clashes = {k: v for k, v in by_lower.items() if len(v) > 1}
    assert not clashes, f"大小写不同的同名变量：{clashes}"


def test_windows_script_is_ascii_only():
    """Windows PowerShell 5.1 按系统旧代码页读取无 BOM 脚本：出现中文会让脚本语法损坏（CI 实测 ParserError）。"""
    data = (Path(ocr.__file__).parent / "windows_ocr.ps1").read_bytes()
    assert all(b < 128 for b in data), "windows_ocr.ps1 必须只含 ASCII"
