"""Supervised workplace practice, independent from course credit and written exams."""

import time
from typing import Annotated

from anyio import CapacityLimiter
from anyio.lowlevel import RunVar
from fastapi import APIRouter, HTTPException, Path, Request, Response
from pydantic import Field, StrictBool, ValidationError
from sqlalchemy import or_, select, update
from sqlalchemy.orm import aliased
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from . import evidence
from .auth import DB, Actor, Form, Label, add, allow, audit, current, get, permissions, require
from .db import Session
from .models import (
    Enrollment,
    Grade,
    Grant,
    Membership,
    Message,
    Permission,
    Plan,
    Practice,
    Project,
    Submission,
    Task,
    User,
)

router = APIRouter(prefix="/api/practice")
_uploads: RunVar[CapacityLimiter] = RunVar("practice-uploads")
Identifier = Annotated[int, Field(strict=True, gt=0, le=2147483647)]
PracticeID = Annotated[int, Path(gt=0, le=2147483647)]
Feedback = Annotated[str, Field(min_length=1, max_length=2000)]
Score = Annotated[int, Field(strict=True, ge=0, le=100)]


class Step(Form):
    title: Label
    critical: StrictBool


class ProjectForm(Form):
    title: Label
    steps: list[Step] = Field(min_length=1, max_length=20)


class PracticeAssignment(Form):
    project: Identifier
    learner: Identifier
    mentor: Identifier
    assessor: Identifier
    due: float = Field(strict=True, allow_inf_nan=False, lt=4102444800)


class Evidence(Form):
    record: str = Field(min_length=1, max_length=4000)
    note: str = Field(default="", max_length=2000)


class MentorReview(Form):
    submission: Identifier
    note: Feedback
    accept: StrictBool


class PracticalGrade(Form):
    submission: Identifier
    scores: list[Score] = Field(min_length=1, max_length=20)
    comment: Feedback


def practice_status(s, enrollment_id):
    """Status for the task/report views. Never expose evidence or reviewer feedback there."""
    row = s.execute(
        select(Practice.id, Submission.status, Grade.scores, Grade.veto)
        .outerjoin(Submission, Submission.practice == Practice.id)
        .outerjoin(Grade, Grade.submission == Submission.id)
        .where(Practice.enrollment == enrollment_id)
        .order_by(Submission.id.desc())
        .limit(1)
    ).first()
    if row is None:
        return None
    return {
        "id": row.id,
        "status": row.status or "assigned",
        "score": row.scores["total"] if row.scores is not None else None,
        "veto": bool(row.veto),
    }


def _template(project):
    return {"id": project.id, "title": project.title, "steps": project.rubric}


def _people(s):
    grants = set(
        s.execute(
            select(Membership.user, Permission.code)
            .join(Grant, Grant.role == Membership.role)
            .join(Permission, Permission.id == Grant.permission)
            .where(Permission.code.in_(["teach", "assess"]))
        )
    )
    return [
        {
            "id": uid,
            "name": name,
            "login": login,
            "teach": (uid, "teach") in grants,
            "assess": (uid, "assess") in grants,
        }
        for uid, name, login in s.execute(
            select(User.id, User.name, User.login).where(User.active).order_by(User.id)
        )
    ]


def _visible(stmt, u):
    if "assign" in u.perms and "report" in u.perms:
        return stmt
    scope = [Enrollment.user == u.id]
    if "teach" in u.perms:
        scope.append(Practice.mentor == u.id)
    if "assess" in u.perms:
        scope.append(Practice.assessor == u.id)
    if "assign" in u.perms:
        stmt = stmt.join(Plan, Plan.id == Task.plan)
        scope.append(Plan.owner == u.id)
    return stmt.where(or_(*scope))


@router.get(
    "/{id}/evidence/{submission}/{index}",
    summary="读取指定实操轮次的附件，序号从 1 开始",
    response_class=Response,
    responses={
        200: {
            "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}
        }
    },
)
def attachment(
    s: DB, u: Actor, id: PracticeID, submission: PracticeID, index: Annotated[int, Path(ge=1, le=3)]
):
    stmt = (
        select(Submission)
        .join(Practice, Practice.id == Submission.practice)
        .join(Enrollment, Enrollment.id == Practice.enrollment)
        .join(Task, Task.id == Enrollment.task)
        .where(Practice.id == id, Submission.id == submission)
    )
    entry = s.scalar(_visible(stmt, u))
    require(entry and index < len(entry.evidence), "未找到附件", 404)
    response = evidence.download(entry.evidence[index])
    audit(s, u, "查看实操附件", f"{id}/{submission}/{index}")
    return response


@router.get("")
def archive(s: DB, u: Actor):
    can_assign = "assign" in u.perms
    learner, mentor, assessor = aliased(User), aliased(User), aliased(User)
    stmt = (
        select(Practice, Project, Task.due, learner, mentor, assessor, Submission, Grade)
        .select_from(Practice)
        .join(Project, Project.id == Practice.project)
        .join(Enrollment, Enrollment.id == Practice.enrollment)
        .join(Task, Task.id == Enrollment.task)
        .join(learner, learner.id == Enrollment.user)
        .join(mentor, mentor.id == Practice.mentor)
        .join(assessor, assessor.id == Practice.assessor)
        .outerjoin(Submission, Submission.practice == Practice.id)
        .outerjoin(Grade, Grade.submission == Submission.id)
        .order_by(Practice.id.desc(), Submission.id)
    )
    stmt = _visible(stmt, u)
    items = {}
    for p, project, due, student, teacher, reviewer, entry, grade in s.execute(stmt):
        if p.id not in items:
            items[p.id] = {
                "id": p.id,
                "project": _template(project),
                "learner": {"id": student.id, "name": student.name},
                "mentor": {"id": teacher.id, "name": teacher.name},
                "assessor": {"id": reviewer.id, "name": reviewer.name},
                "due": due,
                "created": p.created,
                "status": "assigned",
                "history": [],
            }
        if entry:
            items[p.id]["status"] = entry.status
            items[p.id]["history"].append(
                {
                    "id": entry.id,
                    "created": entry.created,
                    "record": entry.evidence[0]["record"],
                    "note": entry.evidence[0]["note"],
                    "files": evidence.public(entry.evidence[1:]),
                    "status": entry.status,
                    "mentor_note": entry.mentor_note,
                    "grade": {**grade.scores, "veto": grade.veto} if grade else None,
                }
            )
    return {
        "can_assign": can_assign,
        "people": _people(s) if can_assign else [],
        "projects": [
            _template(project) for project in s.scalars(select(Project).order_by(Project.id.desc()))
        ]
        if can_assign
        else [],
        "items": list(items.values()),
    }


@router.post("/projects")
def project(s: DB, u: Actor, b: ProjectForm):
    allow(u, "assign")
    require(len({step.title for step in b.steps}) == len(b.steps), "评分步骤名称不能重复", 422)
    row = add(s, Project, title=b.title, rubric=[step.model_dump() for step in b.steps], owner=u.id)
    audit(s, u, "新增实操项目", row.id)
    return {"id": row.id}


def _locked(s, model, pk):
    # SQLite ignores FOR UPDATE. Acquire the write lock before reading the latest submission.
    if s.get_bind().dialect.name == "sqlite":
        s.execute(update(model).where(model.id == pk).values(created=model.created))
    return get(s, model, pk, True)


@router.post("/assign")
def assign(s: DB, u: Actor, b: PracticeAssignment):
    allow(u, "assign")
    people = {b.learner, b.mentor, b.assessor}
    require(len(people) == 3, "学员、导师、考评员必须是三位不同人员", 422)
    project = _locked(s, Project, b.project)
    users = {
        person.id: person
        for person in s.scalars(
            select(User).where(User.id.in_(people), User.active).order_by(User.id).with_for_update()
        )
    }
    require(len(users) == 3, "请选择在职人员", 422)
    require("teach" in permissions(s, users[b.mentor]), "导师须具有授课权限", 422)
    require("assess" in permissions(s, users[b.assessor]), "考评员须具有实操考评权限", 422)
    require(b.due > time.time(), "请设置未来截止时间", 422)
    duplicate = s.scalar(
        select(Practice.id)
        .join(Enrollment, Enrollment.id == Practice.enrollment)
        .join(Task, Task.id == Enrollment.task)
        .where(Practice.project == b.project, Enrollment.user == b.learner, Task.due == b.due)
        .limit(1)
    )
    require(not duplicate, "该学员在此截止时间已有同一实操任务", 409)
    plan = add(s, Plan, title=project.title, kind="实操培训", owner=u.id)
    task = add(
        s,
        Task,
        plan=plan.id,
        due=b.due,
        audience={"users": [b.learner], "departments": [], "positions": [], "everyone": False},
    )
    en = add(s, Enrollment, user=b.learner, dept=users[b.learner].dept, task=task.id)
    item = add(s, Practice, project=b.project, enrollment=en.id, mentor=b.mentor, assessor=b.assessor)
    for person, role in [(b.learner, "学员"), (b.mentor, "导师"), (b.assessor, "考评员")]:
        s.add(Message(user=person, body=f"新实操任务《{project.title}》，你是本次任务的{role}。"))
    audit(s, u, "下发实操任务", item.id)
    return {"id": item.id}


def _latest(s, practice):
    return s.scalar(
        select(Submission)
        .where(Submission.practice == practice)
        .order_by(Submission.id.desc())
        .limit(1)
    )


def _pending(s, practice, submission, status):
    latest = _latest(s, practice)
    require(
        latest and latest.id == submission and latest.status == status,
        "实操记录已更新或当前不可审核，请刷新后重试",
        409,
    )
    return latest


@router.post("/{id}/submit")
def submit(s: DB, u: Actor, id: PracticeID, b: Evidence):
    p = _locked(s, Practice, id)
    _check_submission(s, u, p)
    return _record(s, u, p, b, [])


def _check_submission(s, u, p):
    require(get(s, Enrollment, p.enrollment).user == u.id)
    latest = _latest(s, p.id)
    require(not latest or latest.status == "rework", "仅待提交或返工任务可以提交", 409)
    return latest.id if latest else None


def _preflight(request, id):
    with Session.begin() as s:
        u = current(request, s)
        return u.id, _check_submission(s, u, get(s, Practice, id))


def _finish_upload(request, id, body, uploads, snapshot):
    # Do not hold a database connection or a row lock while scanning or parsing files.
    with evidence.prepared(uploads) as files, Session.begin() as s:
        u = current(request, s)
        p = _locked(s, Practice, id)
        require((u.id, _check_submission(s, u, p)) == snapshot, "实操轮次已变化，请刷新后重新提交", 409)
        return _record(s, u, p, body, files)


@router.post(
    "/{id}/submit-files",
    summary="提交现场记录与本轮附件（合计最多 8 MiB）",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["record", "files"],
                        "properties": {
                            "record": {"type": "string", "minLength": 1, "maxLength": 4000},
                            "note": {"type": "string", "maxLength": 2000},
                            "files": {
                                "type": "array",
                                "minItems": 1,
                                "maxItems": 3,
                                "items": {"type": "string", "format": "binary"},
                            },
                        },
                    }
                }
            },
        }
    },
)
async def submit_files(id: PracticeID, request: Request):
    length = request.headers.get("content-length", "")
    require(
        length.isdecimal() and len(length) <= 10 and int(length) <= evidence.LIMIT + 65536,
        "附件合计不得超过 8 MiB",
        413,
    )
    require(
        request.headers.get("content-type", "").startswith("multipart/form-data;"),
        "请使用表单提交附件",
        415,
    )
    limiter = _uploads.get(None)
    if limiter is None:
        limiter = CapacityLimiter(3)
        _uploads.set(limiter)
    async with limiter:
        snapshot = await run_in_threadpool(_preflight, request, id)
        return await _receive(request, id, snapshot)


async def _receive(request, id, snapshot):
    async with request.form(max_files=3, max_fields=2, max_part_size=16384) as form:
        uploads = form.getlist("files")
        require(
            uploads
            and all(isinstance(f, UploadFile) for f in uploads)
            and not set(form) - {"files", "record", "note"}
            and len(form.getlist("record")) == 1
            and len(form.getlist("note")) <= 1,
            "请检查现场记录和附件",
            422,
        )
        try:
            body = Evidence(record=form["record"], note=form.get("note", ""))
        except ValidationError:
            raise HTTPException(422, "请填写现场记录（最多 4000 字），补充说明最多 2000 字") from None
        return await run_in_threadpool(_finish_upload, request, id, body, uploads, snapshot)


def _record(s, u, p, b, files):
    entry = add(s, Submission, practice=p.id, evidence=[b.model_dump(), *files], status="submitted")
    for index in range(1, len(files) + 1):
        audit(s, u, "提交实操附件", f"{p.id}/{entry.id}/{index}")
    title = get(s, Project, p.project).title
    s.add(Message(user=p.mentor, body=f"《{title}》学员已提交现场记录，请导师审核。"))
    audit(s, u, "提交实操记录", entry.id)
    return {"id": entry.id}


@router.post("/{id}/mentor")
def mentor(s: DB, u: Actor, id: PracticeID, b: MentorReview):
    allow(u, "teach")
    p = _locked(s, Practice, id)
    require(p.mentor == u.id)
    entry = _pending(s, p.id, b.submission, "submitted")
    entry.mentor_note = b.note
    entry.status = "reviewed" if b.accept else "rework"
    title = get(s, Project, p.project).title
    if b.accept:
        s.add(Message(user=p.assessor, body=f"《{title}》导师已放行，请进行实操评分。"))
    result = "导师已放行，等待考评。" if b.accept else "导师要求返工，请查看评语后重新提交。"
    s.add(Message(user=get(s, Enrollment, p.enrollment).user, body=f"《{title}》{result}"))
    audit(s, u, "实操导师放行" if b.accept else "实操导师退回", entry.id)
    return {"id": entry.id}


@router.post("/{id}/grade")
def grade(s: DB, u: Actor, id: PracticeID, b: PracticalGrade):
    allow(u, "assess")
    p = _locked(s, Practice, id)
    require(p.assessor == u.id)
    entry = _pending(s, p.id, b.submission, "reviewed")
    project = get(s, Project, p.project)
    require(len(b.scores) == len(project.rubric), "须逐项评分，分数项数与模板不符", 422)
    veto = any(
        step["critical"] and score < 60 for step, score in zip(project.rubric, b.scores, strict=True)
    )
    total = round(sum(b.scores) / len(b.scores), 2)
    passed = not veto and sum(b.scores) >= 80 * len(b.scores)
    entry.status = "passed" if passed else "rework"
    add(
        s,
        Grade,
        submission=entry.id,
        assessor=u.id,
        scores={"scores": b.scores, "comment": b.comment, "total": total},
        veto=veto,
    )
    result = "通过" if passed else "关键项未达标，请返工" if veto else "未达标，请返工"
    for person in [get(s, Enrollment, p.enrollment).user, p.mentor]:
        s.add(Message(user=person, body=f"《{project.title}》实操成绩 {total:g} 分，{result}。"))
    audit(s, u, "实操考评通过" if passed else "实操考评退回", entry.id)
    return {"id": entry.id}
