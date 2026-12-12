import os
import secrets
import tempfile

import pytest

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DATABASE_URL=f"sqlite:///{tmp.name}/test.db",
    STORAGE=tmp.name,
    SIGNING_KEY=secrets.token_hex(32),
    BOOTSTRAP_LOGIN="admin",
    BOOTSTRAP_PASSWORD=secrets.token_hex(12),
    COOKIE_SECURE="false",
    SCAN_HOST="",
    OCR_ENGINE="off",
    WHISPER_MODEL="",
)
from fastapi.testclient import TestClient

from backend.db import engine
from backend.main import app
from backend.models import Base
from backend.seed import seed

headers = {"X-MotorLearn": "1"}
pwd = os.environ["BOOTSTRAP_PASSWORD"]


@pytest.fixture(autouse=True)
def setup():
    engine.dispose()
    if engine.url.database and os.path.exists(engine.url.database):
        os.rename(engine.url.database, os.path.join(tmp.name, secrets.token_hex(8) + ".db"))
    Base.metadata.create_all(engine)
    seed()


def client(login="admin"):
    c = TestClient(app, headers=headers)
    assert c.post("/api/login", json={"login": login, "password": pwd}).status_code == 200
    return c


@pytest.fixture
def admin():
    return client()


def post(c, path, **kw):
    r = c.post("/api/" + path, json=kw)
    assert r.status_code == 200, r.text
    return r.json()


def staff(admin, login="learner", role="普通员工", dept=None):
    org = admin.get("/api/org").json()
    dept = dept or post(admin, "departments", name=login + "部")["id"]
    pos = (
        org["positions"][0]["id"] if org["positions"] else post(admin, "positions", name="工程师")["id"]
    )
    data = dict(
        login=login,
        name=login,
        password=pwd,
        dept=dept,
        position=pos,
        roles=[next(r["id"] for r in org["roles"] if r["name"] == role)],
    )
    return post(admin, "users", **data)["id"], data
