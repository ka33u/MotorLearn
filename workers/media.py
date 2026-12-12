"""Convert local media only, with one decode pass shared by all HLS renditions."""

import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageStat

# Explicit demuxers also keep path-bearing playlists out of the transcoder.
_INPUT = [
    "-protocol_whitelist",
    "file,pipe",
    "-format_whitelist",
    "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,flv,asf,aac,wav,mp3",
    "-threads",
    "2",
]


def ffmpeg():
    binary = shutil.which("ffmpeg")
    if binary:
        return binary
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _env():
    return {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT", "DYLD_LIBRARY_PATH", "TEMP", "TMP"}
    }


def _probe(source, kind):
    # The bundled FFmpeg on developer machines need not include ffprobe.
    cmd = [ffmpeg(), "-nostdin", "-hide_banner", *_INPUT, "-i", source, "-t", "0", "-f", "null", "-"]
    proc = subprocess.run(cmd, env=_env(), capture_output=True, timeout=60)
    probe = proc.stderr.decode("utf-8", "replace").split("Stream mapping:")[0].split("Output #")[0]
    match = re.search(r"^  Duration: (\d+):(\d+):([\d.]+)", probe, re.M)
    if not match or proc.returncode:
        raise ValueError("无法读取音视频，请确认文件完整且含有效媒体轨道")
    hh, mm, ss = map(float, match.groups())
    duration = round(hh * 3600 + mm * 60 + ss, 3)
    if not 0 < duration <= 8 * 3600:
        raise ValueError("媒体时长必须大于零且不超过 8 小时")
    lines = [line for line in probe.splitlines() if line.startswith("  Stream #0:")]
    audio = [line for line in lines if ": Audio:" in line]
    video = [line for line in lines if ": Video:" in line and "(attached pic)" not in line]
    info = {"duration": duration, "tracks": len(audio)}
    if kind == "audio":
        if not audio or video:
            raise ValueError("课件应为纯音频，可包含专辑封面")
        if "Estimating duration from bitrate" in probe.split("Input #0,")[0]:
            info["estimated"] = True
        return info
    if not video:
        raise ValueError("未找到视频画面，请检查课件类型")
    size = re.search(r"\b([1-9]\d{0,5})x([1-9]\d{0,5})\b", video[0].split(": Video:")[1])
    if not size:
        raise ValueError("视频尺寸无法识别")
    w, h = map(int, size.groups())
    rotation = re.search(r"rotation of (-?[\d.]+) degrees", probe)
    if rotation and round(float(rotation[1])) % 180 == 90:
        w, h = h, w
    if min(w, h) < 2 or w * h > 33554432:
        raise ValueError("视频尺寸异常或超出处理上限")
    info.update(width=w, height=h)
    return info


def _heights(height):
    values = os.getenv("HLS_HEIGHTS", "180,360,720,1080").split(",")
    try:
        requested = {int(v) for v in values if v.strip()}
    except ValueError:
        raise ValueError("HLS_HEIGHTS 需使用逗号分隔的整数") from None
    if not requested or len(requested) > 6 or any(not 144 <= v <= 2160 for v in requested):
        raise ValueError("请配置 1 至 6 档、144 至 2160 之间的清晰度")
    return sorted({min(v, height) // 2 * 2 for v in requested})


def _cover(source, out, duration):
    # Short clips may have fewer frames than the seek offset. Always retain a fallback.
    best = None
    for offset in [0, min(10, duration * 0.12), duration * 0.36, duration * 0.7]:
        result = subprocess.run(
            [
                ffmpeg(),
                "-nostdin",
                "-v",
                "error",
                *_INPUT,
                "-ss",
                str(offset),
                "-i",
                source,
                "-map",
                "0:V:0",
                "-frames:v",
                "1",
                "-vf",
                "scale=min(520\\,iw):-2",
                "-q:v",
                "3",
                "-c:v",
                "mjpeg",
                "-f",
                "image2pipe",
                "pipe:1",
            ],
            env=_env(),
            capture_output=True,
            timeout=60,
        )
        if result.returncode or not result.stdout:
            continue
        with Image.open(BytesIO(result.stdout)) as im:
            stats = ImageStat.Stat(im.convert("L"))
        contrast = stats.stddev[0]
        if 8 < stats.mean[0] < 247 and contrast >= 10:
            best = (contrast, result.stdout, offset)
            break
        if best is None or contrast > best[0]:
            best = (contrast, result.stdout, offset)
    if best is None:
        raise ValueError("未能提取视频封面，请检查画面是否损坏")
    (out / "cover.jpg").write_bytes(best[1])
    return round(best[2], 3)


def _encode(args, duration, progress, timeout):
    # FFmpeg reports output time, without exposing source metadata or storing verbose logs.
    # A regular temporary file keeps the timeout effective even if FFmpeg stops producing output.
    with tempfile.TemporaryDirectory() as temp:
        report = Path(temp) / "progress"
        cmd = [
            ffmpeg(),
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-xerror",
            "-nostats",
            "-progress",
            report,
            *args,
        ]
        started = time.monotonic()
        previous = 10
        with subprocess.Popen(
            cmd, env=_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ) as proc:
            try:
                while proc.poll() is None:
                    if time.monotonic() - started > timeout:
                        raise ValueError("转码超时，请分段上传或降低清晰度")
                    if report.exists():
                        with report.open("rb") as stream:
                            stream.seek(max(0, report.stat().st_size - 1024))
                            matches = re.findall(rb"out_time_us=(\d+)\r?\n", stream.read())
                        if matches:
                            value = min(95, 10 + int(85 * int(matches[-1]) / 1_000_000 / duration))
                            if value > previous:
                                progress(value)
                                previous = value
                    try:
                        proc.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if proc.poll() is None:
                    proc.kill()
        if proc.returncode:
            raise ValueError("转码未完成，请检查文件完整性和音视频编码")


def _shorter_than_expected(actual, duration):
    # Allow codec padding and container rounding, without losing most of a short clip.
    tolerance = min(duration * 0.1, max(1.5, duration * 0.01))
    return not math.isfinite(actual) or actual < duration - tolerance


def _check_playlist(out, height, duration):
    error = "视频分片不完整，已阻止发布，请检查原件并重新转换"
    try:
        lines = (out / f"{height}.m3u8").read_text(encoding="utf-8").splitlines()
        parts = [name for name in lines if name and not name.startswith("#")]
        times = [float(line[8:].split(",")[0]) for line in lines if line.startswith("#EXTINF:")]
    except (OSError, ValueError) as exc:
        raise ValueError(error) from exc
    if (
        not parts
        or len(parts) != len(times)
        or lines[0] != "#EXTM3U"
        or lines[-1] != "#EXT-X-ENDLIST"
        or any(t <= 0 or not math.isfinite(t) for t in times)
        or _shorter_than_expected(sum(times), duration)
        or any(
            name != f"{height}-{index:05d}.ts"
            or not (out / name).is_file()
            or not (out / name).stat().st_size
            for index, name in enumerate(parts)
        )
    ):
        raise ValueError(error)

    sizes = [(out / name).stat().st_size for name in parts]
    peak = max(math.ceil(8 * size / seconds) for size, seconds in zip(sizes, times, strict=True))
    average = math.ceil(8 * sum(sizes) / sum(times))
    return peak, average, times


def _master(out, info, duration):
    # Use measured MPEG-TS rates. A fixed bitrate table does not describe CRF output.
    reference = None
    streams = ["#EXTM3U", "#EXT-X-VERSION:6", "#EXT-X-INDEPENDENT-SEGMENTS"]
    for height in info["heights"]:
        peak, average, times = _check_playlist(out, height, duration)
        if reference is None:
            reference = times
        elif len(times) != len(reference) or any(
            abs(a - b) > 0.1 for a, b in zip(times, reference, strict=True)
        ):
            raise ValueError("多档视频分片未对齐，请检查源视频时间轴")
        width = max(2, 2 * math.floor(info["width"] * height / info["height"] / 2 + 0.5))
        streams.extend(
            [
                f"#EXT-X-STREAM-INF:BANDWIDTH={peak},AVERAGE-BANDWIDTH={average},RESOLUTION={width}x{height}",
                f"{height}.m3u8",
            ]
        )
    info["adaptive"] = len(info["heights"]) > 1
    if info["adaptive"]:
        (out / "master.m3u8").write_text("\n".join(streams) + "\n", encoding="ascii")


def audiovisual(source, out, kind, progress):
    info = _probe(source, kind)
    duration = info["duration"]
    progress(10)
    args = ["-filter_threads", "2", *_INPUT, "-i", source]
    if kind == "audio":
        _encode(
            [
                *args,
                "-map",
                "0:a:0",
                "-map_metadata",
                "-1",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                out / "audio.m4a",
            ],
            duration,
            progress,
            1800,
        )
        output = _probe(out / "audio.m4a", "audio")
        # Raw AAC and some VBR MP3 streams have no duration header. Their first
        # packets can wildly over- or underestimate the length of the lesson.
        if not info.pop("estimated", False) and _shorter_than_expected(output["duration"], duration):
            raise ValueError("音频转码时长不足，已阻止发布，请检查原件并重新转换")
        info["duration"] = output["duration"]
    else:
        heights = _heights(info["height"])
        info.update(heights=heights, cover_second=_cover(source, out, duration))
        for height in heights:
            args.extend(
                [
                    "-map",
                    "0:V:0",
                    "-map",
                    "0:a:0?",
                    "-map_metadata",
                    "-1",
                    "-vf",
                    f"scale=-2:{height}",
                    "-c:v",
                    "libx264",
                    "-threads",
                    "2",
                    "-preset",
                    "veryfast",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-ac",
                    "2",
                    "-force_key_frames",
                    # Shorten only the initial wait. Keep later segments at five
                    # seconds so long courses do not multiply signed requests.
                    "expr:gte(t,if(eq(n_forced,0),0,2+(n_forced-1)*5))",
                    "-sc_threshold",
                    "0",
                    "-hls_init_time",
                    "2",
                    "-hls_time",
                    "5",
                    "-hls_playlist_type",
                    "vod",
                    "-hls_flags",
                    "independent_segments",
                    "-hls_segment_filename",
                    out / f"{height}-%05d.ts",
                    out / f"{height}.m3u8",
                ]
            )
        _encode(args, duration, progress, 3600)
        _master(out, info, duration)
    progress(98)
    return info, ""
