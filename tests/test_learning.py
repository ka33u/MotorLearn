from conftest import client, post, staff
from test_files import upload

from backend.auth import add
from backend.db import Session
from backend.learning import merge
from backend.models import Enrollment, Plan, Task, TaskCourse
from workers.run import once


def published(admin):
    staff(admin, "author", "内部讲师")
    t = client("author")
    vid = upload(t, "training.txt", b"Training unit 1")
    once()
    body = dict(
        title="培训课程", chapters=[dict(title="第一章", units=[dict(title="阅读", version=vid)])]
    )
    assert t.post("/api/courses", json=body).status_code == 409
    post(admin, f"versions/{vid}/approve")
    eid = post(t, "courses", **body)["id"]
    assert admin.post(f"/api/courses/{eid}/publish").status_code == 409
    post(t, f"courses/{eid}/submit")
    assert t.post(f"/api/courses/{eid}/publish").status_code == 403
    post(admin, f"courses/{eid}/publish")
    return eid, vid


def test_learning(admin):
    eid, vid = published(admin)
    uid, _ = staff(admin)
    c = client("learner")
    assert not c.get("/api/learning").json()["courses"]
    with Session.begin() as s:
        plan = add(s, Plan, owner=1, title="plan")
        task = add(s, Task, plan=plan.id, due=2000000000)
        add(s, TaskCourse, task=task.id, edition=eid)
        add(s, Enrollment, user=uid, task=task.id)
    unit = c.get("/api/learning").json()["courses"][0]["units"][0]
    url = c.get(f"/api/access/{vid}").json()["base"]
    assert c.get(url + "original").status_code == 403
    assert c.get(url + "content.txt").is_success
    path = f"units/{unit['id']}/heartbeat"
    post(c, path, position=1, nonce="init", mode="start")
    p = post(c, path, position=1, nonce="a", mode="finish")
    assert p["done"]
    assert post(c, path, position=1, nonce="a")["seconds"] == p["seconds"]
    post(c, "logout")
    c = client("learner")
    assert c.get("/api/learning").json()["courses"][0]["percent"] == 100
    assert c.get(url + "content.txt").status_code == 403
    post(admin, f"courses/{eid}/retire")
    assert c.get(f"/api/access/{vid}").status_code == 403


def test_intervals():
    assert merge([[0, 3], [6, 10]], 2, 8) == [[0, 10]]


def test_reading_gaps_and_resumed_progress(admin):
    from io import BytesIO

    from pypdf import PdfWriter

    data = BytesIO()
    with PdfWriter() as writer:
        for _ in range(4):
            writer.add_blank_page(width=600, height=400)
        writer.write(data)
    vid = upload(admin, "four-pages.pdf", data.getvalue())
    assert once()
    post(admin, f"versions/{vid}/approve")
    eid = post(
        admin,
        "courses",
        title="阅读进度",
        chapters=[dict(title="四页", units=[dict(title="文档", version=vid)])],
    )["id"]
    post(admin, f"courses/{eid}/submit")
    post(admin, f"courses/{eid}/publish")
    uid, _ = staff(admin)
    post(admin, "tasks", title="阅读检查", kind="专项培训", due=4000000000, courses=[eid], users=[uid])
    c = client("learner")

    def latest():
        return c.get("/api/learning").json()["courses"][0]["units"][0]

    path = f"units/{latest()['id']}/heartbeat"
    first = post(c, path, position=1, nonce="one", mode="start")
    assert first["read_pages"] == 1 and first["next_unread"] == 2
    assert first == post(c, path, position=3, nonce="one")
    skipped = post(c, path, position=4, nonce="end", mode="finish")
    assert not skipped["done"] and skipped["percent"] == 50 and skipped["next_unread"] == 2
    assert latest()["progress"] == skipped
    assert post(c, path, position=3, nonce="pause", mode="pause")["read_pages"] == 2
    assert post(c, path, position=2, nonce="two")["next_unread"] == 3
    done = post(c, path, position=3, nonce="three", mode="finish")
    assert done["done"] and done["read_pages"] == 4 and done["next_unread"] is None
    assert latest()["progress"] == done
