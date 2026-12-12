"""Run against a disposable SQLite DB or fresh isolated PostgreSQL databases."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import httpx
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

from samples.generate import generate
from scripts.backup import backup, postgres, restore


@contextmanager
def serve(env):
    server = subprocess.Popen([sys.executable, "-m", "scripts.serve"], env=env)
    worker = subprocess.Popen([sys.executable, "-m", "workers.run"], env=env)
    try:
        for _ in range(150):
            if server.poll() is not None or worker.poll() is not None:
                raise RuntimeError("服务启动失败")
            try:
                urllib.request.urlopen(env["BASE_URL"] + "/api/health", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        yield
    finally:
        for process in (worker, server):
            process.terminate()
            process.wait()


def verify(env):
    with (
        serve(env),
        httpx.Client(base_url=env["BASE_URL"] + "/api/", headers={"X-MotorLearn": "1"}) as c,
    ):
        assert c.post(
            "login", json={"login": "student", "password": env["BOOTSTRAP_PASSWORD"]}
        ).is_success
        data = c.get("learning").json()
        assert data["courses"][0]["percent"] == 100
        assert c.get("tasks").json()[0]["exams"][0]["history"][0]["score"] == 100
        for row in data["courses"][0]["units"]:
            url = c.get("access/" + str(row["version"])).json()["base"]
            name = (
                "preview.pdf"
                if row["kind"] in ("office", "pdf")
                else "180.m3u8"
                if row["kind"] == "video"
                else "content.txt"
            )
            assert c.get(env["BASE_URL"] + url + name).is_success
        print("学习、考试、文件复核通过", flush=True)


def main(tmp):
    cfg = dotenv_values(".env")
    pg = "--postgres" in sys.argv
    url = "sqlite:///" + str(tmp / "test.db")
    if pg:
        base = make_url(os.environ.get("PG_TEST_URL") or cfg["DATABASE_URL"])
        assert base.get_backend_name() == "postgresql"
        name = "ml_test_" + secrets.token_hex(5)
        postgres("createdb", base, name)
        url = base.set(database=name).render_as_string(hide_password=False)
        print("PostgreSQL 临时库", name, flush=True)
    generate(tmp / "samples")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    env = dict(
        os.environ,
        DATABASE_URL=url,
        STORAGE=str(tmp / "files"),
        BOOTSTRAP_LOGIN="admin",
        BOOTSTRAP_PASSWORD=secrets.token_hex(18),
        SIGNING_KEY=secrets.token_hex(32),
        COOKIE_SECURE="false",
        PORT=port,
        BASE_URL="http://127.0.0.1:" + port,
        SAMPLES=str(tmp / "samples"),
        SCAN_HOST="",
        OCR_ENGINE="off",
        WHISPER_MODEL="",
    )
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
    subprocess.run([sys.executable, "-m", "backend.seed"], env=env, check=True)
    with serve(env):
        subprocess.run(["npm", "test"], cwd="frontend", env=env, check=True)
    verify(env)
    if pg:
        backup(url, tmp / "files", tmp / "backup")
        postgres("createdb", base, name + "_copy")
        clone = base.set(database=name + "_copy").render_as_string(hide_password=False)
        restore(clone, tmp / "restored", tmp / "backup")
        verify(dict(env, DATABASE_URL=clone, STORAGE=str(tmp / "restored")))
        print("PostgreSQL 恢复复核通过", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
