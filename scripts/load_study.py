"""Exercise real study routes in a fresh local-only PostgreSQL cluster. Never use a live URL."""

import argparse
import asyncio
import hashlib
import json
import math
import os
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import httpx
from reportlab.pdfgen import canvas

BASE = Path(__file__).resolve().parents[1]
HEADER = {"X-MotorLearn": "1"}


def run(*args, **kwargs):
    subprocess.run(args, check=True, cwd=BASE, timeout=90, **kwargs)


@contextmanager
def sandbox(tmp):
    # Private Unix socket, no listening TCP ports. Never consume PG_TEST_URL or project credentials.
    for name in list(os.environ):
        if name.startswith("PG"):
            os.environ.pop(name)
    pg = tmp / "cluster"
    run(
        "initdb",
        "-D",
        pg,
        "-U",
        "tester",
        "-A",
        "trust",
        "--no-locale",
        "-E",
        "UTF8",
        stdout=subprocess.DEVNULL,
    )
    run(
        "pg_ctl",
        "-D",
        pg,
        "-l",
        tmp / "postgres.log",
        "-o",
        f"-k {tmp} -h ''",
        "-w",
        "start",
        stdout=subprocess.DEVNULL,
    )
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        os.environ.update(
            DATABASE_URL=f"postgresql+psycopg://tester@/postgres?host={tmp}",
            PYTHON_DOTENV_DISABLED="1",
            STORAGE=str(tmp / "files"),
            SIGNING_KEY=secrets.token_hex(32),
            BOOTSTRAP_LOGIN="loadadmin",
            BOOTSTRAP_PASSWORD=secrets.token_hex(24),
            SCAN_HOST="",
            OCR_ENGINE="off",
            WHISPER_MODEL="",
            HLS_HEIGHTS="180,360",
            COOKIE_SECURE="false",
            PORT=port,
        )
        run(sys.executable, "-m", "alembic", "upgrade", "head")
        yield "http://127.0.0.1:" + port
    finally:
        run("pg_ctl", "-D", pg, "-m", "fast", "-w", "stop", stdout=subprocess.DEVNULL)


@contextmanager
def service(log, url, client):
    front = log.parent / "frontend"
    if client:
        if not (client / "index.html").is_file():
            raise FileNotFoundError("请指定已构建的前端目录")
        front.mkdir()
        (front / "dist").symlink_to(client.resolve(), target_is_directory=True)
    port = os.environ["PORT"]
    with log.open("w") as stream:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "scripts.serve:app" if client else "backend.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                port,
                "--no-access-log",
            ],
            cwd=log.parent,
            env={**os.environ, "PYTHONPATH": str(BASE)},
            stdout=stream,
            stderr=stream,
        )
        try:
            with httpx.Client(base_url=url, trust_env=False, timeout=10, headers=HEADER) as admin:
                for _ in range(120):
                    if proc.poll() is not None:
                        raise RuntimeError("测试服务退出，检查是否已构建 frontend/dist")
                    try:
                        if admin.get("/api/health").is_success:
                            break
                    except httpx.ConnectError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("测试服务超时")
                yield admin
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            text = log.read_text()
            if "QueuePool limit" in text:
                print("服务记录 SQLAlchemy 连接池等待超时", flush=True)


def users(count):
    # Pre-authenticated, distinct employee sessions. Do not benchmark password hashing.
    from sqlalchemy import select

    from backend.auth import digest
    from backend.db import Session
    from backend.models import Login, Membership, Role, User
    from backend.seed import seed

    seed()
    tokens = [secrets.token_urlsafe(40) for _ in range(count)]
    with Session.begin() as s:
        role = s.scalar(select(Role.id).where(Role.name == "普通员工"))
        people = [
            User(login=f"learner{i}", name=f"测试学员{i}", password="disabled") for i in range(count)
        ]
        s.add_all(people)
        s.flush()
        ids = [u.id for u in people]
        for uid, token in zip(ids, tokens, strict=True):
            s.add(Membership(user=uid, role=role))
            s.add(Login(user=uid, token=digest(token), expires=time.time() + 1800))
    return ids, tokens


def course(admin, ids, tmp):
    from workers.media import ffmpeg
    from workers.run import once

    def post(route, **data):
        return admin.post("/api/" + route, json=data).raise_for_status().json()

    def upload(file):
        data = file.read_bytes()
        row = post(
            "uploads", filename=file.name, size=len(data), digest=hashlib.sha256(data).hexdigest()
        )
        path = f"uploads/{row['id']}"
        for offset in range(0, len(data), 4096 * 1024):
            admin.put(
                "/api/" + path + f"?offset={offset}", content=data[offset : offset + 4096 * 1024]
            ).raise_for_status()
        vid = post(path + "/finish")["id"]
        if not once():
            raise RuntimeError("课件没有进入转换队列")
        post(f"versions/{vid}/approve")
        return vid

    post("login", login="loadadmin", password=os.environ["BOOTSTRAP_PASSWORD"])
    pdf = tmp / "lesson.pdf"
    c = canvas.Canvas(str(pdf), invariant=1)
    for page in (1, 2):
        c.drawString(60, 700, f"Training sample {page}")
        c.showPage()
    c.save()
    movie = tmp / "lesson.mp4"
    run(
        ffmpeg(),
        "-v",
        "error",
        "-nostdin",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=duration=21:size=640x360:rate=15",
        "-f",
        "lavfi",
        "-i",
        "sine=duration=21",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        movie,
    )
    lessons = [
        dict(title=name, version=upload(file)) for name, file in [("阅读", pdf), ("观看", movie)]
    ]
    eid = post("courses", title="压力测试", chapters=[dict(title="第一章", units=lessons)])["id"]
    post(f"courses/{eid}/submit")
    post(f"courses/{eid}/publish")
    post("tasks", title="课件练习", kind="专项培训", due=time.time() + 3600, courses=[eid], users=ids)
    return eid


def percentile(values, q):
    return round(sorted(values)[math.ceil(len(values) * q) - 1], 1) if values else None


async def burst(url, tokens, eid, timeout, stream):
    context = ssl.create_default_context()
    samples = []
    gate = asyncio.Event()

    async def learner(token):
        async with httpx.AsyncClient(
            base_url=url,
            headers=HEADER,
            cookies={"ml": token},
            trust_env=False,
            timeout=timeout,
            verify=context,
        ) as client:

            async def request(action, route, check, data=None):
                t = time.perf_counter()
                try:
                    if not route.startswith("/api/"):
                        raise ValueError("路径超出测试范围")
                    if data is None:
                        response = await client.get(route)
                    else:
                        response = await client.post(route, json=data)
                    if not response.is_success:
                        reason = str(response.status_code)
                    elif not check(response):
                        reason = "content"
                    else:
                        reason = "ok"
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
                    reason = type(e).__name__
                samples.append((action, (time.perf_counter() - t) * 1000, reason))
                return response if reason == "ok" else None

            await gate.wait()
            lesson = await request(
                "learning", "/api/learning", lambda r: r.json()["courses"][0]["id"] == eid
            )
            if not lesson:
                return False
            paper, video = lesson.json()["courses"][0]["units"]

            async def access(unit):
                r = await request(
                    "access",
                    f"/api/access/{unit['version']}",
                    lambda r: r.json()["base"].startswith("/api/media/"),
                )
                return r.json()["base"] if r else None

            base = await access(paper)
            if not base or not await request(
                "pdf", base + "preview.pdf", lambda r: r.content.startswith(b"%PDF-")
            ):
                return False
            for page in (1, 2):
                if not await request(
                    "heartbeat",
                    f"/api/units/{paper['id']}/heartbeat",
                    lambda r, page=page: (
                        r.json()["position"] == page and r.json()["done"] == (page == 2)
                    ),
                    {
                        "nonce": secrets.token_hex(16),
                        "position": page,
                        "mode": "start" if page == 1 else "finish",
                    },
                ):
                    return False
            base = await access(video)
            if not base:
                return False
            plan = await request("playlist", base + "180.m3u8", lambda r: "#EXT-X-ENDLIST" in r.text)
            if not plan:
                return False
            parts = [line for line in plan.text.splitlines() if line.endswith(".ts")]

            def segment_ok(r):
                return r.content.startswith(b"G") and len(r.content) > 188

            if not await request("segment", base + parts[0], segment_ok):
                return False
            if stream:
                # Pace subsequent fragments and playback updates, never count a skipped range as watched.
                anchor = time.perf_counter()
                # 21 s fixture, now 2 + 5 + 5 + 5 + 4 s. Keep the same prefetch
                # lead and all seven heartbeat times, with no overlapping slots.
                segments = {1: 1, 5: 2, 10: 3, 16: 4}
                for second in sorted([*range(0, 19, 3), *segments]):
                    await asyncio.sleep(max(0, anchor + second - time.perf_counter()))
                    if second in segments:
                        idx = segments[second]
                        if not await request("segment", base + parts[idx], segment_ok):
                            return False
                    elif not await request(
                        "video_beat",
                        f"/api/units/{video['id']}/heartbeat",
                        lambda r, n=second: r.json()["position"] == n,
                        {
                            "nonce": secrets.token_hex(16),
                            "position": second,
                            "mode": "tick" if second else "start",
                        },
                    ):
                        return False
            return True

    tasks = [asyncio.create_task(learner(token)) for token in tokens]
    await asyncio.sleep(0)
    started = time.perf_counter()
    gate.set()
    results = await asyncio.gather(*tasks)
    elapsed = time.perf_counter() - started
    errors = Counter(status for _, _, status in samples if status != "ok")
    stats = {}
    for name in ["all", *sorted({s[0] for s in samples})]:
        rows = [s for s in samples if name in ("all", s[0])]
        latencies = [latency for _, latency, status in rows if status == "ok"]
        stats[name] = dict(
            total=len(rows),
            errors=len(rows) - len(latencies),
            p50=percentile(latencies, 0.5),
            p95=percentile(latencies, 0.95),
            p99=percentile(latencies, 0.99),
        )
    print(
        json.dumps(
            dict(
                users=len(tokens),
                stream=stream,
                completed=sum(results),
                elapsed=round(elapsed, 2),
                ok_per_sec=round((len(samples) - sum(errors.values())) / elapsed, 1),
                failure_pct=round(100 * sum(errors.values()) / len(samples), 3),
                errors=errors,
                ms=stats,
            ),
            ensure_ascii=False,
        ),
        flush=True,
    )
    if errors:
        from sqlalchemy import text

        from backend.db import engine

        with engine.connect() as conn:
            data = conn.execute(
                text(
                    "SELECT state,wait_event,count(*),round(extract(epoch from max(clock_timestamp()-state_change)),1) "
                    "FROM pg_stat_activity WHERE datname='postgres' AND usename='tester' AND pid!=pg_backend_pid() "
                    "GROUP BY state,wait_event ORDER BY 3 DESC"
                )
            )
            print("临时集群当前状态 / 等待事件 / 数量 / 最长状态秒数", list(data), flush=True)
    return not errors


def verify_records(ids, stream):
    from sqlalchemy import func, select

    from backend.db import Session
    from backend.models import Audit, Event, Progress

    with Session() as s:
        read = set(s.scalars(select(Progress.user).where(Progress.done, Progress.position == 2)))
        played = set(s.scalars(select(Progress.user).where(Progress.position == 18)))
        events = s.scalar(select(func.count(Event.id)))
        marks = s.scalar(select(func.count(Audit.id)).where(Audit.action == "课件预览"))
    if (
        read != set(ids)
        or played != (set(ids) if stream else set())
        or events != len(ids) * (9 if stream else 2)
    ):
        raise RuntimeError("服务器记录数量或断点不匹配")
    if marks != 2 * len(ids):
        raise RuntimeError("课件预览审计数量不匹配")
    print(
        "已核对文档人数、视频断点人数、学习事件、预览审计",
        len(read),
        len(played),
        events,
        marks,
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--levels", type=int, nargs="+", default=[50, 100, 300, 500])
    parser.add_argument("--timeout", type=int, default=12)
    parser.add_argument(
        "--stream", action="store_true", help="额外按 3 秒间隔上报视频进度，并读取后续分片"
    )
    parser.add_argument("--weak", action="store_true", help="仅运行本机 Chrome 限速验收")
    parser.add_argument(
        "--client", type=Path, default=BASE / "frontend/dist", help="限速测试所用构建目录"
    )
    args = parser.parse_args()
    if sum(args.levels) > 2000:
        parser.error("单次仅允许合计最多 2000 个独立测试账号")
    if not (1 <= min(args.levels) <= max(args.levels) <= 1000 and 2 <= args.timeout <= 45):
        parser.error("每级仅可 1 至 1000 人，单次等待 2 至 45 秒")
    with tempfile.TemporaryDirectory(prefix="ml-load-", dir="/tmp") as tmpdir:
        tmp = Path(tmpdir)
        with sandbox(tmp) as url:
            ids, tokens = users(2 if args.weak else sum(args.levels))
            with service(tmp / "server.log", url, args.client if args.weak else None) as admin:
                eid = course(admin, ids, tmp)
                if args.weak:
                    run(
                        "node",
                        "frontend/field/weak.mjs",
                        env={**os.environ, "BASE_URL": url, "LOAD_SESSION": tokens[0]},
                    )
                else:
                    for level in args.levels:
                        if not asyncio.run(burst(url, tokens[:level], eid, args.timeout, args.stream)):
                            raise SystemExit("本轮失败，停止更高并发")
                        tokens = tokens[level:]
                    verify_records(ids, args.stream)
            from backend.db import engine

            engine.dispose()


if __name__ == "__main__":
    main()
