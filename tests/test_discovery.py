from io import BytesIO

from conftest import client, post, staff
from openpyxl import load_workbook
from test_files import upload

from backend.db import Session
from backend.models import FileVersion
from workers.run import once


def publish(admin, title, content):
    vid = upload(admin, title + ".txt", content.encode())
    assert once()
    post(admin, f"versions/{vid}/approve")
    eid = post(
        admin,
        "courses",
        title=title,
        chapters=[dict(title="实训", units=[dict(title="课件", version=vid)])],
    )["id"]
    post(admin, f"courses/{eid}/submit")
    post(admin, f"courses/{eid}/publish")
    return eid, vid


def test_search_unicode_and_wrapped_captions(admin):
    uid, _ = staff(admin)
    page, _ = publish(admin, "设置参数", "ＡＢＣ＿７７％ 误差３㎜ H₂O")
    video, vid = publish(
        admin,
        "字幕练习",
        "WEBVTT\n\n00:01.150 --> 00:04.000\nＭotor\n   speed\n\n00:04.000 --> 00:05.000\n电机\n转速\n",
    )
    with Session.begin() as s:
        v = s.get(FileVersion, vid)
        v.kind = "video"
        v.info = {"duration": 6, "captions": {"count": 2, "lang": "zh-CN"}}
    learner = client("learner")

    def hits(q):
        response = learner.get("/api/learning/search", params={"q": q})
        assert response.is_success
        return response.json()["hits"]

    assert not hits("abc")
    post(admin, "tasks", title="培训", kind="通用", courses=[page, video], due=4000000000, users=[uid])
    for term in ("ＡＢＣ＿７７％", "abc_77%", "误差3mm", "H₂O", "h2o"):
        assert [hit["course"] for hit in hits(term)] == [page]
    for term in ("motor speed", "ＭＯＴＯＲ　ＳＰＥＥＤ", "motor    speed"):
        assert [hit["at"] for hit in hits(term)] == [1.15]
    for term in ("电机转速", "电机 转速"):
        assert [hit["at"] for hit in hits(term)] == [4]
    for term in ("speed 电机", "WEBVTT", "-->", "abc%77%", "a_c"):
        assert not hits(term)
    assert learner.get("/api/learning/search", params={"q": "\0"}).status_code == 422


def test_transfer_keeps_historical_position_in_reports_and_excel(admin):
    uid, user = staff(admin)
    old = user["position"]
    new = post(admin, "positions", name="质量主管")["id"]
    edition, _ = publish(admin, "通用规范", "检查记录")
    for position, title in ((old, "工程训练"), (new, "质量训练")):
        post(admin, "paths", position=position, level=1, title=title, courses=[edition], days=7)
    post(admin, "tasks", title="常规任务", kind="手动", courses=[edition], due=4000000000, users=[uid])
    assert admin.put(f"/api/users/{uid}", json={**user, "position": new}).is_success

    def rows(position):
        return admin.get("/api/report", params={"person": uid, "position": position}).json()

    assert [(r["title"], r["position"]) for r in rows(old)] == [("L1 · 工程训练", "工程师")]
    assert {r["title"] for r in rows(new)} == {"L1 · 质量训练", "常规任务"}
    assert all(r["position"] == "质量主管" for r in rows(new))
    export = admin.get("/api/report", params={"person": uid, "position": old, "excel": True})
    sheet = load_workbook(BytesIO(export.content), read_only=True).active
    header, row = list(sheet.values)
    assert header[4] == "任务归属岗位" and row[4] == "工程师"
