from conftest import client, headers, post, pwd, staff
from fastapi.testclient import TestClient

from backend.main import app


def test_scope(admin):
    dept = post(admin, "departments", name="技术")["id"]
    child = post(admin, "departments", name="设计", parent=dept)["id"]
    staff(admin, "lead", "部门负责人", dept)
    uid, data = staff(admin, dept=child)
    staff(admin, "outside")
    c = client("learner")
    assert c.get("/api/org").status_code == 403
    assert c.get("/api/audit").status_code == 403
    assert {u["login"] for u in client("lead").get("/api/org").json()["users"]} == {"lead", "learner"}
    data["active"] = False
    assert admin.put(f"/api/users/{uid}", json=data).status_code == 200
    assert c.get("/api/me").status_code == 401
    assert admin.get("/api/audit").json()[0]["action"] == "变更员工"


def test_throttle():
    c = TestClient(app)
    assert c.post("/api/login").status_code == 403
    for _ in range(6):
        assert (
            c.post(
                "/api/login", headers=headers, json=dict(login="admin", password=pwd + "bad")
            ).status_code
            == 401
        )
    assert (
        c.post("/api/login", headers=headers, json=dict(login="admin", password=pwd)).status_code == 429
    )


def test_custom(admin):
    role = post(admin, "roles", name="审核人", permissions=["review"])
    uid, data = staff(admin)
    data["roles"] += [role["id"]]
    assert admin.put(f"/api/users/{uid}", json=data).is_success
    assert client("learner").get("/api/me").json()["permissions"] == ["review"]
