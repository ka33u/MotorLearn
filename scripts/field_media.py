"""Offline regression on the exact NASA files documented in docs/FIELD_AV.md."""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parents[1]
FIELD = ROOT / ".local" / "field"
sys.path.insert(0, str(ROOT))
from workers.media import audiovisual, ffmpeg  # noqa: E402

# Name, expected playback seconds (zero for rejected files), SHA-256.
CASES = [
    ("av-solar.mp4", 358.16, "3f4e16d88fe18f10b48363c7ea90269550def2a5fa90b36ddd61f4314821baec"),
    ("av-planet.webm", 473.46, "54c12ad4b5ff8672f5ef885e739abfb27860daee6b64b5d687fd93b85954e214"),
    ("av-rover.mp3", 85, "fb95abc9f886f73432af301ea2af2352a35cc5b0122f55d96a5452247c9fb258"),
    ("av-rover.wav", 85, "7a6642b722a031dbf5e273740dca081dea0ff2727d911c291472f28bb522400c"),
    ("planet.mov", 473.45, "50560aa64869a9d4feaa33bc3d16f97201e8743d5e42abc11bd500b0e24f43f1"),
    ("hubble.mp4", 428.64, "0cce577c65bee8cf628e2278e313baa404b1015d6ed7cbaa8154fb335d1c5943"),
    ("planet-partial.mov", 0, "89061d7163d53ab9cd9fdb2152407052951f45d744f8f9640fdeb39ae111a575"),
    ("hubble-partial.mp4", 0, "d5df6f519f99191721ab44254e2c7295120bb8ea1351cea7392854c522619681"),
]


def decode(path, seconds):
    cmd = [ffmpeg(), "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file", "-i", path]
    if path.suffix == ".m3u8":
        cmd.extend(["-map", "0:v:0"])
    cmd.extend(["-map", "0:a:0", "-progress", "pipe:1", "-f", "null", "-"])
    result = subprocess.run(cmd, check=True, stdout=subprocess.PIPE, timeout=180)
    times = re.findall(rb"out_time_us=(\d+)", result.stdout)
    if not times or abs(int(times[-1]) / 1e6 - seconds) > 1:
        raise ValueError(f"{path} 未解码至预期时长 {seconds} 秒")


def check(work, name, seconds, digest):
    out = work / name
    out.mkdir()
    kind = "audio" if name.endswith((".mp3", ".wav")) else "video"
    start = time.monotonic()
    try:
        info, _ = audiovisual(work / digest, out, kind, lambda _: None)
    except ValueError as exc:
        if seconds or not str(exc).startswith(("转码未完成", "视频分片不完整")):
            raise
        print(f"{name} 已拒绝截断文件", flush=True)
        return 0
    if not seconds:
        raise RuntimeError(f"{name} 错误接受截断文件")
    elapsed = time.monotonic() - start
    outputs = [out / "audio.m4a"]
    if kind == "video":
        heights = [360, 480] if name.endswith(".mp4") else [360]
        with Image.open(out / "cover.jpg") as cover:
            if info["heights"] != heights or ImageStat.Stat(cover.convert("L")).stddev[0] < 10:
                raise ValueError(f"{name} 清晰度或封面异常")
        outputs = [out / f"{h}.m3u8" for h in heights]
    for path in outputs:
        decode(path, seconds)
    print(f"{name} 转码 {elapsed:.3f} 秒，{len(outputs)} 份成品全程解码通过", flush=True)
    return len(list(out.glob("*.ts")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials", type=Path, default=FIELD / "materials")
    parser.add_argument("--extra", type=Path, default=FIELD / "avwork")
    args = parser.parse_args()
    os.environ["HLS_HEIGHTS"] = "360,720,1080"
    with tempfile.TemporaryDirectory(prefix="motorlearn-field-") as tmp:
        work = Path(tmp)
        for name, _, digest in CASES:
            folder = args.materials if name.startswith("av-") else args.extra
            shutil.copyfile(folder / name, work / digest)
            with (work / digest).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"{name} SHA-256 不符，已停止")
        print("8 份样本摘要一致", flush=True)
        segments = sum(check(work, *case) for case in CASES)
        print(f"6 份原件通过，2 份截断文件拒绝，共 {segments} 个 HLS 分片")


if __name__ == "__main__":
    main()
