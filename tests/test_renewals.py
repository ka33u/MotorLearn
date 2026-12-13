"""Synthetic certificates. The test suite uses only the disposable database in conftest."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select

from backend.auth import add
from backend.db import Session
from backend.models import (
    Attainment,
    Attempt,
    Audit,
    Certificate,
    Course,
    Edition,
    Enrollment,
    Message,
    Paper,
    Plan,
    Project,
    Renewal,
    Skill,
    Task,
    TaskCourse,
    TaskExam,
    User,
)
from backend.renewals import DAY, run_due, warning_start
from backend.training import describe
from workers import run

DUE = 1900000000
NOTHING = {"warned": 0, "expired": 0, "assigned": 0}
WARN = dict(NOTHING, warned=1)
ASSIGN = dict(NOTHING, expired=1, assigned=1)


def skill_cert(s):
    owner = s.scalar(select(User.id))
    learner = add(s, User, name="测试员工", login="learner", password="disabled")
    paper = add(s, Paper, owner=owner, title="考核卷")
    project = add(s, Project, owner=owner, title="考核项目")
    course = add(s, Course, owner=owner)
    edition = add(s, Edition, course=course.id, seq=1, title="复训课", status="published")
    skill = add(
        s,
        Skill,
        title="检查",
        category="质检",
        levels=["未认证", "能完成"],
        paper=paper.id,
        project=project.id,
        owner=owner,
        days=365,
        edition=edition.id,
    )
    approval = add(
        s,
        Attainment,
        user=learner.id,
        skill=skill.id,
        level=1,
        supervisor=owner,
        evidence={"approved": True},
    )
    cert = add(
        s,
        Certificate,
        user=learner.id,
        attainment=approval.id,
        created=DUE - 365 * DAY,
        title="检测",
        serial="ML-01",
        issuer="内部",
        expires=DUE,
    )
    return learner, skill, cert


def count(s, model, **kw):
    return s.scalar(select(func.count()).select_from(model).filter_by(**kw))


def test_internal_boundaries_and_scoped_retraining():
    with Session.begin() as s:
        learner, skill, cert = skill_cert(s)
        plan = add(s, Plan, owner=skill.owner, title="初训")
        task = add(s, Task, plan=plan.id, due=DUE)
        old = add(s, Enrollment, task=task.id, user=learner.id)
        add(s, TaskExam, task=task.id, paper=skill.paper)
        add(
            s,
            Attempt,
            enrollment=old.id,
            paper=skill.paper,
            snapshot={"title": "初训", "passing": 60},
            deadline=DUE,
            state="graded",
            score=100,
        )
        assert describe(s, old)["done"]
        # Denial of an upgrade does not supersede the standing certificate.
        add(
            s,
            Attainment,
            user=learner.id,
            skill=skill.id,
            level=0,
            supervisor=skill.owner,
            evidence={"approved": False},
        )
        assert warning_start(cert) == DUE - 30 * DAY
        assert run_due(s, DUE - 30 * DAY - 1) == NOTHING
        assert run_due(s, DUE - 30 * DAY) == WARN
        assert run_due(s, DUE - 1) == NOTHING
        assert count(s, Message, user=learner.id) == 1
        assert count(s, Task) == 1
        assert run_due(s, DUE) == ASSIGN
        assert run_due(s, DUE + DAY) == NOTHING
        reminder = s.scalar(select(Renewal))
        assert reminder.warned == DUE - 30 * DAY and reminder.expired == DUE
        assert reminder.certificate == cert.id and reminder.enrollment != old.id
        assigned = s.get(Enrollment, reminder.enrollment)
        assert assigned.user == learner.id
        renewal = s.get(Task, assigned.task)
        assert renewal.due == DUE + 30 * DAY
        assert renewal.audience == {"renewal_certificate": cert.id, "renewal_skill": skill.id}
        assert count(s, TaskExam, task=renewal.id, paper=skill.paper) == 1
        assert count(s, TaskCourse, task=renewal.id, edition=skill.edition) == 1
        summary = describe(s, assigned)
        assert not summary["done"] and not summary["exams"][0]["history"]
        assert count(s, Attainment) == 2 and count(s, Certificate) == 1
        assert count(s, Message, user=learner.id) == 2
        assert "主管复核" in s.scalar(select(Message.body).filter_by(user=skill.owner))
        assert count(s, Audit, action="自动下发技能复训") == 1


def test_external_renewal_short_term_permanent_and_revoked():
    with Session.begin() as s:
        learner, _, cert = skill_cert(s)
        cert.revoked = DUE - 100 * DAY
        fields = dict(
            user=learner.id, created=DUE - 8 * DAY, external=True, issuer="外部", title="外证"
        )
        short = add(s, Certificate, **fields, serial="EXT-01", expires=DUE)
        forever = add(s, Certificate, **fields, serial="EXT-02")
        add(s, Certificate, **fields, serial="EXT-03", expires=DUE, revoked=DUE - 3 * DAY)
        assert warning_start(short) == DUE - 2 * DAY and warning_start(forever) is None
        assert run_due(s, DUE - 2 * DAY - 1) == NOTHING
        assert run_due(s, DUE - 2 * DAY) == WARN
        assert run_due(s, DUE) == dict(NOTHING, expired=1)
        assert run_due(s, DUE + DAY) == NOTHING
        assert count(s, Task) == 0 and count(s, Message) == 2
        assert count(s, Renewal) == 1 and s.scalar(select(Renewal.enrollment)) is None


@pytest.mark.parametrize("revoked", [True, False])
def test_replaced_internal_cert_never_reactivates(revoked):
    with Session.begin() as s:
        learner, skill, old = skill_cert(s)
        assert run_due(s, DUE - 5 * DAY) == WARN
        new = add(s, Attainment, user=learner.id, skill=skill.id, supervisor=skill.owner, level=1)
        add(
            s,
            Certificate,
            user=learner.id,
            attainment=new.id,
            serial="ML-02",
            title="新证",
            issuer="内部",
            created=DUE - DAY,
            expires=DUE + 365 * DAY,
            revoked=DUE if revoked else None,
        )
        assert run_due(s, DUE) == NOTHING
        assert run_due(s, DUE + 365 * DAY) == (NOTHING if revoked else ASSIGN)
        assert s.scalar(select(Renewal).filter_by(certificate=old.id)).expired is None


def test_catch_up_after_reactivation_and_rollback():
    with Session.begin() as s:
        learner, skill, _ = skill_cert(s)
        learner.active = False
        s.get(Edition, skill.edition).status = "offline"
        assert run_due(s, DUE + DAY) == NOTHING
        learner.active = True
    with pytest.raises(RuntimeError), Session.begin() as s:
        assert run_due(s, DUE + 2 * DAY) == ASSIGN
        raise RuntimeError("simulate worker restart")
    with Session.begin() as s:
        assert count(s, Message) == count(s, Renewal) == count(s, Plan) == 0
        assert run_due(s, DUE + 7 * DAY) == ASSIGN
        assert s.scalar(select(Task.due)) == DUE + 37 * DAY
        assert count(s, TaskCourse) == 0 and count(s, TaskExam) == 1
        assert s.scalar(select(Renewal)).warned is None
        assert count(s, Message, user=learner.id) == 1


def test_parallel_checks_create_exactly_one_enrollment():
    with Session.begin() as s:
        skill_cert(s)
    gate = Barrier(2)

    def sweep(_):
        with Session.begin() as session:
            gate.wait(timeout=5)
            return run_due(session, DUE)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(sweep, [1, 2]))
    assert NOTHING in results and ASSIGN in results
    with Session.begin() as s:
        assert count(s, Task) == count(s, Renewal) == count(s, Enrollment) == 1
        assert count(s, Message) == 2


def test_worker_schedules_hourly_and_retries_without_blocking_conversions(monkeypatch):
    def fail(_):
        raise RuntimeError("test failure")

    before = run.time.monotonic()
    assert before + 3600 <= run.check_renewals() <= run.time.monotonic() + 3600
    monkeypatch.setattr(run, "run_due", fail)
    assert before + 60 <= run.check_renewals() <= run.time.monotonic() + 60
