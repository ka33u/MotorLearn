import time
from typing import Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import func, select

from .auth import DB, Actor, Form, Label, add, allow, audit, fields, get, require
from .models import (
    Asset,
    Category,
    Chapter,
    Course,
    Edition,
    Enrollment,
    Event,
    Feedback,
    FileVersion,
    Job,
    Message,
    Note,
    Progress,
    Review,
    TaskCourse,
    Unit,
    User,
)

router = APIRouter(prefix="/api")


class CategoryIn(Form):
    name: Label
    parent: int | None = None


@router.post("/categories")
def category(s: DB, u: Actor, b: CategoryIn):
    allow(u, "teach")
    if b.parent:
        get(s, Category, b.parent)
    row = add(s, Category, **b.model_dump())
    audit(s, u, "新增课程分类", row.id)
    return {"id": row.id}


class UnitIn(Form):
    title: Label
    version: int
    required: bool = True


class ChapterIn(Form):
    title: Label
    units: list[UnitIn] = Field(min_length=1, max_length=100)


class Rules(Form):
    seconds: int = Field(default=0, ge=0, le=86400)
    video: int = Field(default=90, ge=1, le=100)
    document: int = Field(default=100, ge=1, le=100)
    minutes: int = Field(default=30, ge=1, le=10000)
    difficulty: Literal["入门", "进阶", "高级"] = "入门"
    tags: str = Field(default="", max_length=200)
    compulsory: bool = True


class Draft(Form):
    title: Label
    intro: str = Field(default="", max_length=3000)
    course: int | None = None
    category: int | None = None
    chapters: list[ChapterIn] = Field(min_length=1, max_length=100)
    rules: Rules = Field(default_factory=Rules)


@router.post("/courses")
def author(s: DB, u: Actor, b: Draft):
    allow(u, "teach")
    if b.category:
        get(s, Category, b.category)
    if b.course:
        c = get(s, Course, b.course, True)
        require(c.owner == u.id)
        c.category = b.category
    else:
        c = add(s, Course, owner=u.id, category=b.category)
    seq = (s.scalar(select(func.max(Edition.seq)).where(Edition.course == c.id)) or 0) + 1
    e = add(s, Edition, course=c.id, seq=seq, title=b.title, intro=b.intro, rules=b.rules.model_dump())
    require(
        any(unit.required for chapter in b.chapters for unit in chapter.units),
        "至少需要一个必学单元",
        422,
    )
    for i, ch in enumerate(b.chapters):
        chapter = add(s, Chapter, edition=e.id, title=ch.title, seq=i)
        for j, unit in enumerate(ch.units):
            v = get(s, FileVersion, unit.version)
            a = get(s, Asset, v.asset)
            require(a.owner == u.id or "review" in u.perms)
            require(
                v.approved and s.scalar(select(Job.status).filter_by(version=v.id)) == "ready",
                "只能编排审核通过的课件",
                409,
            )
            require(
                v.kind != "archive" or (a.downloadable and not unit.required),
                "压缩包只能作为可下载的选学附件",
                422,
            )
            add(s, Unit, chapter=chapter.id, seq=j, **unit.model_dump())
    audit(s, u, "编排课程版本", e.id)
    return {"id": e.id, "course": c.id}


@router.post("/courses/{eid}/{action}")
def transition(
    s: DB, u: Actor, eid: int, action: Literal["submit", "reject", "publish", "retire", "archive"]
):
    e = get(s, Edition, eid, True)
    c = get(s, Course, e.course)
    if action == "submit":
        allow(u, "teach")
        require(c.owner == u.id)
    else:
        allow(u, "review")
    source, target = {
        "submit": ("draft", "pending"),
        "reject": ("pending", "draft"),
        "publish": ("pending", "published"),
        "retire": ("published", "offline"),
        "archive": ("offline", "archived"),
    }[action]
    require(e.status == source, "版本状态已变化", 409)
    e.status = target
    add(s, Review, actor=u.id, entity="course", ref=eid, decision=action)
    audit(s, u, "课程 " + action, eid)
    if action in ("publish", "reject"):
        add(
            s,
            Message,
            user=c.owner,
            body=f"《{e.title}》V{e.seq} 已" + ("发布" if action == "publish" else "退回"),
        )
    return {"status": target}


def units(s, eid):
    return (
        select(Unit)
        .join(Chapter, Chapter.id == Unit.chapter)
        .where(Chapter.edition == eid)
        .order_by(Chapter.seq, Unit.seq)
    )


def completion(s, uid, eid):
    ids = list(s.scalars(units(s, eid).where(Unit.required).with_only_columns(Unit.id)))
    done = s.scalar(
        select(func.count())
        .select_from(Progress)
        .where(Progress.unit.in_(ids), Progress.user == uid, Progress.done)
    )
    return len(ids) > 0 and done == len(ids)


def progress_info(p, v):
    data = fields(p, "done", "position", "seconds", "updated")
    if v.kind in ("audio", "video"):
        percent = 100 * sum(end - start for start, end in p.covered) / v.info["duration"]
    else:
        pages = v.info.get("pages", 1)
        read = set(p.covered)
        data["read_pages"] = len(read)
        data["next_unread"] = next((n for n in range(1, pages + 1) if n not in read), None)
        percent = len(read) * 100 / pages
    return {**data, "percent": min(round(percent, 1), 100)}, percent


def course_info(s, e, uid=None):
    c = get(s, Course, e.course)
    rows = []
    for unit in s.scalars(units(s, e.id)):
        ch = get(s, Chapter, unit.chapter)
        v = get(s, FileVersion, unit.version)
        p = s.scalar(select(Progress).filter_by(user=uid, unit=unit.id)) if uid else None
        rows.append(
            {
                **fields(unit, "version", "title", "required", "chapter"),
                "section": ch.title,
                "kind": v.kind,
                "info": v.info,
                "progress": progress_info(p, v)[0] if p else {},
            }
        )
    fb = s.scalar(select(Feedback).filter_by(user=uid, edition=e.id)) if uid else None
    required = [r for r in rows if r["required"]]
    pct = int(100 * sum(bool(r["progress"].get("done")) for r in required) / max(len(required), 1))
    return {
        **fields(e, "course", "title", "seq", "intro", "rules", "status"),
        "owner": c.owner,
        "category": c.category,
        "teacher": get(s, User, c.owner).name,
        "units": rows,
        "percent": pct,
        "favorite": bool(fb and fb.favorite),
        "rating": fb.rating if fb else 0,
    }


@router.get("/courses")
def courses(s: DB, u: Actor):
    allow(u, "teach", "review", "assign")
    q = select(Edition).join(Course, Course.id == Edition.course)
    if "review" not in u.perms:
        q = q.where(
            ((Course.owner == u.id) & ("teach" in u.perms))
            | ((Edition.status == "published") & ("assign" in u.perms))
        )
    return {
        "courses": [course_info(s, e) for e in s.scalars(q.order_by(Edition.id.desc()))],
        "categories": [fields(c, "name", "parent") for c in s.scalars(select(Category))],
    }


def assigned(uid):
    visible = (
        select(TaskCourse.edition)
        .join(Enrollment, Enrollment.task == TaskCourse.task)
        .where(Enrollment.user == uid)
    )
    return select(Edition).where(Edition.status == "published", Edition.id.in_(visible))


@router.get("/learning")
def learning(s: DB, u: Actor):
    rows = [course_info(s, e, u.id) for e in s.scalars(assigned(u.id).order_by(Edition.id.desc()))]
    return {
        "courses": rows,
        "seconds": s.scalar(select(func.sum(Progress.seconds)).where(Progress.user == u.id)) or 0,
        "notes": [
            {**fields(n, "unit", "body"), "title": get(s, Unit, n.unit).title}
            for n in s.scalars(select(Note).where(Note.user == u.id).order_by(Note.id.desc()))
        ],
    }


def authorized(s, u, unit):
    ch = get(s, Chapter, unit.chapter)
    e = s.scalar(assigned(u.id).where(Edition.id == ch.edition))
    require(e, "该课程未指派或已下架")
    return e


class Heartbeat(Form):
    position: float = Field(ge=0, le=1000000, allow_inf_nan=False)
    nonce: Label
    mode: Literal["start", "tick", "finish", "pause"] = "tick"


def merge(intervals, start, end):
    result = []
    for a, b in sorted([*intervals, [start, end]]):
        if result and a <= result[-1][1] + 0.12:
            result[-1][1] = max(result[-1][1], b)
        else:
            result.append([a, b])
    return result


@router.post("/units/{unit_id}/heartbeat")
def beat(s: DB, u: Actor, unit_id: int, b: Heartbeat):
    get(s, User, u.id, True)
    unit = get(s, Unit, unit_id)
    e = authorized(s, u, unit)
    v = get(s, FileVersion, unit.version)
    p = s.scalar(select(Progress).filter_by(user=u.id, unit=unit_id))
    if not p:
        p = add(s, Progress, user=u.id, unit=unit_id)
    if s.scalar(select(Event.id).filter_by(progress=p.id, nonce=b.nonce)):
        return progress_info(p, v)[0]
    now = time.time()
    last = s.scalar(select(func.max(Progress.updated)).where(Progress.user == u.id))
    elapsed = max(0, now - last)
    dt = min(elapsed, 15) if elapsed < 30 and b.mode not in ("start", "pause") else 0
    media = v.kind in ("video", "audio")
    if media:
        duration = v.info["duration"]
        pos = min(duration, b.position)
        distance = pos - p.position
        if dt and 0 < distance <= dt * 2.1 + 0.4:
            p.covered = merge(p.covered, p.position, pos)
            dt = min(dt, distance / 0.7)
        else:
            dt = 0
    else:
        pages = v.info.get("pages", 1)
        pos = min(max(1, int(b.position)), pages)
        if b.mode != "pause":
            p.covered = sorted(set(p.covered) | {pos})
    p.seconds += dt
    p.updated = now
    p.position = pos
    add(s, Event, progress=p.id, nonce=b.nonce, seconds=dt, created=now)
    data, percent = progress_info(p, v)
    threshold = e.rules["video" if media else "document"]
    if b.mode == "finish" and percent + 0.01 >= threshold and p.seconds >= e.rules["seconds"]:
        p.done = True
        data["done"] = True
    return data


class TextIn(Form):
    body: str = Field(min_length=1, max_length=5000)


@router.post("/units/{unit_id}/notes")
def note(s: DB, u: Actor, unit_id: int, b: TextIn):
    authorized(s, u, get(s, Unit, unit_id))
    return {"id": add(s, Note, user=u.id, unit=unit_id, body=b.body).id}


class Rating(Form):
    favorite: bool
    rating: int = Field(ge=0, le=5)


@router.post("/feedback/{eid}")
def feedback(s: DB, u: Actor, eid: int, b: Rating):
    require(s.scalar(assigned(u.id).where(Edition.id == eid)))
    row = s.scalar(select(Feedback).filter_by(user=u.id, edition=eid))
    if not row:
        row = add(s, Feedback, user=u.id, edition=eid)
    row.rating, row.favorite = b.rating, b.favorite
