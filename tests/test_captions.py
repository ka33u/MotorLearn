import pytest
from conftest import client, post, staff
from fastapi import HTTPException
from test_files import upload

from backend.captions import normalize
from workers.run import ffmpeg, once, run

SAMPLE = "\ufeffWEBVTT FILE\r\n\r\n1\r\n00:00.100 --> 00:01.000\r\n线圈\r\n磁通\r\n\r\n00:00:01.100 --> 00:00:01.900\n示例".encode()


@pytest.mark.parametrize(
    "bad",
    [
        b"\xff",
        b"WEBVTT",
        b"WEBVTT\n\nSTYLE",
        b"WEBVTT\n\n00:00.000 --> 00:08.000\nA",
        SAMPLE.replace(b"01.900", b"00.999"),
        SAMPLE + b"<b>x</b>",
        SAMPLE + b"\x00",
        SAMPLE.replace(b"00.100", b"60.100"),
    ],
)
def test_invalid_cues(bad):
    with pytest.raises(HTTPException) as error:
        normalize(bad, 2)
    assert error.value.status_code == 422


def test_captions(admin, tmp_path):
    staff(admin, "trainer", "内部讲师")
    staff(admin, "other", "内部讲师")
    staff(admin)
    teacher = client("trainer")
    path = tmp_path / "demo.mp4"
    run(
        ffmpeg(),
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x180:r=8:d=2",
        "-c:v",
        "libx264",
        path,
    )
    vid = upload(teacher, path.name, path.read_bytes())
    api = f"/api/captions/{vid}?lang=zh-CN"
    assert teacher.put(api, content=SAMPLE).status_code == 409
    once()
    assert client("other").put(api, content=SAMPLE).status_code == 403
    assert client("learner").put(api, content=SAMPLE).status_code == 403
    url = teacher.get(f"/api/access/{vid}").json()["base"] + "captions.vtt"
    assert teacher.get(url).status_code == 404
    assert teacher.put(api, content=b"A" * 1048577).status_code == 413
    assert teacher.put(api, content=SAMPLE).json()["count"] == 2
    assert teacher.get("/api/assets?q=磁通").json()["files"][0]["info"]["captions"]["lang"] == "zh-CN"
    assert admin.get(url).status_code == 403
    assert teacher.get(url).headers["content-type"].startswith("text/vtt")
    assert teacher.get(url).text.startswith("WEBVTT\n\n00:00.100")
    post(admin, f"versions/{vid}/approve")
    assert teacher.put(api, content=SAMPLE).status_code == 409
    assert admin.put(api, content=SAMPLE).status_code == 409
    other = upload(teacher, "demo.txt", b"hello")
    once()
    assert teacher.put(f"/api/captions/{other}?lang=en", content=SAMPLE).status_code == 409
