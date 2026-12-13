"""Run employee navigation testing in a temporary SQLite instance, using local public course downloads."""

import argparse
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials", type=Path, default=BASE / ".local/field/materials")
    parser.add_argument("--client", type=Path, default=BASE / "frontend/dist")
    parser.add_argument("--server", type=Path, default=BASE)
    parser.add_argument("--screens", type=Path)
    suites = parser.add_mutually_exclusive_group()
    for name in ("reader", "slides", "recognition", "practice", "journey", "skills"):
        suites.add_argument(
            "--" + name, dest="suite", action="store_const", const=name, help=f"运行 {name}.mjs"
        )
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    suite = args.suite or "employee"
    args.screens = args.screens or BASE / ".local/field" / suite
    assert (args.client / "index.html").is_file()
    args.screens.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "frontend").mkdir()
        (root / "frontend/dist").symlink_to(args.client.resolve(), target_is_directory=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        env = dict(
            os.environ,
            DATABASE_URL="sqlite:///" + str(root / "test.db"),
            STORAGE=str(root / "files"),
            BOOTSTRAP_LOGIN="admin",
            BOOTSTRAP_PASSWORD=secrets.token_hex(18),
            SIGNING_KEY=secrets.token_hex(32),
            COOKIE_SECURE="false",
            PORT=port,
            BASE_URL="http://127.0.0.1:" + port,
            SAMPLES=str(args.materials.resolve()),
            SCREEN_DIR=str(args.screens.resolve()),
            BASELINE=str(int(args.baseline)),
            SCAN_HOST="",
            HLS_HEIGHTS="360,480" if suite == "reader" else "360",
            OCR_ENGINE=os.environ.get("OCR_ENGINE", "off") if suite == "recognition" else "off",
            WHISPER_MODEL=os.environ.get("WHISPER_MODEL", "") if suite == "recognition" else "",
            PYTHONPATH=str(args.server.resolve()),
        )
        for cmd in [["alembic", "upgrade", "head"], ["backend.seed"]]:
            subprocess.run([sys.executable, "-m", *cmd], cwd=args.server, env=env, check=True)
        server = subprocess.Popen([sys.executable, "-m", "scripts.serve"], cwd=tmp, env=env)
        worker = subprocess.Popen([sys.executable, "-m", "workers.run"], cwd=tmp, env=env)
        try:
            for _ in range(150):
                if server.poll() is not None or worker.poll() is not None:
                    raise RuntimeError("临时服务已退出")
                try:
                    urllib.request.urlopen(env["BASE_URL"] + "/api/health", timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("临时服务未启动")
            subprocess.run(
                ["node", str(BASE / "frontend/field" / f"{suite}.mjs")],
                cwd=tmp,
                env=env,
                check=True,
                timeout=300,
            )
        finally:
            for p in (worker, server):
                if p.poll() is None:
                    p.terminate()
                    p.wait()


if __name__ == "__main__":
    main()
