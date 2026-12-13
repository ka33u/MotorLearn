from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.db import engine

from . import auth, discovery, exams, excel, files, learning, org, paths, practice, skills, training

app = FastAPI(
    title="MotorLearn", version="0.5.0", openapi_url="/api/openapi.json", docs_url=None, redoc_url=None
)


@app.get("/api/health")
def health():
    with engine.connect() as conn:
        revision = conn.scalar(text("select version_num from alembic_version"))
    return {"ok": True, "revision": revision}


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("X-MotorLearn") != "1":
        return JSONResponse({"detail": "请求缺少校验标记"}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse({"detail": "记录重复或关联已更改，请刷新后重试"}, 409)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    error = exc.errors()[0]
    return JSONResponse({"detail": "请检查字段 " + ".".join(map(str, error["loc"][1:]))}, 422)


app.include_router(auth.router)
app.include_router(org.router)
app.include_router(paths.router)
app.include_router(files.router)
app.include_router(learning.router)
app.include_router(discovery.router)
app.include_router(exams.router)
app.include_router(training.router)
app.include_router(practice.router)
app.include_router(excel.router)
app.include_router(skills.router)
