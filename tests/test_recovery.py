import hashlib
import time

from conftest import client, post, staff
from sqlalchemy import select
from test_files import upload

from backend.db import Session, root
from backend.models import Job
from workers.run import once


def test_resumable_across_sessions(admin):
    staff(admin, "teacher", "内部讲师")
    author = client("teacher")
    content = b"t" * (4 * 1024 * 1024) + b"end"
    meta = {"filename": "long.txt", "size": len(content), "digest": hashlib.sha256(content).hexdigest()}
    row = post(author, "uploads", **meta)
    url = f"/api/uploads/{row['id']}"
    assert author.put(url + "?offset=0", content=content[:-3]).is_success
    post(author, "logout")
    c = client("teacher")
    assert post(c, "uploads", **meta)["received"] == len(content) - 3
    assert c.put(url + "?offset=" + str(len(content) - 3), content=content[-3:]).is_success
    vid = post(c, f"uploads/{row['id']}/finish")["id"]
    with Session.begin() as s:
        job = s.scalar(select(Job).where(Job.version == vid))
        job.attempts = 1
        job.status = "running"
        job.updated = time.time() - 4100
    assert once()
    asset = c.get("/api/assets").json()["files"][0]
    assert asset["state"] == "ready"
    assert not (root / f"upload-{row['id']}.part").exists()
    url = c.get(f"/api/access/{vid}").json()["base"]
    assert c.get(url + "original").content == content
    parts = url.split("/")
    parts[4] = "1"
    assert c.get("/".join(parts) + "original").status_code == 403
    next_version = upload(c, "long.txt", b"edition two", asset["asset"])
    assert next_version != vid
    once()
    assert c.get(url + "content.txt").content == content


def test_upload_permission_and_scan(admin):
    staff(admin)
    c = client("learner")
    assert (
        c.post("/api/uploads", json={"filename": "note.txt", "size": 3, "digest": "0" * 64}).status_code
        == 403
    )
    for name in ("../note.txt", "a.svg", "x.exe", "x.js"):
        assert (
            admin.post(
                "/api/uploads", json={"filename": name, "size": 3, "digest": "0" * 64}
            ).status_code
            == 422
        )
    vid = upload(admin, "test.txt", b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE")
    once()
    assert admin.get(f"/api/access/{vid}").status_code == 409


def test_untrusted_html_is_text(admin):
    raw = b"<script>void 0</script>"
    vid = upload(admin, "lecture.html", raw)
    once()
    url = admin.get(f"/api/access/{vid}").json()["base"]
    result = admin.get(url + "content.txt")
    assert result.headers["content-type"].startswith("text/plain")
    assert result.headers["x-content-type-options"] == "nosniff"
    assert result.content == raw
