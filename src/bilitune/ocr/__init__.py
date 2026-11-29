"""截图文字识别（OCR）：只用系统自带能力，不联网、不上传、不需要 AI API。

- macOS：Vision 框架（通过 osascript 运行 JXA 脚本），支持中英文。
- Windows 10/11：系统自带 Windows.Media.Ocr（Windows PowerShell 5.1）；中文需要系统装有中文语言（中文版 Windows 默认有）。
- Linux：若安装了 tesseract（及 chi_sim 语言包）则使用，否则提示不支持。

识别结果只是草稿：由界面放进输入框，用户确认后才开始搜索下载。
"""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from bilitune import process
from bilitune.ocr.layout import Box, to_song_lines

MAX_IMAGE_BYTES = 12 * 1024 * 1024
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".heic", ".bmp", ".gif", ".tif", ".tiff", ".webp")


@dataclass
class OcrResult:
    ok: bool
    engine: str = ""
    lines: list[str] = field(default_factory=list)   # 整理后的“歌名 - 歌手”
    raw: list[str] = field(default_factory=list)     # 识别出的原始文字（调试/兜底用）
    boxes: list[Box] = field(default_factory=list)   # 原始文字块（含位置与字高，用于调整排版规则）
    error: str = ""


def _script(name: str) -> Path:
    return Path(str(resources.files("bilitune.ocr").joinpath(name)))


def _boxes_from_json(items) -> list[Box]:
    out = []
    for o in items or []:
        try:
            out.append(Box(str(o["text"]), float(o["x"]), float(o["y"]), float(o["w"]), float(o["h"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _macos(path: Path) -> tuple[list[Box], str]:
    res = process.run(["osascript", "-l", "JavaScript", str(_script("macos_vision.js")), str(path)], timeout=60)
    if not res.ok:
        raise RuntimeError(f"macOS 文字识别失败（{res.describe_failure()}）")
    data = json.loads(res.stdout or "[]")
    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(data["error"])
    return _boxes_from_json(data), "macOS Vision"


def _windows(path: Path) -> tuple[list[Box], str]:
    ps = shutil.which("powershell") or shutil.which("powershell.exe")
    if not ps:
        raise RuntimeError("找不到 Windows PowerShell")
    res = process.run([ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                       "-File", str(_script("windows_ocr.ps1")), str(path)], timeout=90)
    out = (res.stdout or "").strip()
    if not out:
        raise RuntimeError(f"Windows 文字识别失败（{res.describe_failure()}）")
    data = json.loads(out.splitlines()[-1])
    code = data.get("error_code")
    if code == "no_language":
        raise RuntimeError("这台电脑没有可用的文字识别语言。请在“设置 → 时间和语言 → 语言”中添加中文（简体）。")
    if code:
        raise RuntimeError(f"Windows 文字识别失败：{data.get('detail') or code}")
    lines = data.get("lines") or []
    if isinstance(lines, dict):  # ConvertTo-Json 对单个元素不输出数组
        lines = [lines]
    return _boxes_from_json(lines), f"Windows OCR（{data.get('lang', '')}）"


def _tesseract(path: Path) -> tuple[list[Box], str]:
    exe = shutil.which("tesseract")
    if not exe:
        raise RuntimeError("Linux 需要先安装 tesseract（以及中文语言包 tesseract-ocr-chi-sim）")
    langs_res = process.run([exe, "--list-langs"], timeout=20)
    have = set((langs_res.stdout or "").split())
    if not {"chi_sim", "chi_tra"} & have:
        raise RuntimeError("tesseract 缺少中文语言包，识别不了中文歌名。请安装 tesseract-ocr-chi-sim（或 brew install tesseract-lang）")
    langs = "+".join(l for l in ("chi_sim", "chi_tra", "eng") if l in have)
    res = process.run([exe, str(path), "stdout", "-l", langs, "tsv"], timeout=120)
    if not res.ok:
        raise RuntimeError(f"tesseract 识别失败（{res.describe_failure()}）")
    return parse_tesseract_tsv(res.stdout), f"Tesseract（{langs}）"


def parse_tesseract_tsv(tsv: str) -> list[Box]:
    """tesseract TSV（逐词）→ 逐行文字块，坐标归一化到 0–1。"""
    rows = [ln.split("\t") for ln in tsv.splitlines()]
    if not rows or rows[0][:1] != ["level"]:
        return []
    head = rows[0]
    idx = {k: head.index(k) for k in ("level", "block_num", "par_num", "line_num", "left", "top", "width", "height", "conf", "text")}
    page_w = page_h = 0.0
    lines: dict[tuple, list] = {}
    for r in rows[1:]:
        if len(r) < len(head):
            continue
        if r[idx["level"]] == "1":
            page_w, page_h = float(r[idx["width"]]), float(r[idx["height"]])
        if r[idx["level"]] != "5" or not r[idx["text"]].strip():
            continue
        key = (r[idx["block_num"]], r[idx["par_num"]], r[idx["line_num"]])
        lines.setdefault(key, []).append(r)
    if not page_w or not page_h:
        return []
    out = []
    for words in lines.values():
        xs = [float(w[idx["left"]]) for w in words]
        ys = [float(w[idx["top"]]) for w in words]
        x2 = [float(w[idx["left"]]) + float(w[idx["width"]]) for w in words]
        y2 = [float(w[idx["top"]]) + float(w[idx["height"]]) for w in words]
        text = " ".join(w[idx["text"]] for w in words)
        out.append(Box(text, min(xs) / page_w, min(ys) / page_h, (max(x2) - min(xs)) / page_w, (max(y2) - min(ys)) / page_h))
    return out


def looks_like_image(head: bytes) -> bool:
    """按文件头判断是否图片（PNG/JPEG/GIF/BMP/TIFF/WEBP/HEIC），避免把非图片交给系统识别导致崩溃。"""
    return (
        head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff") or head[:6] in (b"GIF87a", b"GIF89a")
        or head.startswith(b"BM") or head[:4] in (b"II*\x00", b"MM\x00*")
        or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
        or (head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"heim", b"heis", b"avif"))
    )


def available() -> tuple[bool, str]:
    if sys.platform == "darwin":
        return bool(shutil.which("osascript")), "macOS Vision"
    if sys.platform == "win32":
        return bool(shutil.which("powershell") or shutil.which("powershell.exe")), "Windows OCR"
    return bool(shutil.which("tesseract")), "Tesseract"


def recognize(path: Path) -> OcrResult:
    path = Path(path)
    try:
        if not path.is_file():
            return OcrResult(False, error="找不到图片文件")
        if path.stat().st_size > MAX_IMAGE_BYTES:
            return OcrResult(False, error="图片太大（上限 12 MB）")
        with path.open("rb") as f:
            if not looks_like_image(f.read(16)):
                return OcrResult(False, error="这不是图片文件（支持 PNG、JPG、HEIC 等截图格式）")
        if sys.platform == "darwin":
            boxes, engine = _macos(path)
        elif sys.platform == "win32":
            boxes, engine = _windows(path)
        else:
            boxes, engine = _tesseract(path)
    except (RuntimeError, ValueError, OSError) as exc:
        return OcrResult(False, error=str(exc))
    raw = [b.text for b in sorted(boxes, key=lambda b: (round(b.y, 3), b.x))]
    lines = to_song_lines(boxes)
    if not lines:
        return OcrResult(False, engine, raw=raw, boxes=boxes, error="没有识别出歌名。请截取歌单列表部分，或换一张更清晰的截图。")
    return OcrResult(True, engine, lines, raw, boxes=boxes)
