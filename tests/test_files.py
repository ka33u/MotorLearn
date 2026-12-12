import hashlib
import io
from zipfile import ZipFile

from conftest import client, post, staff

from backend.db import root
from samples.generate import generate
from workers.run import ffmpeg, once, run


def upload(c, name, data, asset=None):
    meta = dict(filename=name, size=len(data), digest=hashlib.sha256(data).hexdigest(), asset=asset)
    row = post(c, "uploads", **meta)
    path = f"uploads/{row['id']}"
    if not row["version"]:
        offset = len(data) // 2
        for i, chunk in [(0, data[:offset]), (offset, data[offset:])]:
            assert post(c, "uploads", **meta)["received"] == i
            assert c.put("/api/" + path + f"?offset={i}", content=chunk).is_success
    return post(c, path + "/finish")["id"]


def test_files(admin, tmp_path):
    generate(tmp_path)
    for path in sorted(tmp_path.iterdir()):
        data = path.read_bytes()
        vid = upload(admin, path.name, data)
        assert admin.get(f"/api/access/{vid}").status_code == 409
        assert once()
        row = admin.get("/api/assets").json()["files"][0]
        assert row["state"] == "ready", row
        info = admin.get(f"/api/access/{vid}").json()
        url = info["base"]
        assert admin.get(url + "original").content == data
        assert upload(admin, path.name, data) == vid
        if row["kind"] in ("office", "pdf"):
            assert admin.get(url + "preview.pdf").content.startswith(b"%PDF-")
            assert info["info"]["pages"] == (2 if path.suffix in (".pptx", ".ppt") else 1)
            assert admin.get(url + "cover.jpg").content.startswith(b"\xff\xd8")
        if row["kind"] == "video":
            assert info["info"]["heights"] == [180]
            assert info["info"]["tracks"] == 1
            segment = admin.get(url + "180.m3u8").text.splitlines()[-2]
            assert len(admin.get(url + segment).content) > 100
            run(
                ffmpeg(),
                "-v",
                "error",
                "-i",
                root / "preview" / str(vid) / "180.m3u8",
                "-f",
                "null",
                "-",
            )
        if row["kind"] == "audio":
            assert len(admin.get(url + "audio.m4a").content) > 100
        print(path.suffix, info["info"])


def test_restricted(admin):
    staff(admin)
    v = upload(admin, "readme.txt", b"training")
    once()
    url = admin.get(f"/api/access/{v}").json()["base"]
    c = client("learner")
    assert c.get(url + "original").status_code == 403
    assert c.get(f"/api/access/{v}").status_code == 403
    assert admin.get(url + "content.txt").text == "training"
    bad = upload(admin, "fake.pdf", b"not a pdf")
    once()
    assert admin.get(f"/api/access/{bad}").status_code == 409
    post(admin, f"versions/{bad}/retry")
    once()
    assert admin.get("/api/assets").json()["files"][0]["state"] == "failed"


def test_archive(admin):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("../fake.txt", "sample")
    vid = upload(admin, "unsafe.zip", buf.getvalue())
    once()
    assert admin.get(f"/api/access/{vid}").status_code == 409


def test_digest(admin):
    row = post(admin, "uploads", filename="a.txt", size=5, digest="a" * 64)
    url = "/api/uploads/" + str(row["id"])
    assert admin.put(url + "?offset=1", content=b"hello").status_code == 409
    assert admin.put(url + "?offset=0", content=b"hello").status_code == 200
    assert admin.post(url + "/finish").status_code == 422


def test_queue_order_and_outcome_messages(admin):
    a = upload(admin, "first.txt", b"workshop")
    b = upload(admin, "broken.pdf", b"not a pdf")

    def files():
        return {f["id"]: f for f in admin.get("/api/assets").json()["files"]}

    queued = files()
    assert queued[a]["ahead"] == 0 and queued[b]["ahead"] == 1 and queued[b]["waiting"] >= 0
    assert once()
    assert files()[b]["ahead"] == 0
    assert once()
    result = files()
    assert result[a]["state"] == "ready" and result[b]["state"] == "failed"
    assert result[a]["ahead"] is None and result[b]["attempts"] == 1
    messages = admin.get("/api/me").json()["messages"]
    for status in ("转换完成", "转换失败"):
        assert sum(status in m["body"] for m in messages) == 1
    post(admin, f"versions/{b}/retry")
    assert files()[b]["ahead"] == 0
