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
