# 部署
Docker Compose 使用独立 db、init、api、worker、web。见 README。开发时安装 Python 3.12、Node 22、PostgreSQL 16、LibreOffice、FFmpeg、Poppler，项目根目录创建 .venv 并激活，pip install -r tests/requirements.txt，python scripts/configure.py，按需修改 .env 内 DATABASE_URL，alembic upgrade head。默认本地 SQLite 仅适合单人开发。Windows 可通过 Docker Desktop 或 WSL2 运行。
