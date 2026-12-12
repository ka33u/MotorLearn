"""Run once from the project root. Do not print credentials to logs."""

import os
import secrets
import sys
from pathlib import Path

Path(".local").mkdir(exist_ok=True)
data = Path(".env.example").read_text(encoding="utf8")
for name in ("POSTGRES_PASSWORD", "BOOTSTRAP_PASSWORD", "SIGNING_KEY"):
    data = data.replace(name + "=\n", name + "=" + secrets.token_hex(24) + "\n")
if "--postgres" in sys.argv:
    data = data.replace(
        "sqlite:///.local/dev.db",
        "postgresql+psycopg:///motorlearn?host=/private/tmp/ml-pg-" + str(os.getuid()) + "&port=55479",
    )
with os.fdopen(
    os.open(".env", os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "w", encoding="utf8"
) as file:
    file.write(data)
