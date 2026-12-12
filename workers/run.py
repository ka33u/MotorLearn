"""Restricted converter. Claim jobs in a short transaction and publish only validated outputs."""

import hashlib
import logging
import os
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfReader
from sqlalchemy import or_, select

from backend.db import Session, root
from backend.models import FileVersion, Job


def run(*args, timeout=180, stderr=False):
    env = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT", "DYLD_LIBRARY_PATH", "TEMP", "TMP"}
    }
    result = subprocess.run(args, env=env, capture_output=True, timeout=timeout, check=True)
    return result.stderr.decode("utf8", "replace") if stderr else result.stdout


def scan(path):
    host = os.getenv("SCAN_HOST")
    if host:
        with socket.create_connection((host, 3310), timeout=90) as sock, path.open("rb") as f:
            sock.sendall(b"zINSTREAM\0")
            while block := f.read(65536):
                sock.sendall(struct.pack("!I", len(block)) + block)
            sock.sendall(bytes(4))
            if sock.recv(1024).strip(b"\0\n") != b"stream: OK":
                raise ValueError("扫描未通过")
    with path.open("rb") as f:
        header = f.read(2048)
    if b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in header or header.startswith((b"MZ", b"\x7fELF", b"#!")):
        raise ValueError("文件被拦截")
    return header


def check_zip(path, ext):
    with ZipFile(path) as z:
        if len(z.infolist()) > 5000 or sum(f.file_size for f in z.infolist()) > 512 * 1024**2:
            raise ValueError("压缩包容量超限")
        for f in z.infolist():
            parts = f.filename.replace("\\", "/").split("/")
            if (
                ".." in parts
                or not parts[0]
                or ":" in parts[0]
                or f.flag_bits & 1
                or (f.external_attr >> 28) == 10
                or re.search(r"(vbaProject\.bin|\.(exe|cmd|bat|ps1|js|vbs|dll))$", f.filename, re.I)
            ):
                raise ValueError("不安全的压缩包内容")
        required = {
            "docx": "word/document.xml",
            "pptx": "ppt/presentation.xml",
            "xlsx": "xl/workbook.xml",
        }
        if ext in required and required[ext] not in z.namelist():
            raise ValueError("文件格式与扩展名不符")


def pdf(path, out):
    reader = PdfReader(path)
    count = len(reader.pages)
    if not count or count > 3000:
        raise ValueError("页数超限或空文档")
    text = "\n".join(p.extract_text()[:10000] for p in reader.pages[:100])
    run(
        "pdftoppm",
        "-f",
        "1",
        "-l",
        "1",
        "-scale-to",
        "520",
        "-jpeg",
        "-singlefile",
        path,
        out / "cover",
    )
    return {"pages": count}, text[:300000]


def ffmpeg():
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def audiovisual(source, out, kind, progress):
    binary = ffmpeg()
    probe = run(
        binary,
        "-hide_banner",
        "-nostdin",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        source,
        "-t",
        "0",
        "-f",
        "null",
        "-",
        stderr=True,
    )
    probe = probe.split("Stream mapping:")[0].split("Output #")[0]
    match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe)
    if not match:
        raise ValueError("未识别媒体时长")
    hours, minutes, seconds = map(float, match.groups())
    duration = hours * 3600 + minutes * 60 + seconds
    audio = len(re.findall(r"Stream .*?Audio:", probe))
    size = re.search(r"Video: [^\n]*?\b(\d{2,5})x(\d{2,5})\b", probe)
    if (
        duration <= 0
        or duration > 8 * 3600
        or (kind == "video" and not size)
        or (kind == "audio" and (not audio or size and "attached pic" not in probe))
    ):
        raise ValueError("音视频内容与类型不符或时长超限")
    info = {"duration": duration, "tracks": audio}
    base = [binary, "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file,pipe", "-i", source]
    if kind == "audio":
        run(*base, "-vn", "-c:a", "aac", out / "audio.m4a", timeout=1800)
    else:
        w, h = map(int, size.groups())
        if w * h > 33554432:
            raise ValueError("画面尺寸超限")
        run(*base, "-frames:v", "1", "-vf", "scale=min(520\\,iw):-2", out / "cover.jpg")
        heights = sorted(
            {
                min(int(val), h // 2 * 2)
                for val in os.getenv("HLS_HEIGHTS", "360,720,1080").split(",")
                if 144 <= int(val) <= 2160
            }
        )
        if not heights:
            raise ValueError("未配置清晰度")
        for i, height in enumerate(heights):
            progress(20 + int(70 * i / len(heights)))
            run(
                *base,
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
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
                "-force_key_frames",
                "expr:gte(t,n_forced*5)",
                "-hls_time",
                "5",
                "-hls_playlist_type",
                "vod",
                "-hls_segment_filename",
                out / f"{height}-%05d.ts",
                out / f"{height}.m3u8",
                timeout=3600,
            )
        info.update(heights=heights, width=w, height=h)
    return info, ""


def convert(v, progress):
    source = root / "original" / v.digest[:2] / v.digest
    with source.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != v.digest:
            raise ValueError("原件损坏")
    header = scan(source)
    ext = Path(v.filename).suffix[1:].lower()
    out = root / "preview" / str(v.id)
    out.mkdir(parents=True, exist_ok=True)
    if ext in {"docx", "pptx", "xlsx", "zip"}:
        check_zip(source, ext)
    if v.kind == "office":
        if ext in ("ppt", "doc", "xls") and not header.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
            raise ValueError("Office 文件头错误")
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / ("preview." + ext)
            shutil.copyfile(source, file)
            run(
                "soffice",
                "-env:UserInstallation=" + (Path(tmp) / "profile").as_uri(),
                "--headless",
                "--norestore",
                "--convert-to",
                "pdf",
                "--outdir",
                tmp,
                file,
            )
            shutil.copyfile(file.with_suffix(".pdf"), out / "preview.pdf")
        return pdf(out / "preview.pdf", out)
    if v.kind == "pdf":
        if not header.startswith(b"%PDF-"):
            raise ValueError("PDF 文件头错误")
        shutil.copyfile(source, out / "preview.pdf")
        return pdf(out / "preview.pdf", out)
    if v.kind == "text":
        if v.size > 5 * 1024**2 or b"\0" in header:
            raise ValueError("要求 5 MiB 以内 UTF-8 文本")
        text = source.read_text(encoding="utf-8-sig")
        (out / "content.txt").write_text(text, encoding="utf8")
        return {"pages": 1}, text[:300000]
    if v.kind == "image":
        with Image.open(source) as im:
            if im.format not in {"JPEG", "PNG", "GIF", "WEBP"} or im.width * im.height > 40000000:
                raise ValueError("图片尺寸或格式无效")
            im.save(out / "image.png")
            im.thumbnail((520, 360))
            im.convert("RGB").save(out / "cover.jpg")
        return {"pages": 1}, ""
    if v.kind in ("audio", "video"):
        containers = (b"RIFF", b"ID3", b"FLV", bytes.fromhex("1a45dfa3"), bytes.fromhex("3026b275"))
        if not (
            header.startswith(containers)
            or header[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free")
            or (len(header) > 2 and header[0] == 255 and header[1] & 224 == 224)
        ):
            raise ValueError("未识别媒体容器")
        return audiovisual(source, out, v.kind, progress)
    if v.kind == "archive" and ext == "zip":
        return {"pages": 1}, ""
    raise ValueError("不支持的文件类型")


def once():
    with Session.begin() as s:
        job = s.scalar(
            select(Job)
            .where(
                or_(
                    Job.status == "queued",
                    (Job.status == "running") & (Job.updated < time.time() - 4000),
                )
            )
            .order_by(Job.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if not job:
            return False
        job.status, job.progress, job.updated = "running", 5, time.time()
        job.attempts += 1
        version = s.get(FileVersion, job.version)

    def update(progress, **kw):
        with Session.begin() as s:
            j = s.get(Job, job.id, with_for_update=True)
            if j.attempts != job.attempts:
                return
            j.progress, j.updated = progress, time.time()
            if "result" in kw:
                v = s.get(FileVersion, j.version)
                v.info, v.content = kw["result"]
                j.status = "ready"
            if "error" in kw:
                j.status, j.error = "failed", kw["error"]

    try:
        update(100, result=convert(version, update))
    except Exception as e:
        logging.exception("转换失败 job=%d", job.id)
        update(
            0,
            error=str(e)[:100]
            if type(e) is ValueError
            else f"转换失败 ({type(e).__name__})，请检查格式、依赖或日志",
        )
    return True


if __name__ == "__main__":
    while True:
        try:
            if not once():
                time.sleep(2)
        except Exception:
            logging.exception("任务队列暂时不可用")
            time.sleep(5)
