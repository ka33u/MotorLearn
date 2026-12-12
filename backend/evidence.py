"""Private, bounded practice attachments. No course assets, public paths or client-side storage IDs."""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import HTTPException, Response

from .auth import require
from .db import root
from .scanning import scan

LIMIT = 8 * 1024**2
DIRECTORY = root / "practice"
TYPES = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "pdf": "application/pdf",
    "mp4": "video/mp4",
}


def _validate(data, ext):
    try:
        subprocess.run(
            [sys.executable, "-I", "-B", Path(__file__).with_name("evidence_check.py").resolve(), ext],
            input=data,
            check=True,
            timeout=10,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={key: os.environ[key] for key in ("SYSTEMROOT", "LANG") if key in os.environ},
        )
    except subprocess.CalledProcessError:
        raise HTTPException(
            422, "附件校验失败，请使用原始照片、静态 PDF 或两分钟内的 H.264 MP4"
        ) from None
    except (OSError, subprocess.TimeoutExpired):
        raise HTTPException(503, "附件校验超时或校验服务不可用，请重试") from None


@contextmanager
def prepared(files):
    # The caller commits the short final transaction before accepting these files.
    with ExitStack() as cleanup:
        result = _store(files, cleanup)
        yield result
        cleanup.pop_all()


def _store(files, cleanup):
    require(1 <= len(files) <= 3, "每轮最多 3 个附件", 422)
    require(sum(f.size or 0 for f in files) <= LIMIT, "每轮附件合计不能超过 8 MiB", 413)
    DIRECTORY.mkdir(mode=0o700, exist_ok=True)
    require(not DIRECTORY.is_symlink(), "附件存储不可用", 503)
    result = []
    for file in files:
        name = file.filename or ""
        ext = Path(name).suffix[1:].lower()
        require(
            re.fullmatch(r"[\w][\w .()（）-]{0,140}\.[a-zA-Z0-9]{3,4}", name)
            and ".." not in name
            and ext in TYPES
            and file.content_type in (TYPES[ext], "application/octet-stream"),
            "请检查文件名和格式，仅支持 JPG、PNG、MP4 和 PDF",
            422,
        )
        data = file.file.read(LIMIT + 1)
        require(data and len(data) == file.size, "附件为空或不完整", 422)
        with tempfile.NamedTemporaryFile(dir=DIRECTORY, prefix="e-", delete=False) as out:
            path = Path(out.name)
            cleanup.callback(path.unlink, missing_ok=True)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        try:
            scan(path)
        except OSError:
            raise HTTPException(503, "扫描服务不可用，请稍后重试") from None
        except ValueError:
            raise HTTPException(422, "附件未通过扫描") from None
        _validate(data, ext)
        result.append(
            dict(
                name=name,
                mime=TYPES[ext],
                size=len(data),
                key=path.name,
                digest=hashlib.sha256(data).hexdigest(),
            )
        )
    return result


def public(files):
    return [{k: f[k] for k in ("name", "mime", "size")} for f in files]


def download(meta):
    missing = "附件缺失或已损坏"
    require(re.fullmatch(r"e-[\w-]+", meta["key"]), missing, 404)
    path = DIRECTORY / meta["key"]
    try:
        require(not DIRECTORY.is_symlink() and not path.is_symlink() and path.is_file(), missing, 404)
        with path.open("rb") as stream:
            data = stream.read(LIMIT + 1)
    except OSError:
        raise HTTPException(404, missing) from None
    require(
        len(data) == meta["size"] and hashlib.sha256(data).hexdigest() == meta["digest"], missing, 409
    )
    return Response(
        data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(meta["name"], safe=""),
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cross-Origin-Resource-Policy": "same-origin",
        },
    )
