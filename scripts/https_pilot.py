"""Isolated native pilot. The pilot has its own users, storage and CA, never a public listener."""

import argparse
import ipaddress
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import make_url

from scripts.backup import postgres
from scripts.launch import local_postgres

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".local/pilot03"
PRIVATE = [ipaddress.ip_network(x) for x in ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]]


def policy(address, subnet):
    host = ipaddress.IPv4Address(address)
    if address == "127.0.0.1" and not subnet:
        return "127.0.0.1/32"
    network = ipaddress.IPv4Network(subnet or "0.0.0.0/0")
    if (
        not any(network.subnet_of(r) for r in PRIVATE)
        or host not in network
        or network.prefixlen < 16
        or host in {network.network_address, network.broadcast_address}
    ):
        raise ValueError("局域网试用须指定本机私有 IPv4 与包含它的局域网段，范围不能超过 /16")
    return str(network)


def initialize():
    f = STATE / "pilot.env"
    if not f.exists():
        values = {
            "BOOTSTRAP_LOGIN": "admin",
            "BOOTSTRAP_PASSWORD": secrets.token_urlsafe(22),
            "SIGNING_KEY": secrets.token_hex(32),
        }
        # Reuse only the local Unix-socket server, never the application's database.
        url = make_url(dotenv_values(ROOT / ".env").get("DATABASE_URL") or "sqlite://")
        if (
            url.get_backend_name() == "postgresql"
            and not url.host
            and str(url.query.get("host", "")).startswith("/")
        ):
            name = "ml_pilot03_" + secrets.token_hex(5)
            postgres("createdb", url, name)
            values["DATABASE_URL"] = url.set(database=name).render_as_string(hide_password=False)
        else:
            values["DATABASE_URL"] = "sqlite:///" + str(STATE / "pilot.sqlite")
        with os.fdopen(os.open(f, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "w") as out:
            for k, v in values.items():
                print(k + "=" + v, file=out)
    return {k: v for k, v in dotenv_values(f).items() if v}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", default="127.0.0.1")
    parser.add_argument("--network")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--recognize", action="store_true", help="启用已安装的本地 Vision 和 Whisper")
    args = parser.parse_args()
    net = policy(args.address, args.network)
    os.chdir(ROOT)
    if not shutil.which("caddy") or not (ROOT / "frontend/dist/index.html").is_file():
        raise SystemExit("请先安装 Caddy 并构建前端")
    if not 1024 <= args.port <= 65535:
        raise SystemExit("请指定非特权端口")
    with socket.socket() as sock:
        sock.bind((args.address, args.port))
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Start only the previously provisioned, local Unix-socket cluster, if needed.
    db_url = dotenv_values(ROOT / ".env").get("DATABASE_URL") or ""
    if (STATE / "pilot.env").exists():
        db_url = dotenv_values(STATE / "pilot.env").get("DATABASE_URL") or ""
    os.environ["DATABASE_URL"] = db_url
    local_postgres()
    common = {
        k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT") if k in os.environ
    }
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    env = dict(
        common,
        **initialize(),
        COOKIE_SECURE="true",
        TRUST_PROXY="true",
        PORT=port,
        STORAGE=str(STATE / "storage"),
        SCAN_HOST="",
        OCR_ENGINE="off",
        WHISPER_MODEL="",
        HLS_HEIGHTS="180,360,720,1080",
    )
    if args.recognize:
        from scripts.setup_recognition import LOCAL, MODEL, verify

        verify(MODEL)
        for path in (LOCAL / "vision", LOCAL / "venv/bin/python"):
            if not os.access(path, os.X_OK):
                raise SystemExit("请先执行本地识别环境自检")
        env.update(
            OCR_ENGINE="vision",
            VISION_BIN=str(LOCAL / "vision"),
            WHISPER_LANGUAGE="auto",
            WHISPER_MODEL=str(MODEL),
            WHISPER_PYTHON=str(LOCAL / "venv/bin/python"),
        )
    proxy = dict(
        common,
        XDG_DATA_HOME=str(STATE / "data"),
        XDG_CONFIG_HOME=str(STATE / "config"),
        PILOT_IP=args.address,
        PILOT_PORT=str(args.port),
        PILOT_NET=net,
        PILOT_BACKEND=port,
    )
    config = ["--config", "infrastructure/Caddyfile.pilot", "--adapter", "caddyfile"]
    subprocess.run(["caddy", "validate", *config], cwd=ROOT, env=proxy, check=True)
    for argv in [["alembic", "upgrade", "head"], ["backend.seed"]]:
        subprocess.run([sys.executable, "-m", *argv], cwd=ROOT, env=env, check=True)
    processes = []

    def stop(*args):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, stop)
    try:
        for module in ["scripts.serve", "workers.run"]:
            processes.append(subprocess.Popen([sys.executable, "-m", module], cwd=ROOT, env=env))
        local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(120):
            if any(p.poll() is not None for p in processes):
                raise RuntimeError("试用进程提前退出")
            try:
                local.open(f"http://127.0.0.1:{port}/api/health", timeout=1).close()
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("试用服务启动超时")
        processes.append(subprocess.Popen(["caddy", "run", *config], cwd=ROOT, env=proxy))
        print(f"试用地址 https://{args.address}:{args.port} 允许网段 {net}", flush=True)
        while all(p.poll() is None for p in processes):
            time.sleep(1)
        raise RuntimeError("试用服务有进程退出")
    except KeyboardInterrupt:
        pass
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=30)


if __name__ == "__main__":
    main()
