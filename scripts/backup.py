"""Offline backup. Stop writers first. Restore requires a new database and absent storage."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


def postgres(tool, url, *args):
    parsed = make_url(url)
    env = os.environ.copy()
    for key, value in dict(
        PGHOST=parsed.host or parsed.query.get("host"),
        PGPORT=parsed.port or parsed.query.get("port"),
        PGUSER=parsed.username,
        PGPASSWORD=parsed.password,
        PGDATABASE=parsed.database,
    ).items():
        if value:
            env[key] = str(value)
    subprocess.run([tool, *args], env=env, check=True)


def manifest(path):
    result = {}
    for item in sorted(path.rglob("*")):
        if item.is_symlink():
            raise ValueError("禁止备份或恢复符号链接")
        if item.is_file() and item != path / "manifest.json":
            with item.open("rb") as f:
                result[str(item.relative_to(path))] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


def backup(url, store, path):
    if path.resolve().is_relative_to(store.resolve()):
        raise ValueError("备份不能位于资源卷内")
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    postgres(
        "pg_dump", url, "--format=custom", "--no-owner", "--no-acl", "--file", path / "database.dump"
    )
    shutil.copytree(store, path / "storage", symlinks=True)
    (path / "manifest.json").write_text(json.dumps(manifest(path), indent=2))


def restore(url, store, path):
    if store.exists() or inspect(create_engine(url)).get_table_names():
        raise ValueError("恢复仅允许使用空数据库和未创建的目录")
    if json.loads((path / "manifest.json").read_text()) != manifest(path):
        raise ValueError("备份校验失败")
    postgres(
        "pg_restore",
        url,
        "--no-owner",
        "--no-acl",
        "--single-transaction",
        "--exit-on-error",
        "--dbname",
        make_url(url).database,
        path / "database.dump",
    )
    shutil.copytree(path / "storage", store)
    with create_engine(url).begin() as conn:
        conn.execute(text("DELETE FROM sessions"))


if __name__ == "__main__":
    load_dotenv(Path(".env"))
    cli = argparse.ArgumentParser()
    cli.add_argument("action", choices=["backup", "restore"])
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    url = os.environ["DATABASE_URL"]
    if make_url(url).get_backend_name() != "postgresql":
        raise ValueError("仅支持 PostgreSQL")
    (backup if args.action == "backup" else restore)(url, Path(os.environ["STORAGE"]), args.directory)
