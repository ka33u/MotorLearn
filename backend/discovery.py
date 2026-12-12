"""Look inside approved material of a learner's current, published assignments."""

import re
from functools import partial
from unicodedata import normalize

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from sqlalchemy import case, event, func, literal_column, select

from .auth import DB, Actor, require
from .captions import timestamp
from .db import engine, root
from .models import Chapter, Edition, FileVersion, Job, Unit
from .paths import assigned

router = APIRouter(prefix="/api/learning")
LIMIT = 60
CJK = r"\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff"
WRAP = re.compile(rf"(?<=[{CJK}])\s*\n\s*(?=[{CJK}])")


if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def _register_normalization(connection, _):
        connection.create_function("ml_nfkc", 1, partial(normalize, "NFKC"), deterministic=True)


def _candidate(term, dialect):
    # Keep candidate filtering in SQL. Only cue bodies can match, never VTT headers or timestamps.
    if dialect == "postgresql":
        text = func.normalize(FileVersion.content, literal_column("NFKC"))
        compact = func.translate(text, " \t\n\r", "")
    else:
        text = func.ml_nfkc(FileVersion.content)
        compact = func.replace(func.replace(func.replace(text, "\n", ""), "\t", ""), " ", "")
    return case(
        (FileVersion.kind == "video", compact.icontains("".join(term.split()), autoescape=True)),
        else_=text.icontains(term, autoescape=True),
    )


def available(uid):
    return (
        select(Chapter.edition, Unit.id, FileVersion)
        .select_from(Unit)
        .join(Chapter, Chapter.id == Unit.chapter)
        .join(FileVersion, FileVersion.id == Unit.version)
        .join(Job, Job.version == FileVersion.id)
        .where(
            Chapter.edition.in_(assigned(uid).with_only_columns(Edition.id)),
            FileVersion.approved,
            Job.status == "ready",
        )
    )


@router.get("/{edition}/cover")
def cover(s: DB, u: Actor, edition: int):
    # This endpoint never returns the original, never trusts a client-supplied file ID.
    vid = s.scalar(
        available(u.id)
        .where(Chapter.edition == edition, FileVersion.kind.in_(["office", "pdf", "video"]))
        .with_only_columns(FileVersion.id)
        .order_by(Chapter.seq, Unit.seq)
        .limit(1)
    )
    require(vid, "课程封面不可用", 404)
    path = root / "preview" / str(vid) / "cover.jpg"
    require(path.is_file(), "课程封面不可用", 404)
    return FileResponse(path, media_type="image/jpeg")


def passages(kind, info, text):
    if kind == "video":
        for block in text.split("\n\n")[1:]:
            times, _, body = block.partition("\n")
            start, sep, _ = times.partition(" --> ")
            if sep:
                yield "字幕", timestamp(start) / 1000, body
    elif kind in ("pdf", "office"):
        lines = text.split("\n")
        numbers = info.get("index_page_numbers", [])
        # Historical indexes skipped blank pages. Do not guess a page number there.
        if not numbers and not info.get("ocr") and len(lines) == info.get("pages"):
            numbers = list(range(1, 1 + len(lines)))
        ocr = info.get("ocr", {}).get("pages", 0)
        for i, line in enumerate(lines):
            page = numbers[i] if i < len(numbers) else None
            yield ("扫描页" if i >= len(lines) - ocr else "正文"), page, line
    else:
        yield "图片文字" if kind == "image" else "正文", None, text


@router.get("/search")
def search(s: DB, u: Actor, q: str = Query(min_length=1, max_length=100)):
    term = normalize("NFKC", q).strip()
    require(1 <= len(term) <= 100 and "\0" not in term, "请输入 1 至 100 个有效字符", 422)
    query = (
        available(u.id)
        .where(_candidate(term, s.get_bind().dialect.name))
        .with_only_columns(
            Chapter.edition, Unit.id, FileVersion.kind, FileVersion.info, FileVersion.content
        )
        .order_by(Chapter.edition.desc(), Chapter.seq, Unit.seq)
        .execution_options(yield_per=8)
    )
    pattern = re.compile(re.escape(term), re.IGNORECASE)
    caption = re.compile(re.escape(" ".join(term.split())), re.IGNORECASE)
    hits = []
    for eid, uid, kind, info, content in s.execute(query):
        count = 0
        for source, at, body in passages(kind, info, content):
            body = normalize("NFKC", body)
            if kind == "video":
                joined = " ".join(body.split())
                match = caption.search(joined)
                if not match and "\n" in body:
                    joined = " ".join(WRAP.sub("", body).split())
                    match = caption.search(joined)
                body = joined
            else:
                match = pattern.search(body)
            if not match:
                continue
            if len(hits) == LIMIT:
                return {"hits": hits, "more": True}
            before = body[max(0, match.start() - 32) : match.start()]
            after = body[match.end() : match.end() + 52]
            hits.append(
                {
                    "course": eid,
                    "unit": uid,
                    "source": source,
                    "at": at,
                    "before": before,
                    "match": match.group(),
                    "after": after,
                }
            )
            count += 1
            if count == 3:
                break
    return {"hits": hits, "more": False}
