"""Restricted converter. Claim jobs in a short transaction and publish only validated outputs."""

import hashlib
import logging
import os
import socket
import struct
import subprocess
import time
from pathlib import Path

from sqlalchemy import or_, select

from backend.archives import check_zip
from backend.db import Session, root
from backend.models import FileVersion, Job
from workers.documents import document
from workers.media import audiovisual
from workers.media import ffmpeg as ffmpeg
from workers.recognition import enhance
from workers.resources import image_preview, text_preview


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
    if v.kind in ("office", "pdf"):
        return enhance(v.kind, source, out, document(source, out, ext, progress), progress)
    if v.kind == "text":
        return text_preview(source, out)
    if v.kind == "image":
        return enhance(v.kind, source, out, image_preview(source, out), progress)
    if v.kind in ("audio", "video"):
        containers = (b"RIFF", b"ID3", b"FLV", bytes.fromhex("1a45dfa3"), bytes.fromhex("3026b275"))
        if not (
            header.startswith(containers)
            or header[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free")
            or (len(header) > 2 and header[0] == 255 and header[1] & 224 == 224)
        ):
            raise ValueError("未识别媒体容器")
        result = audiovisual(source, out, v.kind, progress)
        return enhance(v.kind, source, out, result, progress)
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
            j.progress, j.updated = max(j.progress, progress) if progress else 0, time.time()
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
