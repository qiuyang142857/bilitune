"""单个视频的音频下载：调用 yt-dlp，分类失败原因，并核实最终文件。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable

from bilitune import environment, process
from bilitune.inputs import VideoRef

AUDIO_FORMATS = ("mp3", "m4a")  # m4a：B 站原始音频为 AAC，直接封装、不重新编码

# 输出行前缀，用来从 yt-dlp 的混合输出中可靠地取出我们关心的信息
_FILE = "BTFILE\t"
_INFO = "BTINFO\t"
_PROG = "BTPROG\t"


class FailureKind(str, Enum):
    NETWORK = "网络错误"
    NOT_FOUND = "视频不存在或无法访问"
    COOKIES = "无法读取浏览器登录信息"
    LOGIN_REQUIRED = "需要登录才能访问"
    PAID = "需要付费或大会员"
    REGION = "地区限制"
    RATE_LIMITED = "B 站暂时拒绝了请求"
    UNSUPPORTED = "不支持的链接"
    EXTRACTOR = "无法解析该视频"
    FFMPEG = "音频转换失败"
    OUTPUT = "输出文件异常"
    ENVIRONMENT = "运行环境缺失"
    UNKNOWN = "未知错误"


_HINTS = {
    FailureKind.NETWORK: "请检查网络后重试。",
    FailureKind.NOT_FOUND: "请确认链接是否正确、视频是否仍然公开。",
    FailureKind.COOKIES: "请运行 bilitune login --status 查看原因；Chrome/Edge 弹出钥匙串授权时请点“允许”。",
    FailureKind.LOGIN_REQUIRED: "请先在浏览器登录 B 站，再运行 bilitune login 设置；本工具只能下载你的账号有权访问的内容。",
    FailureKind.PAID: "BiliTune 不支持付费或会员内容。",
    FailureKind.REGION: "该视频在当前地区不可用。",
    FailureKind.RATE_LIMITED: "请过几分钟再试，并减少连续下载的数量。",
    FailureKind.UNSUPPORTED: "请粘贴 bilibili.com/video/BV… 形式的链接。",
    FailureKind.EXTRACTOR: "请确认视频号正确；若无误，可能需要更新 yt-dlp（.venv/bin/pip install -U yt-dlp）。",
    FailureKind.FFMPEG: "请运行 bilitune doctor 检查 FFmpeg。",
    FailureKind.OUTPUT: "请检查下载目录的空间和权限。",
    FailureKind.ENVIRONMENT: "请运行 bilitune doctor 查看缺少什么。",
    FailureKind.UNKNOWN: "可以附上下方的错误信息反馈问题。",
}

# 按顺序匹配：越具体的放越前面。匹配对象是 yt-dlp 的 ERROR 行（小写）。
_RULES: list[tuple[FailureKind, tuple[str, ...]]] = [
    (FailureKind.RATE_LIMITED, ("http error 412", "precondition failed", "http error 429")),
    (FailureKind.NOT_FOUND, ("may be deleted", "http error 404", "does not exist", "video unavailable", "啥都木有", "-404")),
    (FailureKind.COOKIES, ("cookies database", "decrypt", "binarycookies", "keyring", "cookie file", "cookies from")),
    (FailureKind.PAID, ("premium", "大会员", "paid", "purchase", "付费", "vip")),
    (FailureKind.LOGIN_REQUIRED, ("login", "log in", "registered users", "cookies", "http error 403", "private")),
    (FailureKind.REGION, ("geo restrict", "geo-restrict", "not available in your", "地区")),
    (FailureKind.EXTRACTOR, ("extractor error",)),
    (FailureKind.UNSUPPORTED, ("unsupported url", "is not a valid url")),
    (FailureKind.FFMPEG, ("ffmpeg", "ffprobe", "postprocessing", "conversion failed")),
    (FailureKind.NETWORK, ("timed out", "timeout", "connection", "network is unreachable", "getaddrinfo",
                           "name or service not known", "nodename nor servname", "ssl", "unable to download",
                           "temporary failure", "remote end closed")),
]


# yt-dlp 的部分错误信息会建议使用代理/VPN 或提交 issue；BiliTune 不提供绕过方式，展示时去掉这些建议。
_STRIP_RE = re.compile(r"\s*(You might want to (use|try) a VPN.*|please report this issue on.*)$", re.IGNORECASE | re.DOTALL)


def _clean_message(msg: str) -> str:
    return _STRIP_RE.sub("", msg).rstrip(" ;")


def classify_error(lines: list[str]) -> tuple[FailureKind, str]:
    """根据 yt-dlp 输出判断失败原因，返回（类别，原始错误行）。"""
    errors = [ln for ln in lines if ln.startswith("ERROR:")]
    if not errors:
        return FailureKind.UNKNOWN, (lines[-1] if lines else "")
    msg = _clean_message(errors[-1])
    low = msg.lower()
    for kind, needles in _RULES:
        if any(n in low for n in needles):
            return kind, msg
    return FailureKind.UNKNOWN, msg


@dataclass
class Progress:
    title: str | None = None
    percent: float | None = None
    speed: str = ""
    eta: str = ""
    stage: str = "准备中"


@dataclass
class DownloadResult:
    ref: VideoRef
    ok: bool
    files: list[Path] = field(default_factory=list)
    titles: list[str] = field(default_factory=list)
    failure: FailureKind | None = None
    message: str = ""
    skipped: bool = False  # 目标文件已存在，未重新下载

    @property
    def hint(self) -> str:
        return _HINTS.get(self.failure, "") if self.failure else ""


def build_args(ref: VideoRef, out_dir: Path, audio_format: str, ffmpeg_path: str | None,
               extra_args: list[str] | None = None) -> list[str]:
    if audio_format not in AUDIO_FORMATS:
        raise ValueError(f"不支持的格式：{audio_format}")
    args = [
        "-f", "ba/b",                        # 只下载音频流；没有独立音频流时退回完整文件
        "-x", "--audio-format", audio_format,
        "--audio-quality", "0",              # 仅影响 MP3 编码；m4a 为直接封装
        "--embed-metadata",
        "-P", str(out_dir),
        "-o", "%(title).150B [%(id)s].%(ext)s",
        "--windows-filenames",
        "--no-overwrites",
        "--newline", "--progress",
        "--progress-template", f"download:{_PROG}%(progress._percent_str)s\t%(progress._speed_str)s\t%(progress._eta_str)s",
        "--print", f"before_dl:{_INFO}%(id)s\t%(title)s",
        "--print", f"after_move:{_FILE}%(filepath)s",
        "--socket-timeout", "30",
    ]
    if ffmpeg_path:
        args += ["--ffmpeg-location", ffmpeg_path]
    args += extra_args or []  # 例如登录用的 --cookies-from-browser
    # 多 P 视频未指定 ?p= 时，yt-dlp 默认下载全部分 P（见 docs/ytdlp-notes.md）
    args += ["--", ref.url]
    return process.ytdlp_command(*args)


def expected_file_id(ref: VideoRef) -> str:
    """yt-dlp 生成的 id：指定 ?p=N 时为 BVxxx_pN，否则为 BVxxx（见 bilibili.py 的 id 规则）。"""
    return f"{ref.video_id}_p{ref.part}" if ref.part else ref.video_id


def find_existing(ref: VideoRef, out_dir: Path, audio_format: str) -> Path | None:
    """查找此前已下载的同一视频（文件名以 [id].扩展名 结尾）。av 号无法与 BV 文件名对应，不查找。"""
    if not ref.video_id.startswith("BV") or not out_dir.is_dir():
        return None
    suffix = f"[{expected_file_id(ref)}].{audio_format}"
    matches = [p for p in out_dir.iterdir() if p.name.endswith(suffix) and p.is_file()]
    return matches[0] if len(matches) == 1 else None


def verify_audio_file(path: Path, ffprobe_path: str | None, expected_ext: str) -> str | None:
    """返回 None 表示文件正常；否则返回中文问题描述。"""
    if not path.is_file():
        return f"文件不存在：{path}"
    if path.stat().st_size == 0:
        return f"文件为空：{path.name}"
    if path.suffix.lower() != f".{expected_ext}":
        return f"文件格式不符（期望 .{expected_ext}）：{path.name}"
    if not ffprobe_path:
        return None  # 无 ffprobe 时只做基本检查；正常情况下 doctor 会先拦住
    res = process.run(
        [ffprobe_path, "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)],
        timeout=30,
    )
    if not res.ok:
        return f"ffprobe 无法读取文件（{res.describe_failure()}）"
    try:
        data = json.loads(res.stdout)
        has_audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))
        duration = float(data.get("format", {}).get("duration") or 0)
    except (ValueError, TypeError):
        return "ffprobe 输出无法解析"
    if not has_audio:
        return "文件中没有音频流"
    if duration <= 0:
        return "音频时长为 0"
    return None


_PCT_RE = re.compile(r"([\d.]+)%")


def _parse_progress(line: str, prog: Progress) -> bool:
    if line.startswith(_INFO):
        _, _vid, title = (line.split("\t", 2) + ["", ""])[:3]
        prog.title, prog.percent, prog.stage = title, 0.0, "下载中"
        return True
    if line.startswith(_PROG):
        parts = line[len(_PROG):].split("\t")
        if m := _PCT_RE.search(parts[0]):
            prog.percent = float(m.group(1))
        prog.speed = parts[1].strip() if len(parts) > 1 else ""
        prog.eta = parts[2].strip() if len(parts) > 2 else ""
        prog.stage = "下载中"
        return True
    if line.startswith("[ExtractAudio]") or line.startswith("[Metadata]"):
        prog.stage, prog.percent = "转换中", 100.0
        return True
    return False


def download(
    ref: VideoRef,
    out_dir: Path,
    audio_format: str = "mp3",
    on_progress: Callable[[Progress], None] | None = None,
    runner: Callable = process.stream,
    extra_args: list[str] | None = None,
) -> DownloadResult:
    ffmpeg = environment.find_executable("ffmpeg", "BILITUNE_FFMPEG")
    ffprobe = environment.find_executable("ffprobe", "BILITUNE_FFPROBE")
    if not ffmpeg or not ffprobe:
        return DownloadResult(ref, False, failure=FailureKind.ENVIRONMENT, message="未找到 FFmpeg 或 FFprobe")
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return DownloadResult(ref, False, failure=FailureKind.OUTPUT, message=f"无法创建下载目录：{exc}")

    existing = find_existing(ref, out_dir, audio_format)
    if existing and verify_audio_file(existing, ffprobe, audio_format) is None:
        return DownloadResult(ref, True, files=[existing], titles=[existing.stem], skipped=True)

    prog = Progress()
    files: list[Path] = []
    titles: list[str] = []
    lines: list[str] = []

    def on_line(line: str) -> None:
        lines.append(line)
        if line.startswith(_FILE):
            files.append(Path(line[len(_FILE):]))
            return
        if line.startswith(_INFO):
            titles.append(line.split("\t", 2)[-1])
        if _parse_progress(line, prog) and on_progress:
            on_progress(prog)

    res = runner(build_args(ref, out_dir, audio_format, ffmpeg, extra_args), on_line)

    if res.error:
        return DownloadResult(ref, False, failure=FailureKind.ENVIRONMENT, message=res.error)
    if res.returncode != 0:
        kind, msg = classify_error(lines)
        # 多 P 时部分成功：保留已完成的文件信息
        return DownloadResult(ref, False, files=files, titles=titles, failure=kind, message=msg)
    if not files:
        kind, msg = classify_error(lines)
        return DownloadResult(ref, False, titles=titles, failure=FailureKind.OUTPUT if kind is FailureKind.UNKNOWN else kind,
                              message=msg or "yt-dlp 运行结束，但没有报告输出文件")
    for f in files:
        problem = verify_audio_file(f, ffprobe, audio_format)
        if problem:
            return DownloadResult(ref, False, files=files, titles=titles, failure=FailureKind.OUTPUT, message=problem)
    return DownloadResult(ref, True, files=files, titles=titles)
