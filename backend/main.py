from fastapi import FastAPI
from sqlalchemy import text

from backend.db import engine

app = FastAPI(
    title="MotorLearn", version="0.1.0", openapi_url="/api/openapi.json", docs_url=None, redoc_url=None
)


@app.get("/api/health")
def health():
    with engine.connect() as conn:
        revision = conn.scalar(text("select version_num from alembic_version"))
    return {"ok": True, "revision": revision}
