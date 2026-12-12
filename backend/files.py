import hashlib
import hmac
import os
import re
import time
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response
from pydantic import Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from .auth import DB, Actor, Form, Label, add, allow, audit, fields, get, require
from .captions import LANGUAGES, normalize
from .db import root
from .models import (
    Asset,
    Chapter,
    Course,
    Edition,
    FileVersion,
    Folder,
    Job,
    Review,
    Unit,
    Upload,
)
from .paths import assigned

router = APIRouter(prefix="/api")
types = {
    "office": "ppt pptx doc docx xls xlsx",
    "pdf": "pdf",
    "video": "mp4 mov avi mkv wmv flv webm m4v",
    "audio": "mp3 wav aac m4a",
    "image": "jpg jpeg png gif webp",
    "text": "txt md markdown html htm",
    "archive": "zip",
}
kinds = {ext: kind for kind, extensions in types.items() for ext in extensions.split()}
limit = int(os.getenv("MAX_UPLOAD_MB", "1024")) * 1024**2
key = os.environ["SIGNING_KEY"].encode()
if len(key) < 32:
    raise ValueError("SIGNING_KEY 至少 32 字节")


def raw(digest):
    return root / "original" / digest[:2] / digest


def output(vid):
    return root / "preview" / str(vid)


def can_read(s, u, v):
    asset = get(s, Asset, v.asset)
    if "review" in u.perms or (asset.owner == u.id and "teach" in u.perms):
        return True
    if not v.approved:
        return False
    q = (
        select(Unit.id)
        .join(Chapter, Chapter.id == Unit.chapter)
        .join(Edition, Edition.id == Chapter.edition)
        .where(Unit.version == v.id)
    )
    if "teach" in u.perms and s.scalar(
        q.join(Course, Course.id == Edition.course).where(Course.owner == u.id)
    ):
        return True
    return bool(s.scalar(q.where(Edition.id.in_(assigned(u.id).with_only_columns(Edition.id)))))


class Start(Form):
    filename: Label
    size: int = Field(gt=0, le=limit)
    digest: str = Field(pattern="^[a-f0-9]{64}$")
    asset: int | None = None


@router.post("/uploads")
def start(s: DB, u: Actor, b: Start):
    allow(u, "teach")
    require(
        not re.search(r"[/\\:\x00-\x1f]", b.filename) and Path(b.filename).suffix[1:].lower() in kinds,
        "文件名或格式不支持",
        422,
    )
    if b.asset:
        require(get(s, Asset, b.asset).owner == u.id)
    row = s.scalar(select(Upload).filter_by(owner=u.id, **b.model_dump()).order_by(Upload.id.desc()))
    if not row:
        row = add(s, Upload, owner=u.id, **b.model_dump())
    return fields(row, "received", "version")


def chunk(s, u, uid, offset, data):
    row = get(s, Upload, uid, True)
    require(row.owner == u.id)
    require(not row.version and row.received == offset, "偏移已变更，重新选择原文件继续", 409)
    require(0 < len(data) <= 4 * 1024**2 and offset + len(data) <= row.size, "分片长度错误", 422)
    tmp = root / f"upload-{uid}.part"
    with tmp.open("r+b" if offset else "wb") as f:
        f.seek(offset)
        f.write(data)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())
    row.received += len(data)
    return {"received": row.received}


@router.put("/uploads/{uid}")
async def append(s: DB, u: Actor, uid: int, offset: int, request: Request):
    allow(u, "teach")
    size = request.headers.get("content-length", "")
    require(size.isdigit() and int(size) <= 4 * 1024**2, "请按 4 MiB 以内分片上传", 413)
    return await run_in_threadpool(chunk, s, u, uid, offset, await request.body())


@router.post("/uploads/{uid}/finish")
def finish(s: DB, u: Actor, uid: int):
    allow(u, "teach")
    row = get(s, Upload, uid, True)
    require(row.owner == u.id)
    if row.version:
        return {"id": row.version, "duplicate": True}
    tmp = root / f"upload-{uid}.part"
    require(row.received == row.size and tmp.is_file(), "文件尚未传完", 409)
    with tmp.open("rb") as f:
        actual = hashlib.file_digest(f, "sha256").hexdigest()
    if actual != row.digest:
        row.received = 0
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": "文件哈希不一致，请重新选择原件"}, 422)
    target = raw(actual)
    target.parent.mkdir(exist_ok=True, parents=True)
    try:
        os.link(tmp, target)
    except FileExistsError:
        require(
            target.is_file() and target.stat().st_size == row.size, "已存文件异常，请联系管理员", 409
        )
    if row.asset:
        a = get(s, Asset, row.asset, True)
        require(a.owner == u.id)
    else:
        a = add(s, Asset, owner=u.id, name=row.filename)
    old = s.scalar(select(FileVersion).filter_by(asset=a.id, digest=actual))
    if not old:
        seq = (
            s.scalar(
                select(FileVersion.seq)
                .where(FileVersion.asset == a.id)
                .order_by(FileVersion.seq.desc())
            )
            or 0
        ) + 1
        v = add(
            s,
            FileVersion,
            asset=a.id,
            filename=row.filename,
            seq=seq,
            digest=actual,
            size=row.size,
            kind=kinds[Path(row.filename).suffix[1:].lower()],
        )
        add(s, Job, version=v.id)
        audit(s, u, "上传课件版本", v.id)
    row.version = old.id if old else v.id
    s.info.setdefault("cleanup", []).append(tmp)
    s.flush()
    return {"id": row.version, "duplicate": bool(old)}


class FolderIn(Form):
    name: Label
    parent: int | None = None


@router.post("/folders")
def folder(s: DB, u: Actor, b: FolderIn):
    allow(u, "teach")
    if b.parent:
        require(get(s, Folder, b.parent).owner == u.id)
    return {"id": add(s, Folder, owner=u.id, **b.model_dump()).id}


class Metadata(Form):
    name: Label
    folder: int | None = None
    tags: str = Field(max_length=300)
    downloadable: bool


@router.put("/assets/{aid}")
def metadata(s: DB, u: Actor, aid: int, b: Metadata):
    allow(u, "teach")
    a = get(s, Asset, aid)
    require(a.owner == u.id)
    if b.folder:
        require(get(s, Folder, b.folder).owner == u.id)
    for k, value in b.model_dump().items():
        setattr(a, k, value)
    audit(s, u, "更改课件权限与标签", aid)


@router.get("/assets")
def assets(s: DB, u: Actor, q: str = ""):
    allow(u, "teach", "review")
    stmt = (
        select(Asset, FileVersion, Job)
        .join(FileVersion, FileVersion.asset == Asset.id)
        .join(Job, Job.version == FileVersion.id)
        .order_by(FileVersion.id.desc())
    )
    if "review" not in u.perms:
        stmt = stmt.where(Asset.owner == u.id)
    if q:
        stmt = stmt.where((Asset.name + Asset.tags + FileVersion.content).icontains(q, autoescape=True))
    # The worker dequeues by id. Expose only an aggregate count, never other authors' files.
    ahead = {
        jid: rank
        for rank, jid in enumerate(
            s.scalars(select(Job.id).where(Job.status == "queued").order_by(Job.id))
        )
    }
    now = time.time()
    data = []
    for a, v, j in s.execute(stmt):
        data.append(
            {
                **fields(v, "filename", "seq", "size", "approved", "asset", "info", "kind"),
                "owner": a.owner,
                "folder": a.folder,
                "tags": a.tags,
                "name": a.name,
                "downloadable": a.downloadable,
                "state": j.status,
                "progress": j.progress,
                "ahead": ahead.get(j.id) if j.status == "queued" else None,
                "waiting": max(0, int(now - j.updated)) if j.status == "queued" else None,
                "attempts": j.attempts,
                "updated": j.updated,
                "error": j.error,
                "references": list(
                    s.scalars(
                        select(Edition.title)
                        .join(Chapter, Chapter.edition == Edition.id)
                        .join(Unit, Unit.chapter == Chapter.id)
                        .where(Unit.version == v.id)
                        .distinct()
                    )
                ),
            }
        )
    return {
        "files": data,
        "folders": [
            fields(f, "name", "parent") for f in s.scalars(select(Folder).where(Folder.owner == u.id))
        ],
    }


@router.post("/versions/{vid}/{action}")
def process(s: DB, u: Actor, vid: int, action: str):
    v = get(s, FileVersion, vid, True)
    job = s.scalar(select(Job).filter_by(version=vid))
    if action == "confirm-captions":
        allow(u, "review")
        track = v.info.get("captions", {})
        require(
            v.kind == "video"
            and not v.approved
            and job.status == "ready"
            and track.get("source") == "whisper"
            and track.get("reviewed") is False,
            "没有待校对的自动字幕",
            409,
        )
        v.info = {**v.info, "captions": {**track, "reviewed": True}}
        add(s, Review, actor=u.id, entity="file", ref=vid, decision="confirm-captions")
    elif action == "retry":
        allow(u, "teach", "review")
        require(can_read(s, u, v) and job.status == "failed", "只能重试失败任务", 409)
        job.status, job.error, job.progress, job.updated = "queued", "", 0, time.time()
    else:
        allow(u, "review")
        require(action == "approve" and job.status == "ready", "尚未完成转换", 409)
        require(
            v.info.get("captions", {}).get("reviewed") is not False,
            "请先校对并确认自动字幕，或替换为人工字幕",
            409,
        )
        v.approved = True
        add(s, Review, actor=u.id, entity="file", ref=vid, decision=action)
    audit(s, u, "课件 " + action, vid)


@router.put(
    "/captions/{vid}",
    summary="提交待审视频的纯文本 WebVTT 字幕",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"text/vtt": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def captions(s: DB, u: Actor, vid: int, lang: str, request: Request):
    allow(u, "teach", "review")
    require(lang in LANGUAGES, "请选择支持的字幕语言", 422)
    size = request.headers.get("content-length", "")
    require(size.isdigit() and 0 < int(size) <= 1024**2, "字幕需在 1 MiB 以内", 413)
    data = await request.body()
    require(len(data) == int(size), "字幕文件不完整", 422)
    return await run_in_threadpool(save_captions, s, u, vid, lang, data)


def save_captions(s, u, vid, lang, data):
    v = get(s, FileVersion, vid, True)
    require(can_read(s, u, v))
    require(
        v.kind == "video"
        and not v.approved
        and s.scalar(select(Job.status).filter_by(version=vid)) == "ready",
        "仅允许为转换完成、待审核的视频添加字幕",
        409,
    )
    v.content, count = normalize(data, v.info["duration"])
    track = {"lang": lang, "label": LANGUAGES[lang], "count": count}
    v.info = {**v.info, "captions": track}
    audit(s, u, "设置视频字幕", vid)
    return track


def sign(u, vid, expiry):
    return hmac.digest(key, f"{u.id}:{u.session}:{vid}:{expiry}".encode(), "sha256").hex()


@router.get("/access/{vid}")
def access(s: DB, u: Actor, vid: int):
    v = get(s, FileVersion, vid)
    require(can_read(s, u, v))
    require(s.scalar(select(Job.status).filter_by(version=vid)) == "ready", "未通过校验或仍在转换", 409)
    expiry = int(time.time()) + 900
    asset = get(s, Asset, v.asset)
    preview = output(vid) / "preview.pdf"
    mark = hmac.digest(key, f"{u.id}/{vid}/{expiry}".encode(), "sha256").hex()[:10].upper()
    audit(s, u, "课件预览", f"{vid} · {mark}")
    return {
        "base": f"/api/media/{vid}/{expiry}/{sign(u, vid, expiry)}/",
        "info": v.info,
        "kind": v.kind,
        "watermark": f"内部学习 · {mark}",
        "preview_size": preview.stat().st_size if preview.is_file() else None,
        "download": asset.downloadable or asset.owner == u.id or "review" in u.perms,
    }


@router.get("/media/{vid}/{expiry}/{signature}/{filename}")
def media(s: DB, u: Actor, vid: int, expiry: int, signature: str, filename: str):
    require(
        expiry >= time.time() and hmac.compare_digest(signature.encode(), sign(u, vid, expiry).encode())
    )
    v = get(s, FileVersion, vid)
    require(can_read(s, u, v))
    require(s.scalar(select(Job.status).filter_by(version=vid)) == "ready")
    step = re.fullmatch(r"step-([1-9][0-9]{0,3})-(0|[1-9][0-9]?)\.png", filename)
    if step:
        require(
            v.kind == "office" and int(step[2]) < v.info.get("steps", {}).get(step[1], 0),
            "没有该演示步骤",
            404,
        )
    if filename == "master.m3u8":
        require(v.kind == "video" and v.info.get("adaptive"), "没有自适应清单", 404)
    if filename == "motion.webp":
        require(v.kind == "image" and v.info.get("animated"), "没有动态预览", 404)
    if filename == "captions.vtt":
        require(v.kind == "video" and v.info.get("captions"), "未添加字幕", 404)
        return Response(v.content, media_type="text/vtt")
    if filename == "original":
        a = get(s, Asset, v.asset)
        require(a.downloadable or a.owner == u.id or "review" in u.perms)
        audit(s, u, "下载原件", vid)
        return FileResponse(raw(v.digest), filename=v.filename, media_type="application/octet-stream")
    require(
        step
        or filename == "master.m3u8"
        or re.fullmatch(
            r"(preview\.pdf|audio\.m4a|image\.png|motion\.webp|cover\.jpg|content\.txt|\d+\.m3u8|\d+-\d+\.ts)",
            filename,
        ),
        "文件不存在",
        404,
    )
    path = output(vid) / filename
    require(path.is_file() and not path.is_symlink(), "文件不存在", 404)
    mime = {
        ".m3u8": "application/vnd.apple.mpegurl",
        ".ts": "video/mp2t",
        ".txt": "text/plain",
        ".webp": "image/webp",
        ".m4a": "audio/mp4",
    }
    return FileResponse(path, media_type=mime.get(path.suffix))
