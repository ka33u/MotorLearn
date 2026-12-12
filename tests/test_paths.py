from io import BytesIO

from conftest import client, post, staff
from reportlab.pdfgen.canvas import Canvas
from test_exam import paper
from test_files import upload

from backend.db import Session
from backend.models import FileVersion
from workers.run import once


def publish(admin, index):
    buf = BytesIO()
    doc = Canvas(buf)
    doc.showPage()
    doc.drawString(60, 400, f"Sensor {index} - Set point 77%")
    doc.save()
    vid = upload(admin, f"meter{index}.pdf", buf.getvalue())
    assert once()
    post(admin, f"versions/{vid}/approve")
    body = dict(
        title=f"课程 {index}", chapters=[dict(title="操作", units=[dict(title="讲义", version=vid)])]
    )
    eid = post(admin, "courses", **body)["id"]
    post(admin, f"courses/{eid}/submit")
    post(admin, f"courses/{eid}/publish")
    return eid, vid


def stage(position, eid, n=1, pid=None):
    return dict(position=position, level=n, title=f"岗位阶段 {n}", days=7, courses=[eid], paper=pid)


def test_access_search_progression_and_transfer(admin):
    first, v1 = publish(admin, 1)
    second, v2 = publish(admin, 2)
    uid, employee = staff(admin)
    pos = employee["position"]
    pid, ids = paper(admin)
    c = client("learner")
    assert c.get("/api/paths/setup").status_code == 403
    assert c.post("/api/paths", json=stage(pos, first)).status_code == 403
    assert c.get("/api/learning/search?q=sensor").json()["hits"] == []
    assert post(admin, "paths", **stage(pos, first, 1, pid))["assigned"] == 1
    assert post(admin, "paths", **stage(pos, second, 2))["assigned"] == 0
    assert admin.post("/api/paths", json=stage(pos, second, 3)).status_code == 409
    assert admin.post("/api/paths", json=stage(pos, first)).status_code == 409
    assert c.get(f"/api/learning/{first}/cover").headers["content-type"] == "image/jpeg"
    assert c.get(f"/api/learning/{second}/cover").status_code == 404
    assert c.get(f"/api/access/{v2}").status_code == 403
    rows = c.get("/api/paths").json()["stages"]
    assert [st["status"] for st in rows] == ["active", "locked"]
    assert rows[1]["courses"][0]["id"] is None
    hits = c.get("/api/learning/search", params={"q": "sensor"}).json()["hits"]
    assert len(hits) == 1 and hits[0]["at"] == 2 and hits[0]["match"] == "Sensor"
    assert c.get("/api/learning/search", params={"q": "_"}).json()["hits"] == []
    assert c.get("/api/learning/search", params={"q": "77%"}).json()["hits"][0]["at"] == 2
    uri = f"units/{hits[0]['unit']}/heartbeat"
    post(c, uri, mode="start", position=1, nonce="one")
    assert post(c, uri, mode="finish", position=2, nonce="two")["done"]
    week = c.get("/api/learning").json()["week"]
    assert len(week) == 7 and all(day["seconds"] >= 0 for day in week)
    assert len(c.get("/api/tasks").json()) == 1
    en = c.get("/api/tasks").json()[0]["id"]
    aid = post(c, f"start/{en}/{pid}")["id"]
    assert post(c, f"attempts/{aid}/submit", values={ids[0]: ["正确"]})["passed"]
    assert [st["status"] for st in c.get("/api/paths").json()["stages"]] == ["done", "active"]
    assert c.get(f"/api/access/{v2}").is_success
    post(c, uri, mode="finish", position=2, nonce="three")
    assert len(c.get("/api/tasks").json()) == 2
    new_pos = post(admin, "positions", name="调岗后")["id"]
    post(admin, "paths", **stage(new_pos, second))
    changed = dict(employee, position=new_pos)
    assert admin.put(f"/api/users/{uid}", json=changed).is_success
    assert c.get("/api/tasks").status_code == 401
    c = client("learner")
    assert c.get(f"/api/access/{v1}").status_code == 403
    assert c.get(f"/api/attempts/{aid}").status_code == 403
    assert c.get(f"/api/learning/{first}/cover").status_code == 404
    assert c.get("/api/learning/search", params={"q": "Sensor 1"}).json()["hits"] == []
    assert [t["courses"][0]["id"] for t in c.get("/api/tasks").json()] == [second]
    assert len(admin.get(f"/api/report?person={uid}").json()) == 3
    # Explicit training assignments still grant independent access after a transfer.
    post(admin, "tasks", title="通用培训", kind="手动", courses=[first], due=4000000000, users=[uid])
    assert c.get(f"/api/access/{v1}").is_success
    assert admin.post(f"/api/courses/{first}/retire").status_code == 409
    assert c.get(f"/api/access/{v1}").is_success


def test_new_hire_course_only_and_subtitles(admin):
    pos = post(admin, "positions", name="质检")["id"]
    first, v1 = publish(admin, 1)
    second, v2 = publish(admin, 2)
    post(admin, "paths", **stage(pos, first))
    post(admin, "paths", **stage(pos, second, 2))
    staff(admin)
    c = client("learner")
    assert len(c.get("/api/tasks").json()) == 1
    hit = c.get("/api/learning/search?q=Sensor").json()["hits"][0]
    uri = f"units/{hit['unit']}/heartbeat"
    post(c, uri, mode="start", position=1, nonce="intro")
    post(c, uri, mode="finish", position=2, nonce="done")
    assert len(c.get("/api/tasks").json()) == 2
    with Session.begin() as s:
        doc = s.get(FileVersion, v1)
        doc.info = {"pages": 3, "indexed_pages": 1}
        doc.content = "sensor without page index"
        video = s.get(FileVersion, v2)
        video.kind = "video"
        video.content = "WEBVTT\n\n00:00:09.450 --> 00:00:12.900\nSensor check\n"
        video.info = {"duration": 13, "captions": {"lang": "en", "count": 1}}
    hits = c.get("/api/learning/search?q=sensor").json()["hits"]
    assert hits[0]["source"] == "字幕" and hits[0]["at"] == 9.45
    assert hits[1]["at"] is None
    assert not c.get("/api/learning/search?q=WEBVTT").json()["hits"]
    assert c.get("/api/learning/search?q=%20").status_code == 422


def test_reopen_only_blocked_position_exam(admin):
    from backend.models import Task

    eid, _ = publish(admin, 1)
    uid, employee = staff(admin)
    pid, ids = paper(admin)
    post(admin, "paths", **stage(employee["position"], eid, 1, pid))
    c = client("learner")
    row = c.get("/api/tasks").json()[0]
    en = row["id"]
    reopen = f"paths/{en}/reopen"
    start = f"start/{en}/{pid}"
    assert admin.post("/api/" + reopen).status_code == 409
    unit = c.get("/api/learning").json()["courses"][0]["units"][0]["id"]
    post(c, f"units/{unit}/heartbeat", mode="start", position=1, nonce="one")
    post(c, f"units/{unit}/heartbeat", mode="finish", position=2, nonce="two")
    for _ in range(2):
        aid = post(c, start)["id"]
        assert not post(c, f"attempts/{aid}/submit", values={ids[0]: ["错误"]})["passed"]
    assert c.post("/api/" + start).status_code == 409
    assert c.post("/api/" + reopen).status_code == 403
    new_pos = post(admin, "positions", name="临时岗位")["id"]
    assert admin.put(f"/api/users/{uid}", json=dict(employee, position=new_pos)).is_success
    assert admin.post("/api/" + reopen).status_code == 409
    with Session.begin() as s:
        s.get(Task, row["task"]).due = 1
    assert admin.put(f"/api/users/{uid}", json=employee).is_success
    c = client("learner")
    assert admin.get(f"/api/report?person={uid}").json()[0]["can_reopen"]
    result = post(admin, reopen)
    assert result["due"] > row["due"] and result["extra_tries"] == 1
    assert admin.post("/api/" + reopen).status_code == 409
    exam = c.get("/api/tasks").json()[0]["exams"][0]
    assert exam["tries"] == 3 and len(exam["history"]) == 2
    aid = post(c, start)["id"]
    assert post(c, f"attempts/{aid}/submit", values={ids[0]: ["正确"]})["passed"]
    assert c.get("/api/paths").json()["stages"][0]["status"] == "done"
    assert admin.post("/api/" + reopen).status_code == 409


def test_bookmarks_private_and_bounded(admin):
    first, v1 = publish(admin, 1)
    _, person = staff(admin)
    post(admin, "paths", **stage(person["position"], first))
    c = client("learner")
    unit = c.get("/api/learning").json()["courses"][0]["units"][0]["id"]
    uri = f"units/{unit}/bookmarks"
    for page in (0, 1.5, 3):
        assert c.post("/api/" + uri, json={"at": page}).status_code == 422
    entry = post(c, uri, at=2, body="复习")
    assert entry == post(c, uri, at=2, body="复习")
    detail = c.get("/api/learning").json()
    assert len(detail["notes"]) == 1 and detail["notes"][0]["at"] == 2
    assert detail["seconds"] == 0
    url = f"/api/notes/{entry['id']}"
    assert admin.delete(url).status_code == 404
    assert c.delete(url).is_success
    with Session.begin() as s:
        v = s.get(FileVersion, v1)
        v.kind = "video"
        v.info = {"duration": 5}
    assert c.post("/api/" + uri, json={"at": 5}).status_code == 422
    assert post(c, uri, at=1.234)["at"] == 1.234
    assert post(c, uri, at=0)["at"] == 0
