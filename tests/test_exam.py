import time
from io import BytesIO

from conftest import client, post, staff
from openpyxl import load_workbook
from test_learning import published

from backend.db import Session
from backend.models import Attempt, Question


def paper(admin, manual=False):
    ids = [post(admin, "questions", bank="基础", kind="判断", prompt="1+1=2", answer=["正确"])["id"]]
    if manual:
        ids.append(post(admin, "questions", bank="基础", kind="简答", prompt="解释原因")["id"])
    return post(
        admin, "papers", title="基础测验", minutes=5, tries=2, passing=60, questions=ids, shuffle=True
    )["id"], ids


def test_flow(admin):
    eid, _ = published(admin)
    uid, person = staff(admin)
    out, _ = staff(admin, "outside")
    staff(admin, "lead", "部门负责人", person["dept"])
    pid, ids = paper(admin, True)
    t = post(
        admin,
        "tasks",
        title="=培训",
        kind="专项",
        departments=[person["dept"]],
        users=[uid, out],
        courses=[eid],
        papers=[pid],
        due=time.time() + 300,
    )
    assert t["count"] == 3
    c = client("learner")
    en = c.get("/api/tasks").json()[0]
    start = f"start/{en['id']}/{pid}"
    assert c.post("/api/" + start).status_code == 409
    unit = c.get("/api/learning").json()["courses"][0]["units"][0]
    post(c, f"units/{unit['id']}/heartbeat", mode="finish", position=1, nonce="1")
    a = post(c, start)
    assert "answer" not in a["questions"][0]
    url = f"attempts/{a['id']}"
    post(c, url + "/save", values={ids[0]: ["正确"]}, switched=True)
    with Session.begin() as s:
        s.get(Question, ids[0]).answer = ["错误"]
    c = client("learner")
    restored = post(c, start)
    assert restored["id"] == a["id"] and restored["switches"] == 1
    assert client("outside").get("/api/" + url).status_code == 403
    assert post(c, url + "/submit", values={ids[1]: ["文字"]})["state"] == "grading"
    assert c.post("/api/grading/" + str(a["id"]), json={"points": {}}).status_code == 403
    assert admin.get("/api/grading").json()[0]["id"] == a["id"]
    assert post(admin, "grading/" + str(a["id"]), points={ids[1]: 80})["score"] == 90
    assert post(c, url + "/submit", values={})["score"] == 90
    assert c.post("/api/" + start).status_code == 409
    assert c.get("/api/report").status_code == 403
    lead = client("lead")
    assert len(lead.get("/api/report").json()) == 2
    assert lead.get("/api/report?person=" + str(out)).json() == []
    assert c.get("/api/tasks").json()[0]["done"]
    results = admin.get("/api/report?excel=true")
    sheet = load_workbook(BytesIO(results.content)).active
    assert sheet.max_row == 4 and sheet["A2"].data_type == "s"
    assert post(admin, f"tasks/{t['id']}/remind")["count"] == 2


def test_timeout(admin):
    uid, _ = staff(admin)
    pid, ids = paper(admin)
    post(admin, "tasks", title="临时", kind="测验", users=[uid], papers=[pid], due=time.time() + 500)
    c = client("learner")
    en = c.get("/api/tasks").json()[0]
    url = f"start/{en['id']}/{pid}"
    attempt = post(c, url)
    with Session.begin() as s:
        s.get(Attempt, attempt["id"]).deadline = time.time() - 1
    assert post(c, f"attempts/{attempt['id']}/submit", values={ids[0]: ["正确"]})["score"] == 0
    next_try = post(c, url)
    assert post(c, f"attempts/{next_try['id']}/submit", values={ids[0]: ["正确"]})["passed"]
    assert c.post("/api/" + url).status_code == 409
