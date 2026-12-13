"""Skill awards must be backed by the learner's own completed theory and practice."""

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest
from conftest import client, post, staff
from sqlalchemy import func, select
from test_exam import paper
from test_learning import published
from test_practice import RECORD, STEPS

from backend.db import Session
from backend.models import Attainment, Certificate, Enrollment, Task


def read(c, path):
    result = c.get("/api/skills" + path)
    assert result.is_success, result.text
    return result.json()


def blocked(c, path, body, status):
    result = c.post("/api/skills/" + path, json=body)
    assert result.status_code == status, result.text


def exam(group, passed=True):
    task = post(
        group.admin,
        "tasks",
        title="质量理论",
        kind="理论",
        users=[group.uid],
        papers=[group.paper],
        due=time.time() + 3600,
    )
    en = next(row for row in group.learner.get("/api/tasks").json() if row["task"] == task["id"])
    aid = post(group.learner, f"start/{en['id']}/{group.paper}")["id"]
    answer = "正确" if passed else "错误"
    result = post(group.learner, f"attempts/{aid}/submit", values={group.question: [answer]})
    assert result["passed"] is passed
    return aid


def practical(group, veto=False):
    pid = post(
        group.admin,
        "practice/assign",
        project=group.project,
        learner=group.uid,
        mentor=group.mentor_id,
        assessor=group.assessor_id,
        due=time.time() + 7200,
    )["id"]
    sid = post(group.learner, f"practice/{pid}/submit", **RECORD)["id"]
    post(group.mentor, f"practice/{pid}/mentor", submission=sid, note="允许考核", accept=True)
    scores = [59, 100, 100] if veto else [90, 90, 90]
    post(group.assessor, f"practice/{pid}/grade", submission=sid, scores=scores, comment="逐项评分")
    return sid


@pytest.fixture
def group(admin):
    uid, person = staff(admin)
    mentor_id, _ = staff(admin, "mentor", "内部讲师")
    assessor_id, _ = staff(admin, "assessor", "实操考评员")
    lead_id, _ = staff(admin, "lead", "部门负责人", person["dept"])
    pid, ids = paper(admin)
    project = post(admin, "practice/projects", title="工单校验", steps=STEPS)["id"]
    return SimpleNamespace(
        admin=admin,
        uid=uid,
        person=person,
        paper=pid,
        question=ids[0],
        project=project,
        mentor_id=mentor_id,
        assessor_id=assessor_id,
        lead_id=lead_id,
        learner=client("learner"),
        mentor=client("mentor"),
        assessor=client("assessor"),
        lead=client("lead"),
    )


def spec(group):
    return dict(
        title="核对工单",
        category="质量检查",
        levels=["未培训", "指导下操作", "独立操作", "可带教"],
        days=365,
        paper=group.paper,
        project=group.project,
        edition=None,
    )


def configure(group):
    group.skill = post(group.admin, "skills/catalog", **spec(group))["id"]
    post(
        group.admin,
        "skills/requirements",
        position=group.person["position"],
        skill=group.skill,
        level=2,
    )


def sign(group, attempt, submission, previous=0):
    return {
        "user": group.uid,
        "skill": group.skill,
        "level": 2,
        "approve": True,
        "observation": "连续三班独立复核工单",
        "comment": "能识别编码错误，可独立操作",
        "attempt": attempt,
        "submission": submission,
        "previous": previous,
    }


def prepare(group):
    configure(group)
    return sign(group, exam(group), practical(group))


def row(data, uid):
    return next(p for p in data["people"] if p["id"] == uid)


def certificate(data, cid):
    return next(c for c in data["certificates"] if c["id"] == cid)


def test_configuration_and_matrix_scope(group):
    g = group
    staff(g.admin, "trainer", "培训管理员")
    trainer = client("trainer")
    manager = read(trainer, "/manage")
    assert manager["can_manage"] and not manager["can_sign"]
    assert g.learner.get("/api/skills/manage").status_code == 403
    blocked(g.lead, "catalog", spec(g), 403)
    for invalid in ({"days": 0}, {"days": 3651}, {"levels": ["起点"]}, {"category": "  "}):
        blocked(trainer, "catalog", {**spec(g), **invalid}, 422)
    sid = post(trainer, "skills/catalog", **spec(g))["id"]
    blocked(trainer, "catalog", spec(g), 409)
    target = {"position": g.person["position"], "skill": sid, "level": 2}
    blocked(g.lead, "requirements", target, 403)
    blocked(trainer, "requirements", {**target, "level": 4}, 422)
    post(trainer, "skills/requirements", **target)
    child = post(g.admin, "departments", name="质检一组", parent=g.person["dept"])["id"]
    subordinate, _ = staff(g.admin, "operator", dept=child)
    view = read(g.lead, "/manage")
    assert view["can_sign"] and not view["can_manage"]
    assert {p["id"] for p in view["people"]} == {g.uid, g.lead_id, subordinate}
    assert view["skills"][0]["levels"] == spec(g)["levels"]
    learner = row(view, g.uid)
    assert learner["can_sign"] and not row(view, g.lead_id)["can_sign"]
    assert row(view, subordinate)["can_sign"]
    assert not learner["qualified"] and learner["met"] == 0 and learner["required"] == 1
    assert learner["items"][0]["actual"] == 0 and learner["items"][0]["gap"] == 2
    assert g.lead.get(f"/api/skills/people/{g.mentor_id}").status_code == 403
    assert g.learner.get(f"/api/skills/people/{g.lead_id}").status_code == 403
    post(trainer, "skills/requirements", **{**target, "level": 0})
    assert read(g.learner, "/mine")["person"]["qualified"] is None


def test_evidence_must_pass_and_match_bound_paper_and_project(group):
    g = group
    configure(g)
    failed = exam(g, False)
    veto = practical(g, True)
    # 59 + 100 + 100 averages above 80, but the critical step failed.
    assert not read(g.learner, "/mine")["checks"][0]["eligible"]
    passed = exam(g)
    blocked(g.lead, "decide", sign(g, passed, veto), 409)
    accepted = practical(g)
    blocked(g.lead, "decide", sign(g, failed, accepted), 409)
    ready = read(g.lead, f"/people/{g.uid}")["checks"][0]
    assert ready["attempt"] == passed and ready["submission"] == accepted and ready["eligible"]
    assert ready["theory"] == 100 and ready["practice"] == 90
    wrong_paper, _ = paper(g.admin)
    wrong_project = post(g.admin, "practice/projects", title="其它流程", steps=STEPS)["id"]
    payload = sign(g, passed, accepted)
    for extra in [
        {"paper": wrong_paper, "title": "其它理论"},
        {"project": wrong_project, "title": "其它实操"},
    ]:
        sid = post(g.admin, "skills/catalog", **{**spec(g), **extra})["id"]
        blocked(g.lead, "decide", {**payload, "skill": sid}, 409)
    for bad in [
        {"comment": " "},
        {"observation": ""},
        {"approve": "true"},
        {"level": 4},
        {"theory": 100},
    ]:
        blocked(g.lead, "decide", {**payload, **bad}, 422)
    with Session() as s:
        assert s.scalar(select(Certificate.id)) is None
        assert s.scalar(select(Attainment.id)) is None


def test_signing_boundaries_and_deactivation(group):
    g = group
    payload = prepare(g)
    staff(g.admin, "outside", "部门负责人")
    staff(g.admin, "trainer", "培训管理员")
    blocked(client("outside"), "decide", payload, 403)
    blocked(client("trainer"), "decide", payload, 403)
    blocked(g.learner, "decide", payload, 403)
    # Even a reviewer with department rights cannot sign their own qualification.
    role = next(r["id"] for r in g.admin.get("/api/org").json()["roles"] if r["name"] == "部门负责人")
    assert g.admin.put(f"/api/users/{g.uid}", json={**g.person, "roles": [role]}).is_success
    blocked(client("learner"), "decide", payload, 403)
    # An administrator may not apply valid evidence to somebody else.
    blocked(g.admin, "decide", {**payload, "user": g.lead_id}, 409)
    assert g.admin.put(f"/api/users/{g.uid}", json={**g.person, "active": False}).is_success
    blocked(g.lead, "decide", payload, 409)
    assert g.uid not in {p["id"] for p in read(g.admin, "/manage")["people"]}
    with Session() as s:
        assert s.scalar(select(Certificate.id)) is None


def test_rejection_approval_and_recertification_history(group):
    g = group
    payload = prepare(g)
    mine = read(g.learner, "/mine")
    assert not mine["certificates"] and mine["person"]["items"][0]["actual"] == 0
    rejection = post(g.lead, "skills/decide", **{**payload, "approve": False})
    assert rejection["certificate"] is None
    assert not read(g.learner, "/mine")["history"][0]["approved"]
    blocked(g.lead, "decide", payload, 409)
    payload["previous"] = rejection["id"]
    first = post(g.lead, "skills/decide", **payload)
    current = read(g.learner, "/mine")
    assert current["person"]["qualified"] is True
    assert current["person"]["met"] == 1 and current["person"]["items"][0]["gap"] == 0
    cert = certificate(current, first["certificate"])
    assert not cert["external"] and cert["level"] == 2 and cert["status"] == "valid"
    assert cert["expires"] - cert["created"] == pytest.approx(365 * 86400, abs=2)
    assert read(g.lead, "/manage")["reserves"][0]["total"] == 1
    payload.update(previous=first["id"], level=3)
    blocked(g.lead, "decide", payload, 409)
    payload["attempt"] = exam(g)
    blocked(g.lead, "decide", payload, 409)
    payload["submission"] = practical(g)
    second = post(g.lead, "skills/decide", **payload)
    current = read(g.learner, "/mine")
    assert [h["approved"] for h in current["history"]] == [True, True, False]
    assert current["history"][0]["observation"] == payload["observation"]
    assert current["person"]["items"][0]["actual"] == 3
    assert certificate(current, first["certificate"])["status"] == "replaced"
    assert certificate(current, second["certificate"])["serial"] != cert["serial"]
    path = f"certificates/{second['certificate']}/revoke"
    blocked(g.lead, path, {"reason": "无权限"}, 403)
    blocked(g.admin, path, {"reason": " "}, 422)
    post(g.admin, "skills/" + path, reason="复核发现记录错误")
    invalid = read(g.learner, "/mine")
    assert certificate(invalid, second["certificate"])["status"] == "revoked"
    assert certificate(invalid, first["certificate"])["status"] == "replaced"
    assert not invalid["person"]["qualified"] and invalid["person"]["items"][0]["actual"] == 0


def test_external_certificate_never_grants_a_skill(group):
    g = group
    configure(g)
    record = dict(
        user=g.uid,
        title=spec(g)["title"],
        issuer="测试机构",
        serial="EX-009",
        expires=time.time() + 86400 * 90,
    )
    blocked(g.learner, "external", record, 403)
    blocked(g.lead, "external", record, 403)
    blocked(g.admin, "external", {**record, "expires": time.time() - 10}, 422)
    cid = post(g.admin, "skills/external", **record)["id"]
    blocked(g.admin, "external", record, 409)
    mine = read(g.learner, "/mine")
    ext = certificate(mine, cid)
    assert ext["external"] and ext["skill"] is None and ext["level"] is None
    assert ext["issuer"] == record["issuer"] and ext["serial"] == record["serial"]
    assert not mine["history"] and mine["person"]["items"][0]["actual"] == 0
    assert not read(g.mentor, "/mine")["certificates"]
    staff(g.admin, "outsider", "部门负责人")
    assert not read(client("outsider"), "/manage")["certificates"]
    with Session.begin() as s:
        s.get(Certificate, cid).expires = time.time() - 10
    assert certificate(read(g.learner, "/mine"), cid)["status"] == "expired"
    assert post(g.admin, "skills/sweep")["assigned"] == 0


def test_expiry_gap_reserve_and_single_retraining_task(group):
    g = group
    decision = post(g.lead, "skills/decide", **prepare(g))
    cid = decision["certificate"]
    position = post(g.admin, "positions", name="轮岗岗位")["id"]
    assert g.admin.put(f"/api/users/{g.uid}", json={**g.person, "position": position}).is_success
    reserves = read(g.admin, "/manage")["reserves"]
    assert next(r for r in reserves if r["position"] == g.person["position"])["backup"] == 1
    assert g.admin.put(f"/api/users/{g.uid}", json=g.person).is_success
    g.learner = client("learner")
    with Session.begin() as s:
        s.get(Certificate, cid).expires = time.time() - 1
    status = read(g.learner, "/mine")["person"]
    assert not status["qualified"]
    item = status["items"][0]
    assert item["status"] == "expired" and item["actual"] == 0 and item["gap"] == 2
    blocked(g.learner, "sweep", {}, 403)
    assert post(g.admin, "skills/sweep")["assigned"] == 1
    assert post(g.admin, "skills/sweep")["assigned"] == 0
    renewal = certificate(read(g.learner, "/mine"), cid)["enrollment"]
    tasks = g.learner.get("/api/tasks").json()
    assert next(t for t in tasks if t["id"] == renewal)["exams"][0]["history"] == []
    aid = post(g.learner, f"start/{renewal}/{g.paper}")["id"]
    assert post(g.learner, f"attempts/{aid}/submit", values={g.question: ["正确"]})["passed"]
    assert not read(g.learner, "/mine")["checks"][0]["eligible"]
    sid = practical(g)
    payload = sign(g, aid, sid, previous=decision["id"])
    cid2 = post(g.lead, "skills/decide", **payload)["certificate"]
    mine = read(g.learner, "/mine")
    assert cid != cid2 and certificate(mine, cid2)["status"] == "valid"
    assert mine["person"]["qualified"]
    assert post(g.admin, "skills/sweep")["assigned"] == 0


def test_concurrent_signatures_commit_one_certificate(group):
    payload = prepare(group)
    barrier = Barrier(2, timeout=10)

    def approve(c):
        barrier.wait()
        return c.post("/api/skills/decide", json=payload).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(approve, [client("lead"), client("lead")]))
    assert sorted(codes) == [200, 409]
    with Session() as s:
        for model in (Certificate, Attainment):
            assert s.scalar(select(func.count()).select_from(model)) == 1


def test_change_in_requirement_recalculates_gaps_without_altering_history(group):
    g = group
    decision = post(g.lead, "skills/decide", **prepare(g))
    position = g.person["position"]
    post(g.admin, "skills/requirements", position=position, skill=g.skill, level=3)
    another = post(g.admin, "skills/catalog", **{**spec(g), "title": "识别偏差"})["id"]
    post(g.admin, "skills/requirements", position=position, skill=another, level=1)
    current = read(g.learner, "/mine")
    person = current["person"]
    items = {i["skill"]: i for i in person["items"]}
    assert person["required"] == 2 and person["met"] == 0 and not person["qualified"]
    assert items[g.skill]["actual"] == 2 and items[g.skill]["gap"] == 1
    assert items[another]["actual"] == 0 and items[another]["gap"] == 1
    assert [h["id"] for h in current["history"]] == [decision["id"]]
    assert certificate(current, decision["certificate"])["level"] == 2


def test_expired_retraining_exam_reopened_without_restoring_certificate(group):
    g = group
    cid = post(g.lead, "skills/decide", **prepare(g))["certificate"]
    with Session.begin() as s:
        s.get(Certificate, cid).expires = time.time() - 1
    assert post(g.admin, "skills/sweep")["assigned"] == 1
    en = certificate(read(g.learner, "/mine"), cid)["enrollment"]
    start = f"start/{en}/{g.paper}"
    reopen = f"paths/{en}/reopen"

    def report():
        rows = g.admin.get(f"/api/report?person={g.uid}").json()
        return next(r for r in rows if r["id"] == en)

    def take_exam(answer):
        aid = post(g.learner, start)["id"]
        return post(g.learner, f"attempts/{aid}/submit", values={g.question: [answer]})

    assert not take_exam("错误")["passed"]
    with Session.begin() as s:
        s.get(Task, s.get(Enrollment, en).task).due = time.time() - 1
    assert report()["can_reopen"]
    assert g.learner.post("/api/" + start).status_code == 409
    assert g.lead.post("/api/" + reopen).status_code == 403
    now = time.time()
    result = post(g.admin, reopen)
    assert result["extra_tries"] == 0 and result["due"] >= now + 7 * 86400
    assert not report()["can_reopen"]
    assert g.admin.post("/api/" + reopen).status_code == 409
    assert not take_exam("错误")["passed"]
    assert report()["can_reopen"]
    assert post(g.admin, reopen)["extra_tries"] == 1
    assert take_exam("正确")["passed"]
    task = report()
    assert task["done"] and not task["can_reopen"]
    assert [a["score"] for a in task["exams"][0]["history"]] == [0, 0, 100]
    assert g.admin.post("/api/" + reopen).status_code == 409
    mine = read(g.learner, "/mine")
    assert certificate(mine, cid)["status"] == "expired"
    assert not mine["checks"][0]["eligible"] and not mine["person"]["qualified"]


def test_same_paper_cannot_replace_expired_skill_retraining(group):
    g = group
    eid, _ = published(g.admin)
    g.skill = post(g.admin, "skills/catalog", **{**spec(g), "edition": eid})["id"]
    post(g.admin, "skills/requirements", position=g.person["position"], skill=g.skill, level=2)
    assert g.admin.post(f"/api/courses/{eid}/retire").status_code == 409
    first = post(g.lead, "skills/decide", **sign(g, exam(g), practical(g)))
    with Session.begin() as s:
        s.get(Certificate, first["certificate"]).expires = time.time() - 1

    def ordinary_attempt_is_insufficient(submission):
        aid = exam(g)
        assert not read(g.lead, f"/people/{g.uid}")["checks"][0]["eligible"]
        blocked(g.lead, "decide", sign(g, aid, submission, first["id"]), 409)
        mine = read(g.learner, "/mine")
        assert len(mine["certificates"]) == 1 and not mine["person"]["qualified"]

    # Valid new practice and an unrelated passing exam do not close the gap, even
    # during the window after expiry but before the scheduled worker has run.
    sid = practical(g)
    ordinary_attempt_is_insufficient(sid)
    assert post(g.admin, "skills/sweep")["assigned"] == 1
    en = certificate(read(g.learner, "/mine"), first["certificate"])["enrollment"]
    start = f"start/{en}/{g.paper}"
    assert g.learner.post("/api/" + start).status_code == 409
    ordinary_attempt_is_insufficient(sid)

    # The required course and the actual retraining enrollment lead to recertification.
    unit = g.learner.get("/api/learning").json()["courses"][0]["units"][0]
    assert post(g.learner, f"units/{unit['id']}/heartbeat", mode="finish", position=1, nonce="renew")[
        "done"
    ]
    aid = post(g.learner, start)["id"]
    assert post(g.learner, f"attempts/{aid}/submit", values={g.question: ["正确"]})["passed"]
    extra = exam(g)
    check = read(g.lead, f"/people/{g.uid}")["checks"][0]
    assert check["eligible"] and check["attempt"] == aid
    blocked(g.lead, "decide", sign(g, extra, sid, first["id"]), 409)
    latest = post(g.lead, "skills/decide", **sign(g, aid, sid, first["id"]))
    assert latest["certificate"] != first["certificate"]
    assert read(g.learner, "/mine")["person"]["qualified"]
