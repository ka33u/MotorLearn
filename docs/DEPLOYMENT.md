# 部署
Docker Compose 使用独立 db、init、api、worker、web。见 README。开发时安装 Python 3.12、Node 22、PostgreSQL 16、LibreOffice、FFmpeg、Poppler，项目根目录创建 .venv 并激活，pip install -r tests/requirements.txt，python scripts/configure.py，按需修改 .env 内 DATABASE_URL，alembic upgrade head。默认本地 SQLite 仅适合单人开发。Windows 可通过 Docker Desktop 或 WSL2 运行。
完成迁移后运行 python -m backend.seed，再到 frontend 执行 npm ci 与 npm run build。回根目录运行 python -m scripts.serve，访问 http://127.0.0.1:8079 。开发热更新可另开 npm run dev。
另一个终端激活环境并运行 python -m workers.run。本地无 FFmpeg 时测试依赖提供 imageio-ffmpeg。python -m samples.generate 在 .local/samples/ 创建非敏感样本。
