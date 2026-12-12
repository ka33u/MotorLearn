import os
from pathlib import Path

from anyio import CapacityLimiter
from anyio.lowlevel import RunVar
from dotenv import load_dotenv
from fastapi.concurrency import contextmanager_in_threadpool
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


# The default QueuePool has five connections and ten overflow slots. Await
# admission before dispatching sync dependencies, leaving capacity for probes.
# Otherwise waiting checkouts can occupy all threads needed by active requests.
_admission: RunVar[CapacityLimiter] = RunVar("motorlearn-db-admission")


async def db():
    limiter = _admission.get(None)
    if limiter is None:
        limiter = CapacityLimiter(12)
        _admission.set(limiter)
    async with limiter, contextmanager_in_threadpool(Session.begin()) as s:
        yield s


@event.listens_for(Session, "after_commit")
def committed(s):
    import contextlib

    for entry in s.info.pop("cleanup", []):
        with contextlib.suppress(OSError):
            entry.unlink()
