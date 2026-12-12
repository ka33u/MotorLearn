from io import BytesIO

from conftest import client, post, pwd, staff
from openpyxl import load_workbook


def send(c, kind, rows):
    path = "/api/excel/" + kind
    book = load_workbook(BytesIO(c.get(path).content))
    for row in rows:
        book.active.append(row)
    buf = BytesIO()
    book.save(buf)
    return c.post(path, files={"file": ("data.xlsx", buf.getvalue())})


def test_employee_import(admin):
    d = post(admin, "departments", name="技术")["id"]
    p = post(admin, "positions", name="设计")["id"]
    row = ["A001", "测试人员", d, p, pwd]
    response = send(admin, "employees", [row, row])
    assert response.status_code == 422 and "第 3 行" in response.json()["detail"]
    assert len(admin.get("/api/org").json()["users"]) == 1
    assert send(admin, "employees", [row]).json()["count"] == 1
    c = client("A001")
    assert c.get("/api/excel/employees").status_code == 403
    assert c.get("/api/me").json()["permissions"] == []


def test_question_import(admin):
    staff(admin, "teacher", "内部讲师")
    c = client("teacher")
    row = ["测试", "多选", "选择两项", "A\nB\nC", "A\nB", 2, "测试", "解析"]
    assert send(c, "questions", [row]).is_success
    assert send(c, "questions", [[*row[:-1], "=SUM(1,2)"]]).status_code == 422
    url = "/api/excel/questions?export=true"
    assert load_workbook(BytesIO(c.get(url).content)).active.max_row == 2
    assert load_workbook(BytesIO(admin.get(url).content)).active.max_row == 1
