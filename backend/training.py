import time
from io import BytesIO

from fastapi import APIRouter, Response
from openpyxl import Workbook
from pydantic import Field
from sqlalchemy import func, or_, select

from .auth import DB, Actor, Form, Label, add, allow, audit, fields, get, require, subtree
from .exams import attempts, expire
from .models import (
    Chapter,
    Department,
    Edition,
    Enrollment,
    Message,
    Paper,
    Plan,
    Position,
    Progress,
    Task,
    TaskCourse,
    TaskExam,
    Unit,
    User,
)
from .paths import completion, current_enrollments
from .practice import practice_status

router = APIRouter(prefix="/api")


class Assignment(Form):
    title: Label
    kind: Label
    due: float = Field(allow_inf_nan=False)
    courses: list[int] = Field(default_factory=list, max_length=100)
    papers: list[int] = Field(default_factory=list, max_length=100)
    users: list[int] = Field(default_factory=list)
    departments: list[int] = Field(default_factory=list)
    positions: list[int] = Field(default_factory=list)
    everyone: bool = False


@router.post("/tasks")
def assign(s: DB, u: Actor, b: Assignment):
    allow(u, "assign")
    require(
        time.time() < b.due < 4102444800 and (b.courses or b.papers),
        "须设未来截止时间并选择课程或考试",
        422,
    )
    plan = add(s, Plan, title=b.title, kind=b.kind, owner=u.id)
    t = add(
        s,
        Task,
        plan=plan.id,
        due=b.due,
        audience=b.model_dump(include={"users", "departments", "positions", "everyone"}),
    )
    for eid in set(b.courses):
        require(get(s, Edition, eid, True).status == "published", "只能指派已发布的课程", 409)
        add(s, TaskCourse, task=t.id, edition=eid)
    for pid in set(b.papers):
        get(s, Paper, pid)
        add(s, TaskExam, task=t.id, paper=pid)
    audience = select(User).where(User.active)
    if not b.everyone:
        audience = audience.where(
            or_(
                User.id.in_(b.users),
                User.dept.in_(subtree(s, b.departments)),
                User.position.in_(b.positions),
            )
        )
    users = list(s.scalars(audience))
    require(users, "请选择有效培训对象", 422)
    for person in users:
        add(s, Enrollment, user=person.id, task=t.id, dept=person.dept)
        s.add(Message(user=person.id, body=f"收到新培训《{plan.title}》，请在培训任务中查看截止时间。"))
    audit(s, u, "下发培训任务", t.id)
    return {"id": t.id, "count": len(users)}


def describe(s, en):
    t = get(s, Task, en.task)
    p = get(s, Plan, t.plan)
    courses = []
    seconds = 0
    for eid in s.scalars(select(TaskCourse.edition).filter_by(task=t.id)):
        e = get(s, Edition, eid)
        courses.append(
            {"id": eid, "title": e.title, "status": e.status, "done": completion(s, en.user, eid)}
        )
        seconds += sum(
            s.scalars(
                select(Progress.seconds)
                .join(Unit, Unit.id == Progress.unit)
                .join(Chapter, Chapter.id == Unit.chapter)
                .where(Progress.user == en.user, Chapter.edition == eid)
            )
        )
    exams = []
    for pid in s.scalars(select(TaskExam.paper).filter_by(task=t.id)):
        paper = get(s, Paper, pid)
        history = attempts(s, en.id, pid)
        exams.append(
            {
                **fields(paper, "title", "minutes", "passing"),
                "tries": paper.tries + t.audience.get("extra_tries", 0),
                "history": history,
                "passed": any(a["passed"] for a in history),
            }
        )
    learned = all(c["done"] for c in courses)
    practice = practice_status(s, en.id) if not courses and not exams else None
    done = (
        practice["status"] == "passed"
        if practice
        else bool(courses or exams) and learned and all(e["passed"] for e in exams)
    )
    return {
        **fields(en, "task", "user"),
        "title": p.title,
        "kind": p.kind,
        "due": t.due,
        "courses": courses,
        "exams": exams,
        "practice": practice,
        "learned": learned,
        "done": done,
        "seconds": round(seconds, 1),
        "overdue": not done and time.time() > t.due,
        "can_reopen": bool(
            (t.audience.get("path_stage") or t.audience.get("renewal_certificate"))
            and exams
            and not exams[0]["passed"]
            and (time.time() > t.due or len(exams[0]["history"]) >= exams[0]["tries"])
            and all(a["state"] == "graded" for a in exams[0]["history"])
            and (
                t.audience.get("renewal_certificate")
                or t.audience["path_position"] == get(s, User, en.user).position
            )
            and get(s, User, en.user).active
        ),
    }


@router.get("/tasks")
def mine(s: DB, u: Actor):
    expire(s, u.id)
    return [
        describe(s, en) for en in s.scalars(current_enrollments(u.id).order_by(Enrollment.id.desc()))
    ]


@router.post("/tasks/{tid}/remind")
def remind(s: DB, u: Actor, tid: int):
    allow(u, "assign")
    task = get(s, Task, tid)
    require("report" in u.perms or get(s, Plan, task.plan).owner == u.id)
    count = 0
    for en in s.scalars(select(Enrollment).filter_by(task=tid)):
        info = describe(s, en)
        if (
            task.audience.get("path_position")
            and task.audience["path_position"] != get(s, User, en.user).position
        ):
            continue
        if not info["done"] and get(s, User, en.user).active:
            add(
                s,
                Message,
                user=en.user,
                body=(
                    f"实操提醒：《{info['title']}》尚未通过，请在实操带教中查看进度。"
                    if info["practice"]
                    else f"培训提醒：《{info['title']}》尚未完成，请及时学习和考试。"
                ),
            )
            count += 1
    audit(s, u, "培训催办", tid)
    return {"count": count}


def reports(s, u, dept, position, person, start, end):
    allow(u, "report", "dept", "assign")
    expire(s)
    # Position paths record the position at assignment. Ordinary tasks have no such snapshot.
    task_position = func.coalesce(Task.audience["path_position"].as_integer(), User.position)
    q = (
        select(Enrollment, User, Position.name)
        .join(User, User.id == Enrollment.user)
        .join(Task, Task.id == Enrollment.task)
        .outerjoin(Position, Position.id == task_position)
        .where(Enrollment.created >= start, Enrollment.created < end)
    )
    if "report" not in u.perms and "assign" in u.perms:
        q = q.join(Plan, Plan.id == Task.plan).where(Plan.owner == u.id)
    elif "report" not in u.perms:
        scope = subtree(s, [u.dept]) if u.dept else set()
        q = q.where(Enrollment.dept.in_(scope), User.dept.in_(scope))
    if dept:
        q = q.where(Enrollment.dept.in_(subtree(s, [dept])))
    if position:
        q = q.where(task_position == position)
    if person:
        q = q.where(User.id == person)
    rows = []
    for en, employee, position_name in s.execute(q.order_by(Enrollment.id.desc())):
        info = describe(s, en)
        rows.append(
            {
                **info,
                "name": employee.name,
                "login": employee.login,
                "dept": get(s, Department, en.dept).name if en.dept else "—",
                "position": position_name or "—",
            }
        )
    return rows


@router.get("/report")
def report(
    s: DB,
    u: Actor,
    dept: int = 0,
    position: int = 0,
    person: int = 0,
    start: float = 0,
    end: float = 4102444800,
    excel: bool = False,
):
    rows = reports(s, u, dept, position, person, start, end)
    if excel:
        book = Workbook()
        sheet = book.active
        sheet.title = "培训结果"
        sheet.append(
            [
                "任务",
                "工号",
                "姓名",
                "指派部门",
                "任务归属岗位",
                "截止 UTC",
                "状态",
                "关联课程累计有效秒",
                "课程完成数",
                "考试成绩",
                "实操进度",
                "本轮实操分数",
                "关键项否决",
            ]
        )
        for r in rows:
            practice = r["practice"]
            states = {
                "assigned": "待提交",
                "submitted": "待导师评价",
                "reviewed": "待考评",
                "rework": "需返工",
                "passed": "已通过",
            }
            history = "；".join(
                e["title"]
                + " / "
                + ",".join("待评分" if a["score"] is None else str(a["score"]) for a in e["history"])
                for e in r["exams"]
            )
            sheet.append(
                [
                    r["title"],
                    r["login"],
                    r["name"],
                    r["dept"],
                    r["position"],
                    time.strftime("%Y-%m-%d %H:%M", time.gmtime(r["due"])),
                    "完成" if r["done"] else "逾期" if r["overdue"] else "进行中",
                    r["seconds"],
                    sum(c["done"] for c in r["courses"]),
                    history,
                    states[practice["status"]] if practice else "",
                    practice["score"] if practice else None,
                    ("是" if practice["veto"] else "否")
                    if practice and practice["score"] is not None
                    else "",
                ]
            )
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        for col in "ABCDEFGHIJKLM":
            sheet.column_dimensions[col].width = 24
        stream = BytesIO()
        book.save(stream)
        audit(s, u, "导出培训明细", len(rows))
        return Response(
            stream.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=motorlearn.xlsx"},
        )
    return rows
