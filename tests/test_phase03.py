import re

import pytest
from conftest import client, post, staff
from sqlalchemy import select
from test_files import upload
from test_media import _video

from backend.db import Session
from backend.models import Audit, FileVersion
from scripts.https_pilot import policy
from workers.run import once


def test_adaptive_access_and_review(admin, tmp_path, monkeypatch):
    staff(admin)
    learner = client("learner")
    monkeypatch.setenv("HLS_HEIGHTS", "144,360")
    v = upload(admin, "课件.mp4", _video(tmp_path).read_bytes())
    assert once()
    preview = admin.get(f"/api/access/{v}").json()
    assert re.fullmatch("内部学习 · [A-F0-9]{10}", preview["watermark"])
    base = preview["base"]
    master = admin.get(base + "master.m3u8")
    assert master.status_code == 200
    assert master.text.count("#EXT-X-STREAM-INF:BANDWIDTH=") == 2
    for height in (144, 180):
        variant = f"{height}.m3u8"
        assert variant in master.text.splitlines()
        assert "#EXTINF:" in admin.get(base + variant).text
    assert learner.get(base + "master.m3u8").status_code == 403
    assert admin.get(base + "step-1-0.png").status_code == 404
    with Session.begin() as session:
        log = session.scalar(select(Audit).filter_by(action="课件预览"))
        assert log.target == f"{v} · " + preview["watermark"].split()[-1]
        version = session.get(FileVersion, v)
        # Old conversions may have multiple variants but no master playlist.
        version.info = {
            **version.info,
            "adaptive": False,
            "captions": {"source": "whisper", "reviewed": False},
        }
    assert admin.get(base + "master.m3u8").status_code == 404
    route = f"versions/{v}/"
    assert admin.post("/api/" + route + "approve").status_code == 409
    assert learner.post("/api/" + route + "confirm-captions").status_code == 403
    post(admin, route + "confirm-captions")
    assert admin.post("/api/" + route + "confirm-captions").status_code == 409
    post(admin, route + "approve")


def test_pilot_network_scope():
    assert policy("127.0.0.1", None) == "127.0.0.1/32"
    assert policy("10.0.0.8", "10.0.0.0/24") == "10.0.0.0/24"
    for ip, subnet in [
        ("0.0.0.0", None),
        ("10.0.0.8", None),
        ("10.0.0.8", "10.0.0.0/8"),
        ("10.0.0.8", "10.0.1.0/24"),
        ("192.168.2.255", "192.168.2.0/24"),
        ("203.0.113.5", "203.0.113.0/24"),
    ]:
        with pytest.raises(ValueError):
            policy(ip, subnet)
