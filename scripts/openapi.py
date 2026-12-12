import json
from pathlib import Path

from backend.main import app

Path("docs/openapi.json").write_text(
    json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf8"
)
