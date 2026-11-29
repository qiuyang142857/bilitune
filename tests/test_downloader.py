import shutil
import subprocess
from pathlib import Path

import pytest

from bilitune import downloader, process
from bilitune.downloader import FailureKind, classify_error
from bilitune.inputs import VideoRef

REF = VideoRef("BV1X24y1A7MU")


@pytest.mark.parametrize(
    "line,kind",
    [
        ("ERROR: [BiliBili] 1aaaaaaaaa: This video may be deleted or geo-restricted. You might want to try a VPN or a proxy server (with --proxy)", FailureKind.NOT_FOUND),
        ("ERROR: [BiliBili] BV1: Unable to download JSON metadata: HTTP Error 412: Precondition Failed", FailureKind.RATE_LIMITED),
        ("ERROR: [BiliBili] BV1: This video is for premium members only", FailureKind.PAID),
        ("ERROR: [BiliBili] BV1: Unable to download webpage: <urlopen error [Errno 8] nodename nor servname provided>", FailureKind.NETWORK),
        ("ERROR: [BiliBili] BV1: Unable to download webpage: The read operation timed out", FailureKind.NETWORK),
        ("ERROR: Postprocessing: audio conversion failed: Error opening output files", FailureKind.FFMPEG),
        ("ERROR: Unsupported URL: https://example.com", FailureKind.UNSUPPORTED),
        ("ERROR: 1xx: An extractor error has occurred. (caused by KeyError('bvid')); please report this issue on https://github.com/yt-dlp/yt-dlp/issues", FailureKind.EXTRACTOR),
        ("ERROR: something brand new", FailureKind.UNKNOWN),
    ],
)
def test_classify_error(line, kind):
    got, msg = classify_error(["[BiliBili] Extracting URL", "WARNING: noise", line])
    assert got is kind
    assert "VPN" not in msg and "report this issue" not in msg


def test_classify_uses_last_error_and_handles_no_error_lines():
    assert classify_error(["ERROR: HTTP Error 404", "ERROR: timed out"])[0] is FailureKind.NETWORK
    assert classify_error([])[0] is FailureKind.UNKNOWN


def test_build_args_shape(tmp_path):
    args = downloader.build_args(VideoRef("BV1X24y1A7MU", 2), tmp_path, "mp3", "/opt/ffmpeg")
    assert args[:3] == process.ytdlp_command()[:3]
    assert "--ignore-config" in args
    i = args.index("--audio-format")
    assert args[i + 1] == "mp3"
    assert args[args.index("--ffmpeg-location") + 1] == "/opt/ffmpeg"
    # URL 在 "--" 之后，防止被当作选项
    assert args[-2:] == ["--", "https://www.bilibili.com/video/BV1X24y1A7MU?p=2"]
    with pytest.raises(ValueError):
        downloader.build_args(REF, tmp_path, "flac", None)


def test_expected_file_id():
    assert downloader.expected_file_id(VideoRef("BV1X24y1A7MU")) == "BV1X24y1A7MU"
    assert downloader.expected_file_id(VideoRef("BV1X24y1A7MU", 3)) == "BV1X24y1A7MU_p3"


def test_find_existing_matches_only_exact_id(tmp_path):
    (tmp_path / "歌 [BV1X24y1A7MU_p1].mp3").write_bytes(b"x")
    assert downloader.find_existing(REF, tmp_path, "mp3") is None
    target = tmp_path / "歌 [BV1X24y1A7MU].mp3"
    target.write_bytes(b"x")
    assert downloader.find_existing(REF, tmp_path, "mp3") == target
    assert downloader.find_existing(REF, tmp_path, "m4a") is None
    assert downloader.find_existing(REF, tmp_path / "missing", "mp3") is None


# ---- download() 使用假的 runner 模拟 yt-dlp ----

@pytest.fixture
def fake_tools(monkeypatch, tmp_path):
    """让 download() 认为 ffmpeg/ffprobe 存在，并跳过 ffprobe 校验以外的真实调用。"""
    monkeypatch.setattr(downloader.environment, "find_executable", lambda name, env=None: f"/fake/{name}")
    monkeypatch.setattr(downloader, "verify_audio_file", lambda p, probe, ext: None if p.exists() and p.stat().st_size else "坏文件")
    return tmp_path


def _runner(lines, returncode=0, error=None, make_files=()):
    def run(args, on_line):
        for f in make_files:
            Path(f).write_bytes(b"audio")
        for ln in lines:
            on_line(ln)
        return process.ProcessResult(tuple(args), returncode, "\n".join(lines), "", error)
    return run


def test_download_success_reports_final_file(fake_tools):
    out = fake_tools / "a [BV1X24y1A7MU].mp3"
    seen = []
    r = downloader.download(REF, fake_tools, runner=_runner(
        ["BTINFO\tBV1X24y1A7MU\t标题", "BTPROG\t 50.0%\t1MiB/s\t00:01", "[ExtractAudio] Destination: x", f"BTFILE\t{out}"],
        make_files=[out]), on_progress=lambda p: seen.append((p.stage, p.percent)))
    assert r.ok and r.files == [out] and r.titles == ["标题"]
    assert ("下载中", 50.0) in seen and seen[-1] == ("转换中", 100.0)


def test_download_failure_is_classified(fake_tools):
    r = downloader.download(REF, fake_tools, runner=_runner(["ERROR: HTTP Error 412: Precondition Failed"], returncode=1))
    assert not r.ok and r.failure is FailureKind.RATE_LIMITED and r.hint


def test_zero_exit_without_file_is_not_success(fake_tools):
    r = downloader.download(REF, fake_tools, runner=_runner(["[download] done"], returncode=0))
    assert not r.ok and r.failure is FailureKind.OUTPUT


def test_reported_file_missing_or_empty_is_not_success(fake_tools):
    ghost = fake_tools / "ghost [BV1X24y1A7MU].mp3"
    r = downloader.download(REF, fake_tools, runner=_runner([f"BTFILE\t{ghost}"]))
    assert not r.ok and r.failure is FailureKind.OUTPUT


def test_partial_multipart_failure_keeps_finished_files(fake_tools):
    p1 = fake_tools / "a p01 [BV1X24y1A7MU_p1].mp3"
    r = downloader.download(REF, fake_tools, runner=_runner(
        [f"BTFILE\t{p1}", "ERROR: [BiliBili] BV1X24y1A7MU_p2: The read operation timed out"], returncode=1, make_files=[p1]))
    assert not r.ok and r.failure is FailureKind.NETWORK and r.files == [p1]


def test_process_start_error_is_environment_failure(fake_tools):
    r = downloader.download(REF, fake_tools, runner=_runner([], returncode=None, error="找不到程序：python"))
    assert not r.ok and r.failure is FailureKind.ENVIRONMENT


def test_missing_ffmpeg_stops_before_running(monkeypatch, tmp_path):
    monkeypatch.setattr(downloader.environment, "find_executable", lambda name, env=None: None)
    called = []
    r = downloader.download(REF, tmp_path, runner=lambda a, cb: called.append(a))
    assert not r.ok and r.failure is FailureKind.ENVIRONMENT and not called


def test_existing_file_is_skipped_without_running(fake_tools):
    done = fake_tools / "歌 [BV1X24y1A7MU].mp3"
    done.write_bytes(b"audio")
    called = []
    r = downloader.download(REF, fake_tools, runner=lambda a, cb: called.append(a))
    assert r.ok and r.skipped and r.files == [done] and not called


# ---- 集成：用真实 ffmpeg 生成文件，再用真实 ffprobe 校验 ----

ffmpeg = shutil.which("ffmpeg")
ffprobe = shutil.which("ffprobe")
needs_ff = pytest.mark.skipif(not (ffmpeg and ffprobe), reason="未安装 ffmpeg/ffprobe")


@pytest.mark.integration
@needs_ff
def test_verify_real_audio_file(tmp_path):
    good = tmp_path / "tone.mp3"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(good)], check=True)
    assert downloader.verify_audio_file(good, ffprobe, "mp3") is None
    assert "格式不符" in downloader.verify_audio_file(good, ffprobe, "m4a")

    fake = tmp_path / "fake.mp3"
    fake.write_bytes(b"not really audio" * 100)
    assert downloader.verify_audio_file(fake, ffprobe, "mp3") is not None

    empty = tmp_path / "empty.mp3"
    empty.touch()
    assert "为空" in downloader.verify_audio_file(empty, ffprobe, "mp3")


@pytest.mark.integration
@needs_ff
def test_video_only_file_is_rejected(tmp_path):
    vid = tmp_path / "video.mp3"
    # 生成只有视频流的文件，伪装成 .mp3 —— 应被判定为没有音频流
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=16x16:d=1",
                    "-f", "matroska", str(vid)], check=True)
    assert downloader.verify_audio_file(vid, ffprobe, "mp3") is not None


@pytest.mark.network
def test_real_bilibili_download(tmp_path):
    """联网：真实下载用户提供的测试视频。运行：pytest -m network"""
    r = downloader.download(REF, tmp_path, "mp3")
    assert r.ok, f"{r.failure}: {r.message}"
    assert r.files[0].suffix == ".mp3"
    r2 = downloader.download(REF, tmp_path, "mp3")
    assert r2.ok and r2.skipped


@pytest.mark.integration
@needs_ff
def test_full_pipeline_with_real_ytdlp_on_local_file(tmp_path):
    """集成：真实 yt-dlp + FFmpeg 处理一个中文文件名的本地音频（file:// 链接，不联网）。

    验证整条链路在各平台（尤其 Windows 的 GBK/cp1252 控制台编码）下：中文标题输出、
    after_move 打印的最终路径、ffprobe 校验都正确。
    """
    src_dir = tmp_path / "源"
    src_dir.mkdir()
    src = src_dir / "天若有情 测试.m4a"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "aac", str(src)], check=True)
    out = tmp_path / "输出 目录"

    def local_runner(args, on_line):
        # 把 B 站链接换成本地文件链接；其余参数（--ignore-config、-x、--print 等）保持不变
        args = list(args)
        args[-1] = src.as_uri()
        args.insert(args.index("--"), "--enable-file-urls")
        return process.stream(args, on_line)

    r = downloader.download(REF, out, "mp3", runner=local_runner)
    assert r.ok, f"{r.failure}: {r.message}"
    assert r.files[0].name.startswith("天若有情 测试") and r.files[0].suffix == ".mp3"
    assert r.files[0].parent == out and r.titles == ["天若有情 测试"]
