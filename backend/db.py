import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
root = Path(os.getenv("STORAGE", ".local/storage")).resolve()
root.mkdir(exist_ok=True, parents=True)
url = os.environ["DATABASE_URL"]
engine = create_engine(url, pool_pre_ping=True)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def sqlite(conn, record):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=15000")


Session = sessionmaker(engine, expire_on_commit=False)


def db():
    with Session.begin() as s:
        yield s


@event.listens_for(Session, "after_commit")
def committed(s):
    import contextlib

    for entry in s.info.pop("cleanup", []):
        with contextlib.suppress(OSError):
            entry.unlink()
