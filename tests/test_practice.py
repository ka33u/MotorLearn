"""Independent training tasks, reviewer separation and serialized practice decisions."""

import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier

import pytest
from conftest import client, post, staff
from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfWriter
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import func, select
from test_exam import paper

from backend import evidence
from backend.db import Session
from backend.models import Enrollment, Grade, Plan, Practice, Submission, Task
from backend.practice import practice_status
from workers.media import ffmpeg

STEPS = [
    {"title": "确认工单", "critical": True},
    {"title": "复核物料", "critical": False},
    {"title": "填写检验单", "critical": False},
]
RECORD = {"record": "在模拟工作台完成核对", "note": "已复核物料编码"}


def archive(c):
    response = c.get("/api/practice")
    assert response.is_success, response.text
    return response.json()


def rejected(c, url, body, code=422):
    response = c.post("/api/practice/" + url, json=body)
    assert response.status_code == code, response.text


@pytest.fixture
def team(admin):
    project = post(admin, "practice/projects", title="工单核对", steps=STEPS)["id"]
    learner, _ = staff(admin)
    mentor, _ = staff(admin, "mentor", "内部讲师")
    assessor, _ = staff(admin, "assessor", "实操考评员")
    return {
        "project": project,
        "learner": learner,
        "mentor": mentor,
        "assessor": assessor,
        "due": int(time.time()) + 7200,
    }


def test_project_and_assignment_guards(admin, team):
    data = archive(admin)
    assert data["can_assign"] and data["projects"] == [
        {"id": team["project"], "title": "工单核对", "steps": STEPS}
    ]
    people = {p["login"]: p for p in data["people"]}
    assert people["mentor"]["teach"] and not people["mentor"]["assess"]
    assert people["assessor"]["assess"] and not people["assessor"]["teach"]
    for steps in [
        [],
        [STEPS[0], STEPS[0]],
        [{"title": str(i), "critical": False} for i in range(21)],
        [{"title": "   ", "critical": True}],
        [{"title": "核对", "critical": 1}],
    ]:
        rejected(admin, "projects", {"title": "无效", "steps": steps})
    teacher = client("mentor")
    rejected(teacher, "projects", {"title": "实操", "steps": STEPS}, 403)
    rejected(teacher, "assign", team, 403)
    inactive, body = staff(admin, "inactive")
    assert admin.put(f"/api/users/{inactive}", json={**body, "active": False}).is_success
    assert inactive not in {p["id"] for p in archive(admin)["people"]}
    for changes in [
        {"mentor": team["learner"]},
        {"assessor": team["mentor"]},
        {"learner": 999999},
        {"learner": True},
        {"learner": inactive},
        {"mentor": team["assessor"], "assessor": team["mentor"]},
        {"assessor": team["learner"], "learner": team["assessor"]},
        {"due": time.time() - 1},
    ]:
        rejected(admin, "assign", {**team, **changes})
    rejected(admin, "assign", {**team, "project": 999999}, 404)
    assert archive(admin)["items"] == []
    with Session() as s:
        for model in [Plan, Task, Enrollment, Practice]:
            assert not s.scalar(select(func.count()).select_from(model))


def test_access_and_review_order(admin, team):
    pid = post(admin, "practice/assign", **team)["id"]
    rejected(admin, "assign", team, 409)
    learner, mentor, assessor = client("learner"), client("mentor"), client("assessor")
    for person in [learner, mentor, assessor]:
        data = archive(person)
        assert not data["can_assign"] and data["people"] == data["projects"] == []
        assert data["items"][0]["id"] == pid
        assert data["items"][0]["history"] == [] and data["items"][0]["status"] == "assigned"
    staff(admin, "other", "实操考评员")
    outsider = client("other")
    rejected(admin, f"{pid}/submit", RECORD, 403)
    rejected(learner, f"{pid}/submit", {**RECORD, "record": "   "})
    rejected(learner, f"{pid}/submit", {**RECORD, "status": "passed"})
    submission = post(learner, f"practice/{pid}/submit", **RECORD)["id"]
    assert archive(outsider) == {"can_assign": False, "projects": [], "people": [], "items": []}
    review = {"submission": submission, "note": "可以评分", "accept": True}
    grade = {"submission": submission, "scores": [100, 100, 100], "comment": "合格"}
    rejected(learner, f"{pid}/submit", RECORD, 409)
    rejected(admin, f"{pid}/mentor", review, 403)
    rejected(mentor, f"{pid}/mentor", {**review, "submission": submission + 1}, 409)
    rejected(mentor, f"{pid}/mentor", {**review, "note": " "})
    rejected(assessor, f"{pid}/grade", grade, 409)
    post(mentor, f"practice/{pid}/mentor", **review)
    rejected(mentor, f"{pid}/mentor", review, 409)
    rejected(admin, f"{pid}/grade", grade, 403)
    rejected(outsider, f"{pid}/grade", grade, 403)
    rejected(assessor, f"{pid}/grade", {**grade, "total": 100})
    rejected(assessor, f"{pid}/grade", {**grade, "comment": ""})
    for scores in [[85], [100, -1, 90], [101, 90, 90], [90, True, 90], [90, 90, 99.5], [90, 90, "90"]]:
        rejected(assessor, f"{pid}/grade", {**grade, "scores": scores})
    assert archive(learner)["items"][0]["status"] == "reviewed"
    with Session() as s:
        assert not s.scalar(select(Grade.id))


def summary_sheet(admin):
    response = admin.get("/api/report?excel=true")
    assert response.is_success
    sheet = load_workbook(BytesIO(response.content)).active
    assert [c.value for c in sheet[1][-3:]] == ["实操进度", "本轮实操分数", "关键项否决"]
    return [cell.value for cell in sheet[2][-3:]]


def test_rework_veto_history_and_completion(admin, team):
    pid = post(admin, "practice/assign", **team)["id"]
    learner, mentor, assessor = client("learner"), client("mentor"), client("assessor")
    with Session.begin() as s:
        enrollment = s.get(Practice, pid).enrollment
        task = s.get(Task, s.get(Enrollment, enrollment).task)
        task.due = time.time() - 3600
        assert practice_status(s, enrollment) == {
            "id": pid,
            "status": "assigned",
            "score": None,
            "veto": False,
        }
    initial = learner.get("/api/tasks").json()[0]
    assert initial["overdue"] and not initial["done"] and initial["practice"]["status"] == "assigned"
    assert not admin.get("/api/report").json()[0]["done"]
    assert summary_sheet(admin) == ["待提交", None, None]
    assert post(admin, f"tasks/{initial['task']}/remind")["count"] == 1
    ids = []
    for i, scores in enumerate([None, [59, 100, 100], [60, 89, 90], [60, 90, 90]]):
        sid = post(learner, f"practice/{pid}/submit", record=f"现场记录 {i}")["id"]
        ids.append(sid)
        review = {"submission": sid, "note": f"评语 {i}", "accept": bool(i)}
        if i:
            rejected(mentor, f"{pid}/mentor", {**review, "submission": ids[i - 1]}, 409)
        post(mentor, f"practice/{pid}/mentor", **review)
        if scores:
            grade = {"submission": sid, "scores": scores, "comment": f"考评 {i}"}
            rejected(assessor, f"{pid}/grade", {**grade, "submission": ids[i - 1]}, 409)
            post(assessor, f"practice/{pid}/grade", **grade)
            rejected(assessor, f"{pid}/grade", grade, 409)
        status = "passed" if i == 3 else "rework"
        assert archive(learner)["items"][0]["status"] == status
        with Session() as s:
            summary = practice_status(s, enrollment)
            assert summary["status"] == status and summary["veto"] == (i == 1)
            assert summary["score"] == [None, 86.33, 79.67, 80][i]
        for row in [learner.get("/api/tasks").json()[0], admin.get("/api/report").json()[0]]:
            assert row["done"] == (i == 3) and row["practice"] == summary
            assert "history" not in row["practice"]
        if i == 1:
            assert summary_sheet(admin) == ["需返工", 86.33, "是"]
    assert summary_sheet(admin) == ["已通过", 80, "否"]
    assert post(admin, f"tasks/{initial['task']}/remind")["count"] == 0
    rejected(learner, f"{pid}/submit", RECORD, 409)
    history = archive(admin)["items"][0]["history"]
    assert [entry["id"] for entry in history] == ids
    assert [entry["record"] for entry in history] == [f"现场记录 {i}" for i in range(4)]
    assert history[0]["grade"] is None and history[0]["mentor_note"] == "评语 0"
    assert history[1]["grade"] == {
        "scores": [59, 100, 100],
        "comment": "考评 1",
        "total": 86.33,
        "veto": True,
    }
    assert history[3]["status"] == "passed" and history[3]["grade"]["total"] == 80
    for person in [learner, mentor, assessor]:
        assert any("工单核对" in m["body"] for m in person.get("/api/me").json()["messages"])
    events = [e for e in admin.get("/api/audit").json() if "实操" in e["action"]]
    assert len(events) == 2 + 4 + 4 + 3
    assert all("现场记录" not in e["target"] for e in events)


def test_concurrent_requests_only_commit_once(admin, team):
    def duplicate(login, path, body):
        barrier = Barrier(2, timeout=10)

        def send(c):
            barrier.wait()
            return c.post("/api/practice/" + path, json=body)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(send, [client(login), client(login)]))
        assert sorted(r.status_code for r in responses) == [200, 409]
        return next(r.json()["id"] for r in responses if r.is_success)

    pid = duplicate("admin", "assign", team)
    sid = duplicate("learner", f"{pid}/submit", RECORD)
    duplicate("mentor", f"{pid}/mentor", {"submission": sid, "note": "同意", "accept": True})
    duplicate(
        "assessor",
        f"{pid}/grade",
        {
            "submission": sid,
            "scores": [80, 80, 80],
            "comment": "合格",
        },
    )
    with Session() as s:
        for model in [Plan, Task, Enrollment, Practice, Submission, Grade]:
            assert s.scalar(select(func.count()).select_from(model)) == 1


def test_independent_of_task_kind_and_theory_exam(admin, team):
    post(admin, "practice/assign", **team)
    pid, _ = paper(admin)
    post(
        admin,
        "tasks",
        title="理论测验",
        kind="实操培训",
        users=[team["learner"]],
        papers=[pid],
        due=team["due"],
    )
    learner = client("learner")
    theory, practice = learner.get("/api/tasks").json()
    assert theory["kind"] == practice["kind"]
    assert not theory["done"] and theory["practice"] is None
    assert practice["exams"] == [] and practice["practice"]["status"] == "assigned"
    assert learner.post(f"/api/start/{practice['id']}/{pid}").status_code == 403
    attempt = post(learner, f"start/{theory['id']}/{pid}")
    assert attempt["state"] == "active"
    assert len(archive(learner)["items"]) == 1


def test_scope_and_revoked_mentor_role(admin, team):
    post(admin, "roles", name="仅指派", permissions=["assign"])
    staff(admin, "assigner", "仅指派")
    assigner = client("assigner")
    pid = post(admin, "practice/assign", **team)["id"]
    assert archive(assigner)["items"] == [] and archive(assigner)["can_assign"]
    other = post(assigner, "practice/assign", **{**team, "due": team["due"] + 300})["id"]
    assert [item["id"] for item in archive(assigner)["items"]] == [other]
    assert [item["id"] for item in archive(admin)["items"]] == [other, pid]
    sid = post(client("learner"), f"practice/{pid}/submit", **RECORD)["id"]
    stale = client("mentor")
    org = admin.get("/api/org").json()
    mentor = next(p for p in org["users"] if p["id"] == team["mentor"])
    employee = next(role for role in org["roles"] if role["name"] == "普通员工")
    changed = {k: mentor[k] for k in ("name", "login", "dept", "position")}
    response = admin.put(f"/api/users/{team['mentor']}", json={**changed, "roles": [employee["id"]]})
    assert response.is_success
    assert stale.get("/api/practice").status_code == 401
    mentor = client("mentor")
    assert not archive(mentor)["items"]
    rejected(mentor, f"{pid}/mentor", {"submission": sid, "note": "同意", "accept": True}, 403)


def picture(fmt="PNG"):
    data = BytesIO()
    Image.new("RGB", (200, 100), "navy").save(data, format=fmt)
    return data.getvalue()


def report():
    data = BytesIO()
    c = Canvas(data)
    c.drawString(70, 400, "Practice record")
    c.save()
    return data.getvalue()


def evidence_post(c, pid, attachments, record=RECORD):
    return c.post(
        f"/api/practice/{pid}/submit-files",
        data=record,
        files=[("files", file) for file in attachments],
    )


def test_files_are_private_round_scoped_and_audited(admin, team, tmp_path):
    post(admin, "roles", name="指派专员", permissions=["assign"])
    staff(admin, "owner", "指派专员")
    staff(admin, "another", "指派专员")
    staff(admin, "other_assessor", "实操考评员")
    post(admin, "roles", name="报表专员", permissions=["report"])
    staff(admin, "reporter", "报表专员")
    owner, learner = client("owner"), client("learner")
    pid = post(owner, "practice/assign", **team)["id"]
    video = tmp_path / "clip.mp4"
    subprocess.run(
        [
            ffmpeg(),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=duration=2:size=240x144:rate=12",
            "-c:v",
            "libx264",
            "-movflags",
            "+faststart",
            video,
        ],
        check=True,
        timeout=30,
    )
    jpg, clip, pdf = picture("JPEG"), video.read_bytes(), report()
    # A structurally valid file with a declared duration over the allowed limit.
    mvhd = clip.index(b"mvhd")
    assert clip[mvhd + 4] == 0
    duration = mvhd + 20
    overlong = clip[:duration] + bytes.fromhex("ffffffff") + clip[duration + 4 :]
    for invalid in [overlong, clip[:-1], clip.replace(b"avc1", b"hvc1")]:
        assert evidence_post(learner, pid, [("录像.mp4", invalid, "video/mp4")]).status_code == 422
    files = [
        ("装配记录.jpg", jpg, "image/jpeg"),
        ("现场片段.mp4", clip, "video/mp4"),
        ("工程图纸.pdf", pdf, "application/pdf"),
    ]
    assert evidence_post(admin, pid, files).status_code == 403
    first = evidence_post(learner, pid, files)
    assert first.status_code == 200, first.text
    sid = first.json()["id"]
    assert evidence_post(learner, pid, files).status_code == 409
    base = f"/api/practice/{pid}/evidence/{sid}/"
    mentor = client("mentor")
    for user in [learner, owner, admin, mentor, client("assessor")]:
        meta = archive(user)["items"][0]["history"][0]["files"]
        assert meta == [dict(name=name, size=len(data), mime=mime) for name, data, mime in files]
        for i, (_, data, _) in enumerate(files, 1):
            response = user.get(base + str(i))
            assert response.status_code == 200 and response.content == data
            assert response.headers["content-type"] == "application/octet-stream"
            assert response.headers["content-disposition"].startswith("attachment;")
            assert response.headers["x-content-type-options"] == "nosniff"
            assert "no-store" in response.headers["cache-control"]
    for name in ("reporter", "another", "other_assessor"):
        person = client(name)
        assert archive(person)["items"] == []
        assert person.get(base + "1").status_code == 404
    assert "装配记录" not in admin.get("/api/report").text
    sheet = load_workbook(BytesIO(admin.get("/api/report?excel=true").content)).active
    assert "装配记录" not in str(list(sheet.values))
    assert "装配记录" not in learner.get("/api/tasks").text
    assert admin.get("/api/assets").json()["files"] == []
    post(mentor, f"practice/{pid}/mentor", submission=sid, note="补充记录", accept=False)
    second = evidence_post(learner, pid, [("补充.png", picture(), "image/png")]).json()["id"]
    assert learner.get(base + "1").content == jpg
    assert learner.get(f"/api/practice/{pid}/evidence/{second}/1").content == picture()
    assert learner.get(f"/api/practice/{pid}/evidence/{second}/2").status_code == 404
    other = post(admin, "practice/assign", **{**team, "due": team["due"] + 100})["id"]
    assert admin.get(f"/api/practice/{other}/evidence/{sid}/1").status_code == 404
    assert admin.get(base + "0").status_code == 422
    org = admin.get("/api/org").json()
    staffer = next(u for u in org["users"] if u["id"] == team["mentor"])
    body = {k: staffer[k] for k in ("name", "login", "dept", "position")}
    body["roles"] = [next(r["id"] for r in org["roles"] if r["name"] == "普通员工")]
    assert admin.put(f"/api/users/{staffer['id']}", json=body).is_success
    assert mentor.get(base + "1").status_code == 401
    assert client("mentor").get(base + "1").status_code == 404
    events = [r for r in admin.get("/api/audit").json() if "实操附件" in r["action"]]
    assert len([r for r in events if r["action"] == "提交实操附件"]) == 4
    assert len([r for r in events if r["action"] == "查看实操附件"]) == 17
    assert "装配记录" not in str(events)
    with Session() as s:
        meta = s.get(Submission, sid).evidence[1]
    path = evidence.DIRECTORY / meta["key"]
    path.write_bytes(b"x" * len(jpg))
    assert learner.get(base + "1").status_code == 409
    path.unlink()
    assert learner.get(base + "1").status_code == 404


def test_bad_files_rollback_scan_size_and_validation(admin, team, tmp_path, monkeypatch):
    directory = tmp_path / "practice"
    monkeypatch.setattr(evidence, "DIRECTORY", directory)
    pid = post(admin, "practice/assign", **team)["id"]
    learner = client("learner")
    png, pdf = picture(), report()
    writer = PdfWriter()
    writer.add_blank_page(width=500, height=700)
    writer.add_attachment("record.txt", b"internal sample")
    embedded = BytesIO()
    writer.write(embedded)
    ok = ("photo.png", png, "image/png")
    for bad in [
        ("a.png", b"", "image/png"),
        ("a.mp4", b"xxxxftypisomxxxx", "video/mp4"),
        ("a.jpg", png, "image/jpeg"),
        ("a.png", png, "text/html"),
        ("a.pdf", b"%PDF-1.7\n%%EOF", "application/pdf"),
        ("embedded.pdf", embedded.getvalue(), "application/pdf"),
        ("a.pdf", pdf.replace(b"/PageMode", b"/OpenAction"), "application/pdf"),
        ("a.pdf", pdf.replace(b"/PageMode", b"/Java#53cript"), "application/pdf"),
        ("a.pdf", pdf.replace(b"/PageMode", b"/EmbeddedFiles"), "application/pdf"),
        ("../bad.png", png, "image/png"),
        ("a.html", png, "text/html"),
        ("a.png", png + b"extra", "image/png"),
    ]:
        assert evidence_post(learner, pid, [ok, bad]).status_code == 422, bad[0]
        assert not list(directory.iterdir())
    assert evidence_post(learner, pid, [ok] * 4).status_code == 400
    assert evidence_post(learner, pid, [ok], {"record": " "}).status_code == 422
    assert (
        evidence_post(learner, pid, [("big.png", bytes(evidence.LIMIT + 1), "image/png")]).status_code
        == 413
    )
    assert (
        evidence_post(
            learner, pid, [("huge.png", bytes(evidence.LIMIT + 65536), "image/png")]
        ).status_code
        == 413
    )
    for failure, code in [(OSError, 503), (ValueError, 422)]:

        def blocked(path, failure=failure):
            raise failure()

        monkeypatch.setattr(evidence, "scan", blocked)
        assert evidence_post(learner, pid, [ok]).status_code == code
    assert not list(directory.iterdir())
    assert archive(learner)["items"][0]["history"] == []
    assert not [r for r in admin.get("/api/audit").json() if "实操附件" in r["action"]]


def test_simultaneous_evidence_submissions_keep_one_copy(admin, team, tmp_path, monkeypatch):
    directory = tmp_path / "private"
    monkeypatch.setattr(evidence, "DIRECTORY", directory)
    pid = post(admin, "practice/assign", **team)["id"]
    barrier = Barrier(2, timeout=10)

    def upload(c):
        barrier.wait()
        return evidence_post(c, pid, [("photo.png", picture(), "image/png")])

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(upload, [client("learner"), client("learner")]))
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert len(list(directory.iterdir())) == 1
    assert len(archive(admin)["items"][0]["history"]) == 1


def test_scan_holds_no_lock_and_detects_round_changes(admin, team, tmp_path, monkeypatch):
    directory = tmp_path / "practice"
    monkeypatch.setattr(evidence, "DIRECTORY", directory)
    pid = post(admin, "practice/assign", **team)["id"]
    learner, mentor = client("learner"), client("mentor")

    def other_round(path):
        # A text submission and a return must both commit while this scan is pending.
        sid = post(learner, f"practice/{pid}/submit", **RECORD)["id"]
        post(mentor, f"practice/{pid}/mentor", submission=sid, note="请补充", accept=False)

    monkeypatch.setattr(evidence, "scan", other_round)
    response = evidence_post(learner, pid, [("photo.png", picture(), "image/png")])
    assert response.status_code == 409 and "轮次" in response.json()["detail"]
    assert not list(directory.iterdir())
    entries = archive(learner)["items"][0]["history"]
    assert len(entries) == 1 and entries[0]["status"] == "rework" and entries[0]["files"] == []


def test_scan_rechecks_session_and_parser_timeout_cleans_up(admin, team, tmp_path, monkeypatch):
    directory = tmp_path / "practice"
    monkeypatch.setattr(evidence, "DIRECTORY", directory)
    pid = post(admin, "practice/assign", **team)["id"]
    learner = client("learner")
    files = [("report.pdf", report(), "application/pdf")]

    def timeout(args, **kwargs):
        assert "-I" in args and kwargs["timeout"] == 10 and kwargs["input"] == files[0][1]
        assert set(kwargs["env"]) <= {"SYSTEMROOT", "LANG"}
        raise subprocess.TimeoutExpired(args, 10)

    with monkeypatch.context() as patch:
        patch.setattr(evidence.subprocess, "run", timeout)
        assert evidence_post(learner, pid, files).status_code == 503
    assert not list(directory.iterdir())

    def revoke(path):
        assert learner.post("/api/logout").status_code == 200

    monkeypatch.setattr(evidence, "scan", revoke)
    assert evidence_post(learner, pid, files).status_code == 401
    assert not list(directory.iterdir())
    assert archive(admin)["items"][0]["history"] == []
