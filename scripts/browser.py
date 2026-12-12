import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp:
    env = dict(
        os.environ,
        DATABASE_URL="sqlite:///" + str(Path(tmp) / "test.db"),
        STORAGE=tmp,
        BOOTSTRAP_LOGIN="admin",
        BOOTSTRAP_PASSWORD=secrets.token_hex(18),
        SIGNING_KEY=secrets.token_hex(32),
        COOKIE_SECURE="false",
        PORT="8089",
        BASE_URL="http://127.0.0.1:8089",
    )
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
    subprocess.run([sys.executable, "-m", "backend.seed"], env=env, check=True)
    server = subprocess.Popen([sys.executable, "-m", "scripts.serve"], env=env)
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError("服务启动失败")
            try:
                urllib.request.urlopen(env["BASE_URL"] + "/api/health", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        subprocess.run(["npm", "test"], cwd="frontend", env=env, check=True)
    finally:
        server.terminate()
        server.wait()
