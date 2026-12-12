"""Single local origin for a built client and API. Development use only."""

import os
from pathlib import Path

import uvicorn
from fastapi import HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.main import app

dist = Path("frontend/dist")
app.mount("/assets", GZipMiddleware(StaticFiles(directory=dist / "assets"), minimum_size=1024))


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    return FileResponse(dist / "index.html")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8079")), access_log=False)
