"""Local development launcher for the API, built UI and independent converter."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv


def local_postgres():
    cluster = Path(".local/pg")
    if not (cluster / "PG_VERSION").is_file() or sys.platform != "darwin":
        return
    socket = Path("/private/tmp") / f"ml-pg-{os.getuid()}"
    if f"host={socket}&port=55479" not in os.environ.get("DATABASE_URL", ""):
        return
    socket.mkdir(mode=0o700, exist_ok=True)
    if socket.is_symlink() or socket.stat().st_uid != os.getuid() or socket.stat().st_mode & 0o077:
        raise RuntimeError("PostgreSQL 套接字目录不是用户私有目录")
    if subprocess.run(["pg_ctl", "-D", cluster, "status"], stdout=subprocess.DEVNULL).returncode:
        subprocess.run(
            [
                "pg_ctl",
                "-D",
                cluster,
                "-l",
                ".local/pg.log",
                "-o",
                f"-p 55479 -k {socket} -h ''",
                "start",
            ],
            check=True,
        )


def launch():
    load_dotenv(".env")
    local_postgres()
    for args in [["alembic", "upgrade", "head"], ["backend.seed"]]:
        subprocess.run([sys.executable, "-m", *args], check=True)
    processes = []

    def terminate(*args):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, terminate)
    try:
        for name in ["scripts.serve", "workers.run"]:
            processes.append(subprocess.Popen([sys.executable, "-m", name]))
        while all(p.poll() is None for p in processes):
            time.sleep(1)
        raise RuntimeError("服务中断，检查端口占用及运行日志")
    except KeyboardInterrupt:
        pass
    finally:
        for p in processes:
            if p.poll() is None:
                p.terminate()
                p.wait()


if __name__ == "__main__":
    launch()
