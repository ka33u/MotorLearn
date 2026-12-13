"""Competency requirements, evidence-based supervisor decisions and certificate ledger."""

import secrets
import time
from typing import Annotated

from fastapi import APIRouter
from pydantic import Field, StrictBool
from sqlalchemy import select, update

from .auth import DB, Actor, Form, Label, add, allow, audit, fields, get, require, subtree
from .models import (
    Attainment,
    Attempt,
    Certificate,
    Department,
    Edition,
    Enrollment,
    Grade,
    Message,
    Paper,
    Position,
    Practice,
    Project,
    Renewal,
    Requirement,
    Skill,
    Submission,
    User,
)
from .renewals import DAY, run_due, warning_start

router = APIRouter(prefix="/api/skills")
LEVELS = ["未培训", "了解基本知识", "能够在指导下完成", "能够独立完成", "能够指导其他员工"]
Id = Annotated[int, Field(strict=True, gt=0, le=2147483647)]
Comment = Annotated[str, Field(min_length=1, max_length=1000)]


class Catalog(Form):
    title: Label
    category: Label
    levels: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(
        min_length=2, max_length=10
    )
    days: int = Field(ge=1, le=3650, strict=True)
    paper: Id
    project: Id
    edition: Id | None = None


class Target(Form):
    position: Id
    skill: Id
    level: int = Field(ge=0, le=9, strict=True)


class Decision(Form):
    user: Id
    skill: Id
    approve: StrictBool
    level: int = Field(ge=1, le=9, strict=True)
    observation: Comment
    comment: Comment
    attempt: Id
    submission: Id
    previous: int = Field(ge=0, le=2147483647, strict=True)


class External(Form):
    user: Id
    title: Label
    issuer: Label
    serial: str = Field(min_length=1, max_length=100)
    expires: float = Field(strict=True, allow_inf_nan=False, lt=4102444800)


class Revoke(Form):
    reason: Comment


def _manage(u):
    return {"assign", "report"}.issubset(u.perms)


def _scope(s, u):
    allow(u, "report", "dept")
    if "report" in u.perms:
        return None
    return subtree(s, [u.dept]) if u.dept else set()


def _lock(s, model, pk):
    if s.get_bind().dialect.name == "sqlite":
        s.execute(update(model).where(model.id == pk).values(created=model.created))
    return get(s, model, pk, True)


def _active(s, uid, scope=None, lock=False):
    person = _lock(s, User, uid) if lock else get(s, User, uid)
    require(scope is None or person.dept in scope)
    require(person.active, "员工已停用，请刷新", 409)
    return person


def _catalog(s):
    return [
        {
            **fields(k, "title", "category", "levels", "paper", "project", "days", "edition"),
            "paper_name": paper or "未绑定试卷",
            "project_name": project or "未绑定实操",
        }
        for k, paper, project in s.execute(
            select(Skill, Paper.title, Project.title)
            .outerjoin(Paper, Paper.id == Skill.paper)
            .outerjoin(Project, Project.id == Skill.project)
            .order_by(Skill.category, Skill.id)
        )
    ]


def _certificates(s, users):
    # All status decisions (including expiry) are evaluated on read, even while the worker is offline.
    current = {}
    rows = []
    now = time.time()
    query = (
        select(Certificate, Attainment.skill, Attainment.level, Renewal.enrollment)
        .outerjoin(
            Attainment,
            (Attainment.id == Certificate.attainment) & (Attainment.user == Certificate.user),
        )
        .outerjoin(Renewal, Renewal.certificate == Certificate.id)
        .where(Certificate.user.in_(users))
        .order_by(Certificate.attainment.desc(), Certificate.id.desc())
    )
    for c, skill, level, enrollment in s.execute(query):
        if c.external:
            skill = level = None
        key = (c.user, skill)
        if skill and key in current:
            status = "replaced"
        elif c.revoked is not None:
            status = "revoked"
        elif c.expires is not None and now >= c.expires:
            status = "expired"
        elif c.expires is not None and now >= warning_start(c):
            status = "soon"
        else:
            status = "valid"
        item = {
            **fields(
                c, "user", "title", "external", "serial", "issuer", "expires", "revoked", "reason"
            ),
            "name": users[c.user].name,
            "level": level,
            "skill": skill,
            "status": status,
            "enrollment": enrollment,
            "attainment": c.attainment,
        }
        rows.append(item)
        if skill and status != "replaced":
            current[key] = item
    return sorted(rows, key=lambda r: -r["id"]), current


def _matrix(s, u, users, skills, targets, departments, positions):
    certs, current = _certificates(s, users)
    people = []
    by_position = {}
    for r in targets:
        by_position.setdefault(r.position, {})[r.skill] = r.level
    reserves = {
        pid: {"position": pid, "name": positions[pid], "total": 0, "backup": 0}
        for pid in by_position
        if pid in positions
    }
    for uid, user in users.items():
        needs = by_position.get(user.position, {})
        actuals = {}
        items = []
        for k in skills:
            sid = k["id"]
            cert = current.get((uid, sid), {})
            status = cert.get("status", "none")
            actual = cert["level"] if status in ("valid", "soon") else 0
            target = needs.get(sid, 0)
            items.append(
                dict(
                    skill=sid,
                    actual=actual,
                    target=target,
                    gap=max(0, target - actual),
                    status=status,
                    expires=cert.get("expires"),
                )
            )
            actuals[sid] = actual
        met = sum(actuals.get(sid, 0) >= n for sid, n in needs.items())
        people.append(
            {
                **fields(user, "login", "name", "position", "dept"),
                "department": departments.get(user.dept, "未分配"),
                "position_name": positions.get(user.position, "未分配"),
                "met": met,
                "required": len(needs),
                "qualified": met == len(needs) if needs else None,
                "can_sign": "dept" in u.perms and uid != u.id,
                "items": items,
            }
        )
        for pid, total in reserves.items():
            if all(actuals.get(sid, 0) >= n for sid, n in by_position[pid].items()):
                total["total"] += 1
                if pid != user.position:
                    total["backup"] += 1
    return dict(people=people, certificates=certs, reserves=list(reserves.values()))


def _names(s, model):
    return dict(s.execute(select(model.id, model.name).order_by(model.id)).all())


def _options(names):
    return [{"id": i, "name": n} for i, n in names.items()]


@router.get("/manage")
def manage(s: DB, u: Actor):
    scope = _scope(s, u)
    query = select(User).where(User.active).order_by(User.id)
    if scope is not None:
        query = query.where(User.dept.in_(scope))
    users = {x.id: x for x in s.scalars(query)}
    positions, departments = _names(s, Position), _names(s, Department)
    if scope is not None:
        departments = {k: v for k, v in departments.items() if k in scope}
    skills = _catalog(s)
    targets = list(s.scalars(select(Requirement).order_by(Requirement.id)))
    editable = _manage(u)
    return {
        **_matrix(s, u, users, skills, targets, departments, positions),
        "requirements": [fields(x, "position", "skill", "level") for x in targets],
        "levels": LEVELS,
        "skills": skills,
        "departments": _options(departments),
        "positions": _options(positions),
        "can_manage": editable,
        "can_sign": "dept" in u.perms,
        "papers": [{"id": p.id, "name": p.title} for p in s.scalars(select(Paper).order_by(Paper.id))]
        if editable
        else [],
        "projects": [
            {"id": p.id, "name": p.title} for p in s.scalars(select(Project).order_by(Project.id))
        ]
        if editable
        else [],
        "courses": [
            {"id": p.id, "name": f"{p.title} · V{p.seq}"}
            for p in s.scalars(select(Edition).filter_by(status="published").order_by(Edition.id))
        ]
        if editable
        else [],
    }


def _records(s, uid):
    # Use the latest assessment for each source. Keep a failed latest round visible.
    exams = {}
    for a in s.execute(
        select(
            Attempt.id,
            Attempt.enrollment,
            Attempt.paper,
            Attempt.created,
            Attempt.state,
            Attempt.score,
            Attempt.snapshot["passing"].as_integer().label("passing"),
        )
        .join(Enrollment, Enrollment.id == Attempt.enrollment)
        .where(Enrollment.user == uid)
        .order_by(Attempt.id.desc())
    ):
        exams.setdefault((a.paper, None), a)
        exams.setdefault((a.paper, a.enrollment), a)
    work = {}
    for project, submission, grade in s.execute(
        select(Practice.project, Submission, Grade)
        .join(Practice, Practice.id == Submission.practice)
        .join(Enrollment, Enrollment.id == Practice.enrollment)
        .outerjoin(Grade, (Grade.submission == Submission.id) & (Grade.assessor == Practice.assessor))
        .where(Enrollment.user == uid)
        .order_by(Submission.id.desc())
    ):
        work.setdefault(project, (submission, grade))
    history = []
    last = {}
    issued = {}
    for record, supervisor, title, expires, revoked, enrollment in s.execute(
        select(
            Attainment,
            User.name,
            Skill.title,
            Certificate.expires,
            Certificate.revoked,
            Renewal.enrollment,
        )
        .outerjoin(
            Certificate,
            (Certificate.attainment == Attainment.id)
            & (Certificate.user == Attainment.user)
            & ~Certificate.external,
        )
        .outerjoin(Renewal, Renewal.certificate == Certificate.id)
        .join(User, User.id == Attainment.supervisor)
        .join(Skill, Skill.id == Attainment.skill)
        .where(Attainment.user == uid)
        .order_by(Attainment.id.desc())
    ):
        e = record.evidence
        last.setdefault(record.skill, record.id)
        if record.level > 0:
            issued.setdefault(record.skill, (record.created, expires, revoked, enrollment))
        history.append(
            {
                **fields(record, "skill", "level"),
                "approved": record.level > 0,
                "title": title,
                "supervisor": supervisor,
                "observation": e.get("observation", ""),
                "comment": e.get("comment", ""),
                "theory": e.get("theory"),
                "practice": e.get("practice"),
                "requested": e.get("requested", record.level),
            }
        )
    return exams, work, last, issued, history


def _check(k, records):
    exams, work, last, issued, _ = records
    since, expires, revoked, renewal = issued.get(k["id"], (0, None, None, None))
    # A separate assignment of the same paper cannot replace the required renewal course and exam.
    pending = expires is not None and expires <= time.time() and revoked is None and renewal is None
    a = None if pending else exams.get((k["paper"], renewal))
    sub, grade = work.get(k["project"], (None, None))
    score = grade.scores.get("total") if grade else None
    reasons = []
    if pending:
        reasons.append("证书已到期，等待下发复训任务")
    elif not a or a.created <= since:
        reasons.append(
            "待完成指定复训考试" if renewal else "需要新的理论考试" if since else "待参加理论考试"
        )
    elif a.state != "graded":
        reasons.append("理论考试尚未评分")
    elif a.score is None or a.passing is None or a.score < a.passing:
        reasons.append("理论考试未通过")
    if not sub or sub.created <= since:
        reasons.append("需要新的实操考核" if since else "待提交实操")
    elif not grade or sub.status != "passed" or grade.veto or score is None or score < 80:
        reasons.append("实操考核未通过" if grade else "等待实操评审")
    return {
        "skill": k["id"],
        "attempt": a.id if a else None,
        "submission": sub.id if sub else None,
        "theory": a.score if a else None,
        "practice": score,
        "previous": last.get(k["id"], 0),
        "eligible": not reasons,
        "reason": "，".join(reasons) or "理论与实操已通过，等待主管签核",
    }


def _detail(s, u, person, own=False):
    records = _records(s, person.id)
    targets = list(s.scalars(select(Requirement).filter_by(position=person.position)))
    skills = _catalog(s)
    if own:
        relevant = {r.skill for r in targets} | set(records[2])
        skills = [k for k in skills if k["id"] in relevant]
    data = _matrix(
        s, u, {person.id: person}, skills, targets, _names(s, Department), _names(s, Position)
    )
    return {
        "person": data["people"][0],
        "certificates": data["certificates"],
        "skills": skills,
        "checks": [_check(k, records) for k in skills],
        "history": records[-1],
    }


@router.get("/mine")
def mine(s: DB, u: Actor):
    return _detail(s, u, u, True)


@router.get("/people/{uid}")
def person(s: DB, u: Actor, uid: int):
    return _detail(s, u, _active(s, uid, _scope(s, u)))


@router.post("/catalog")
def catalog(s: DB, u: Actor, b: Catalog):
    require(_manage(u))
    require(len(set(b.levels)) == len(b.levels), "各等级名称不能重复", 422)
    get(s, Paper, b.paper)
    get(s, Project, b.project)
    if b.edition:
        require(get(s, Edition, b.edition, True).status == "published", "请选择已发布的复训课程", 409)
    row = add(s, Skill, owner=u.id, **b.model_dump())
    audit(s, u, "新建技能", row.id)
    return {"id": row.id}


@router.post("/requirements")
def requirement(s: DB, u: Actor, b: Target):
    require(_manage(u))
    _lock(s, Position, b.position)
    require(b.level < len(get(s, Skill, b.skill).levels), "等级超出技能范围", 422)
    r = s.scalar(select(Requirement).filter_by(position=b.position, skill=b.skill))
    if not b.level:
        if r:
            s.delete(r)
    elif r:
        r.level = b.level
    else:
        add(s, Requirement, **b.model_dump())
    audit(s, u, "设置岗位技能要求", f"岗位 {b.position} / 技能 {b.skill} / 等级 {b.level}")
    return {"level": b.level}


@router.post("/decide")
def decide(s: DB, u: Actor, b: Decision):
    allow(u, "dept")
    require(u.id != b.user, "不能签核本人的技能")
    person = _active(s, b.user, _scope(s, u), lock=True)
    skill = get(s, Skill, b.skill)
    require(b.level < len(skill.levels), "等级超出技能范围", 422)
    check = _check(fields(skill, "paper", "project"), _records(s, person.id))
    require(
        all(getattr(b, key) == check[key] for key in ("attempt", "submission", "previous")),
        "考核记录或签核状态已变化，请刷新后复核",
        409,
    )
    require(check["eligible"], check["reason"], 409)
    entry = add(
        s,
        Attainment,
        user=person.id,
        supervisor=u.id,
        skill=skill.id,
        level=b.level if b.approve else 0,
        evidence={
            **check,
            "approved": b.approve,
            "requested": b.level,
            "observation": b.observation,
            "comment": b.comment,
            "position": person.position,
            "dept": person.dept,
        },
    )
    cert = None
    if b.approve:
        cert = add(
            s,
            Certificate,
            created=entry.created,
            user=person.id,
            attainment=entry.id,
            external=False,
            title=skill.title,
            issuer="企业内部技能认证",
            serial="ML-" + secrets.token_hex(10).upper(),
            expires=entry.created + skill.days * DAY,
        )
    msg = f"认证通过，等级 L{b.level}，证书已发放" if cert else "主管已退回认证，请查看评价"
    add(s, Message, user=person.id, body=f"《{skill.title}》{msg}。")
    audit(
        s,
        u,
        "签核技能并发证" if cert else "退回技能认证",
        f"员工 {person.id} / 技能 {skill.id} / 记录 {entry.id}",
    )
    return {"id": entry.id, "certificate": cert.id if cert else None}


@router.post("/external")
def external(s: DB, u: Actor, b: External):
    require(_manage(u))
    require(b.expires > time.time(), "请选择未来到期时间", 422)
    _active(s, b.user, lock=True)
    c = add(s, Certificate, external=True, **b.model_dump())
    add(s, Message, user=b.user, body=f"外部资质《{b.title}》已登记，请核对有效期。")
    audit(s, u, "登记外部资质", c.id)
    return {"id": c.id}


@router.post("/certificates/{cid}/revoke")
def revoke(s: DB, u: Actor, cid: int, b: Revoke):
    require(_manage(u))
    cert = _lock(s, Certificate, cid)
    require(cert.revoked is None, "证书已作废", 409)
    cert.revoked = time.time()
    cert.reason = b.reason
    add(s, Message, user=cert.user, body=f"《{cert.title}》已作废，请查看证书记录。")
    audit(s, u, "作废证书", cert.id)
    return {"id": cid}


@router.post("/sweep")
def sweep(s: DB, u: Actor):
    require(_manage(u))
    result = run_due(s)
    audit(s, u, "手动检查证书到期", str(result))
    return result
