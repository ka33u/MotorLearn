import random
import time
from typing import Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from .auth import DB, Actor, Form, Label, add, allow, audit, fields, get, require
from .models import (
    Answer,
    Attempt,
    Bank,
    Enrollment,
    Item,
    Message,
    Paper,
    Question,
    Task,
    TaskCourse,
    TaskExam,
    User,
)
from .paths import advance, completion, personal

router = APIRouter(prefix="/api")
rng = random.SystemRandom()
choice = {"单选", "多选", "判断"}
manual = {"简答", "计算", "案例分析"}


class QuestionIn(Form):
    bank: Label
    kind: Literal["单选", "多选", "判断", "填空", "简答", "计算", "案例分析"]
    prompt: str = Field(min_length=1, max_length=5000)
    options: list[Label] = Field(default_factory=list, max_length=12)
    answer: list[Label] = Field(default_factory=list, max_length=12)
    explanation: str = Field(default="", max_length=3000)
    topic: str = Field(default="", max_length=100)
    level: int = Field(default=1, ge=1, le=5)
    previous: int | None = None


@router.post("/questions")
def question(s: DB, u: Actor, b: QuestionIn):
    allow(u, "teach")
    if b.kind == "判断":
        b.options = ["正确", "错误"]
    if b.kind in choice:
        require(
            len(set(b.options)) == len(b.options) >= 2
            and set(b.answer) <= set(b.options)
            and len(set(b.answer)) == len(b.answer)
            and (len(b.answer) >= 2 if b.kind == "多选" else len(b.answer) == 1),
            "选项不重复，正确答案须与选项一致",
            422,
        )
    elif b.kind == "填空":
        require(len(b.answer) == 1, "请填写唯一标准答案", 422)
    if b.previous:
        previous = get(s, Question, b.previous)
        require(get(s, Bank, previous.bank).owner == u.id)
    bank = s.scalar(select(Bank).filter_by(owner=u.id, title=b.bank)) or add(
        s, Bank, title=b.bank, owner=u.id
    )
    row = add(s, Question, bank=bank.id, **b.model_dump(exclude={"bank"}))
    audit(s, u, "录入试题", row.id)
    return {"id": row.id}


class PaperIn(Form):
    title: Label
    questions: list[int] = Field(min_length=1, max_length=200)
    minutes: int = Field(ge=1, le=600)
    passing: int = Field(ge=1, le=100)
    tries: int = Field(ge=1, le=20)
    shuffle: bool = False
    draw: int = Field(default=0, ge=0)


@router.post("/papers")
def paper(s: DB, u: Actor, b: PaperIn):
    allow(u, "teach")
    require(b.draw <= len(b.questions) == len(set(b.questions)), "请检查抽题数量及重复题目", 422)
    row = add(s, Paper, owner=u.id, **b.model_dump(exclude={"questions"}))
    for qid in b.questions:
        item = get(s, Question, qid)
        require(get(s, Bank, item.bank).owner == u.id)
        add(s, Item, paper=row.id, question=qid)
    audit(s, u, "创建试卷", row.id)
    return {"id": row.id}


def content(q):
    return fields(q, "kind", "prompt", "level", "topic", "options", "answer", "explanation")


@router.get("/bank")
def bank(s: DB, u: Actor):
    allow(u, "teach", "assign")
    papers = select(Paper).order_by(Paper.id.desc())
    if "assign" not in u.perms:
        papers = papers.where(Paper.owner == u.id)
    return {
        "questions": [
            {**content(q), "bank": b.title}
            for q, b in s.execute(
                select(Question, Bank)
                .join(Bank, Bank.id == Question.bank)
                .where(Bank.owner == u.id)
                .order_by(Question.id.desc())
            )
        ],
        "papers": [
            fields(p, "title", "minutes", "tries", "passing", "draw", "shuffle")
            for p in s.scalars(papers)
        ],
    }


def answers(s, a):
    return {r.question: r for r in s.scalars(select(Answer).where(Answer.attempt == a.id))}


def finalize(s, a):
    rows = answers(s, a)
    if any(r.points is None for r in rows.values()):
        a.state = "grading"
    else:
        a.score = round(sum(r.points for r in rows.values()) / len(rows), 2)
        a.state = "graded"
        add(
            s,
            Message,
            user=get(s, Enrollment, a.enrollment).user,
            body=f"《{a.snapshot['title']}》成绩已发布，得分 {a.score:g} 分",
        )
    a.submitted = a.submitted or min(time.time(), a.deadline)
    s.flush()
    if a.state == "graded" and a.score >= a.snapshot["passing"]:
        en = get(s, Enrollment, a.enrollment)
        if get(s, Task, en.task).audience.get("path_stage"):
            advance(s, get(s, User, en.user, True))


def submit(s, a):
    if a.state != "active":
        return
    rows = answers(s, a)
    for q in a.snapshot["questions"]:
        row = rows[q["id"]]
        if q["kind"] not in manual:
            row.points = 100 if sorted(row.value) == sorted(q["answer"]) else 0
        elif not row.value or not row.value[0].strip():
            row.points = 0
    finalize(s, a)


def expire(s, uid=None):
    stmt = select(Attempt).where(Attempt.state == "active", Attempt.deadline <= time.time())
    if uid:
        stmt = stmt.join(Enrollment, Enrollment.id == Attempt.enrollment).where(Enrollment.user == uid)
    for a in s.scalars(stmt.with_for_update(of=Attempt)):
        submit(s, a)


def result(a):
    return {
        **fields(a, "seq", "score", "state", "deadline", "switches", "paper", "submitted"),
        "title": a.snapshot["title"],
        "passing": a.snapshot["passing"],
        "passed": a.state == "graded" and a.score >= a.snapshot["passing"],
    }


def detail(s, a, review=False):
    rows = answers(s, a)
    data = result(a)
    questions = []
    for q in a.snapshot["questions"]:
        r = rows[q["id"]]
        item = {k: v for k, v in q.items() if k not in ("answer", "explanation")}
        if review:
            item.update(answer=q["answer"], explanation=q["explanation"])
        item.update(value=r.value, points=r.points)
        questions.append(item)
    return {**data, "questions": questions, "now": time.time()}


def attempts(s, enrollment, paper):
    return [
        result(a)
        for a in s.scalars(
            select(Attempt).filter_by(enrollment=enrollment, paper=paper).order_by(Attempt.seq)
        )
    ]


def learned(s, en):
    return all(
        completion(s, en.user, eid)
        for eid in s.scalars(select(TaskCourse.edition).filter_by(task=en.task))
    )


@router.post("/start/{enrollment}/{pid}")
def start(s: DB, u: Actor, enrollment: int, pid: int):
    en = get(s, Enrollment, enrollment, True)
    personal(s, u.id, en.id)
    require(s.scalar(select(TaskExam.id).filter_by(task=en.task, paper=pid)))
    p = get(s, Paper, pid)
    expire(s, u.id)
    prev = attempts(s, en.id, pid)
    if prev and prev[-1]["state"] == "active":
        return detail(s, get(s, Attempt, prev[-1]["id"]))
    require(learned(s, en), "请先完成培训课程", 409)
    task = get(s, Task, en.task)
    require(
        len(prev) < p.tries + task.audience.get("extra_tries", 0)
        and not any(r["passed"] or r["state"] == "grading" for r in prev),
        "已通过、待阅卷或次数已用完",
        409,
    )
    due = task.due
    require(due > time.time(), "培训已截止", 409)
    questions = [
        content(q)
        for q in s.scalars(
            select(Question)
            .join(Item, Item.question == Question.id)
            .where(Item.paper == pid)
            .order_by(Item.id)
        )
    ]
    if p.draw:
        questions = rng.sample(questions, p.draw)
    if p.shuffle:
        rng.shuffle(questions)
        for q in questions:
            rng.shuffle(q["options"])
    snapshot = dict(
        title=p.title, passing=p.passing, minutes=p.minutes, questions=questions, weight="equal"
    )
    a = add(
        s,
        Attempt,
        enrollment=en.id,
        paper=p.id,
        seq=len(prev) + 1,
        snapshot=snapshot,
        deadline=min(time.time() + 60 * p.minutes, due),
    )
    for q in questions:
        add(s, Answer, question=q["id"], attempt=a.id)
    audit(s, u, "开始考试", a.id)
    return detail(s, a)


class Save(Form):
    values: dict[int, list[str]] = Field(default_factory=dict, max_length=200)
    switched: bool = False


@router.get("/attempts/{aid}")
def reopen(s: DB, u: Actor, aid: int):
    a = get(s, Attempt, aid, True)
    personal(s, u.id, a.enrollment)
    if time.time() >= a.deadline:
        submit(s, a)
    return detail(s, a)


@router.post("/attempts/{aid}/{action}")
def write(s: DB, u: Actor, aid: int, action: Literal["save", "submit"], b: Save):
    a = get(s, Attempt, aid, True)
    personal(s, u.id, a.enrollment)
    if a.state == "active":
        if time.time() < a.deadline:
            rows = answers(s, a)
            for qid, value in b.values.items():
                require(
                    qid in rows and len(value) <= 12 and sum(map(len, value)) <= 10000,
                    "答案超出范围",
                    422,
                )
                rows[qid].value = [v.strip() for v in value]
            if b.switched:
                a.switches += 1
        if action == "submit" or time.time() >= a.deadline:
            submit(s, a)
            audit(s, u, "提交答卷", a.id)
    return detail(s, a)


@router.get("/grading")
def pending(s: DB, u: Actor):
    allow(u, "grade")
    expire(s)
    return [
        {**detail(s, a, True), "employee": get(s, User, en.user).name}
        for a, en in s.execute(
            select(Attempt, Enrollment)
            .join(Enrollment, Enrollment.id == Attempt.enrollment)
            .where(Attempt.state == "grading", Enrollment.user != u.id)
        )
    ]


class Marks(Form):
    points: dict[int, float]


@router.post("/grading/{aid}")
def grade(s: DB, u: Actor, aid: int, b: Marks):
    allow(u, "grade")
    a = get(s, Attempt, aid, True)
    require(get(s, Enrollment, a.enrollment).user != u.id, "不可批阅自己的答卷")
    require(a.state == "grading", "答卷已批阅或尚未交卷", 409)
    rows = answers(s, a)
    require(
        set(b.points) == {qid for qid, r in rows.items() if r.points is None}, "请批完所有主观题", 422
    )
    for qid, points in b.points.items():
        require(0 <= points <= 100, "单题得分应在 0 到 100 之间", 422)
        rows[qid].points = points
        rows[qid].grader = u.id
    finalize(s, a)
    audit(s, u, "人工阅卷", a.id)
    return result(a)
