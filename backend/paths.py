"""Position paths release actual course versions one stage at a time."""

import time
from typing import Annotated

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import func, or_, select

from .auth import DB, Actor, Form, Label, add, allow, audit, get, require
from .models import (
    Attempt,
    Chapter,
    Edition,
    Enrollment,
    Message,
    Paper,
    PathStage,
    Plan,
    Position,
    Progress,
    Task,
    TaskCourse,
    TaskExam,
    Unit,
    User,
)

router = APIRouter(prefix="/api/paths")


def current_enrollments(uid):
    # Ordinary assignments remain personal. A position path grants access only in that position.
    position = Task.audience["path_position"].as_integer()
    return (
        select(Enrollment)
        .join(Task, Task.id == Enrollment.task)
        .join(User, User.id == Enrollment.user)
        .where(Enrollment.user == uid, or_(position.is_(None), position == User.position))
    )


def personal(s, uid, enrollment):
    require(
        s.scalar(
            current_enrollments(uid).where(Enrollment.id == enrollment).with_only_columns(Enrollment.id)
        )
    )


def assigned(uid):
    visible = (
        current_enrollments(uid)
        .join(TaskCourse, TaskCourse.task == Enrollment.task)
        .with_only_columns(TaskCourse.edition)
    )
    return select(Edition).where(Edition.status == "published", Edition.id.in_(visible))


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
    return bool(ids) and done == len(ids)


def stages(s, position):
    return list(s.scalars(select(PathStage).filter_by(position=position).order_by(PathStage.level)))


def records(s, uid, position):
    return {
        task.audience["path_stage"]: (en, task)
        for en, task in s.execute(
            select(Enrollment, Task)
            .join(Task, Task.id == Enrollment.task)
            .where(Enrollment.user == uid, Task.audience["path_position"].as_integer() == position)
        )
    }


def passed(s, enrollment, paper):
    if not paper:
        return True
    return any(
        a.score is not None and a.score >= a.snapshot["passing"]
        for a in s.scalars(
            select(Attempt).filter_by(enrollment=enrollment, paper=paper, state="graded")
        )
    )


def advance(s, user):
    """Call in the same write transaction as hiring, transfer, final grade or course completion."""
    if not user.active or not user.position:
        return 0
    path = stages(s, user.position)
    if not path:
        return 0
    s.flush()
    already = records(s, user.id, user.position)
    count = 0
    for stage in path:
        spec = stage.requirements
        editions = spec["courses"]
        if stage.id not in already:
            if any(get(s, Edition, eid).status != "published" for eid in editions):
                break
            plan = add(
                s, Plan, kind="岗位学习", title=f"L{stage.level} · {stage.title}", owner=spec["owner"]
            )
            task = add(
                s,
                Task,
                plan=plan.id,
                due=time.time() + spec["days"] * 86400,
                audience={"path_position": user.position, "path_stage": stage.id},
            )
            en = add(s, Enrollment, task=task.id, user=user.id, dept=user.dept)
            for eid in editions:
                add(s, TaskCourse, task=task.id, edition=eid)
            if spec["paper"]:
                add(s, TaskExam, task=task.id, paper=spec["paper"])
            s.add(
                Message(
                    user=user.id, body=f"已解锁岗位学习《{plan.title}》，请在 {spec['days']} 天内完成。"
                )
            )
            audit(s, None, "自动指派岗位阶段", f"员工 {user.id} / 阶段 {stage.id} / 任务 {task.id}")
            count += 1
        else:
            en, _ = already[stage.id]
        if not all(completion(s, user.id, eid) for eid in editions) or not passed(
            s, en.id, spec["paper"]
        ):
            break
    return count


def view(s, position, user=None):
    if not position:
        return {"position": "", "stages": []}
    name = get(s, Position, position).name
    result = []
    prev = records(s, user.id, position) if user else {}
    for stage in stages(s, position):
        spec = stage.requirements
        en, task = prev.get(stage.id, (None, None))
        courses = []
        for eid in spec["courses"]:
            ed = get(s, Edition, eid)
            courses.append(
                {
                    "id": eid if en or not user else None,
                    "title": ed.title,
                    "seq": ed.seq,
                    "online": ed.status == "published",
                    "done": bool(en and completion(s, user.id, eid)),
                }
            )
        pid = spec["paper"]
        exam_pass = bool(en and passed(s, en.id, pid))
        status = "locked"
        if en:
            status = "done" if all(c["done"] for c in courses) and exam_pass else "active"
        result.append(
            {
                "id": stage.id,
                "level": stage.level,
                "title": stage.title,
                "goal": spec["goal"],
                "days": spec["days"],
                "status": status,
                "courses": courses,
                "due": task.due if task else None,
                "enrollment": en.id if en else None,
                "paper": get(s, Paper, pid).title if pid else None,
                "passed": exam_pass if pid else None,
            }
        )
    return {"position": name, "stages": result}


@router.get("")
def mine(s: DB, u: Actor):
    return view(s, u.position, u)


@router.get("/setup")
def setup(s: DB, u: Actor, position: int = 0):
    allow(u, "assign")
    positions = [
        {"id": p.id, "name": p.name} for p in s.scalars(select(Position).order_by(Position.name))
    ]
    count = s.scalar(
        select(func.count()).select_from(User).where(User.position == position, User.active)
    )
    return {
        **view(s, position),
        "positions": positions,
        "count": count,
        "courses": [
            {"id": ed.id, "name": f"{ed.title} · V{ed.seq}"}
            for ed in s.scalars(
                select(Edition).where(Edition.status == "published").order_by(Edition.id.desc())
            )
        ],
        "papers": [
            {"id": p.id, "name": p.title} for p in s.scalars(select(Paper).order_by(Paper.id.desc()))
        ],
    }


Positive = Annotated[int, Field(gt=0, le=2147483647, strict=True)]


class Stage(Form):
    position: Positive
    level: int = Field(ge=1, le=20, strict=True)
    title: Label
    goal: str = Field(default="", max_length=500)
    days: int = Field(ge=1, le=365, strict=True)
    courses: list[Positive] = Field(min_length=1, max_length=20)
    paper: Positive | None = None


@router.post("")
def append(s: DB, u: Actor, b: Stage):
    allow(u, "assign")
    pos = get(s, Position, b.position, True)
    path = stages(s, pos.id)
    require(b.level == len(path) + 1, "岗位阶段已变化，请刷新后按顺序添加", 409)
    chosen = set(b.courses)
    require(len(chosen) == len(b.courses), "阶段内不能重复选择同一课程版本", 422)
    require(
        all(chosen.isdisjoint(p.requirements["courses"]) for p in path), "此版本已用于前序阶段", 409
    )
    for eid in sorted(chosen):
        require(get(s, Edition, eid, True).status == "published", "请选择已发布的课程", 409)
    if b.paper:
        get(s, Paper, b.paper)
    spec = b.model_dump(include={"days", "courses", "paper", "goal"})
    row = add(
        s,
        PathStage,
        position=pos.id,
        level=b.level,
        title=b.title,
        requirements={**spec, "owner": u.id},
    )
    assigned_count = 0
    for person in s.scalars(
        select(User).where(User.active, User.position == pos.id).order_by(User.id).with_for_update()
    ):
        assigned_count += advance(s, person)
    audit(s, u, "发布岗位学习阶段", row.id)
    return {"id": row.id, "assigned": assigned_count}


@router.post("/{enrollment}/reopen")
def reopen(s: DB, u: Actor, enrollment: int):
    """Reopen one blocked position exam without changing the source paper or prior results."""
    allow(u, "assign")
    en = get(s, Enrollment, enrollment, True)
    task = get(s, Task, en.task, True)
    plan = get(s, Plan, task.plan)
    require("report" in u.perms or plan.owner == u.id)
    renewal = task.audience.get("renewal_certificate")
    require(task.audience.get("path_stage") or renewal, "仅支持岗位或技能复训任务", 409)
    employee = get(s, User, en.user, True)
    require(
        employee.active and (renewal or employee.position == task.audience["path_position"]),
        "员工已离岗",
        409,
    )
    pid = s.scalar(select(TaskExam.paper).filter_by(task=task.id))
    require(pid, "阶段未设置考试", 409)
    history = list(s.scalars(select(Attempt).filter_by(enrollment=en.id, paper=pid)))
    require(
        all(a.state == "graded" and a.score < a.snapshot["passing"] for a in history),
        "已通过、正在考试或等待阅卷",
        409,
    )
    now = time.time()
    extra = task.audience.get("extra_tries", 0)
    exhausted = len(history) >= get(s, Paper, pid).tries + extra
    require(exhausted or task.due <= now, "仍可参加考试，请刷新", 409)
    if exhausted:
        task.audience = {**task.audience, "extra_tries": extra + 1}
    previous = task.due
    task.due = max(previous, now + 7 * 86400)
    add(s, Message, user=en.user, body=f"《{plan.title}》已重新开放考试，请在培训任务中查看。")
    audit(
        s,
        u,
        "开放复训补考" if renewal else "开放岗位补考",
        f"任务 {task.id} / 原截止 {previous} / 新截止 {task.due} / 增加 {int(exhausted)} 次",
    )
    return {"due": task.due, "extra_tries": extra + int(exhausted)}
