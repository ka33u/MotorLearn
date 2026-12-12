# 部署
Docker Compose 使用独立 db、init、api、worker、web。见 README。开发时安装 Python 3.12、Node 22、PostgreSQL 16、LibreOffice、FFmpeg、Poppler，项目根目录创建 .venv 并激活，pip install -r tests/requirements.txt，python scripts/configure.py，按需修改 .env 内 DATABASE_URL，alembic upgrade head。默认本地 SQLite 仅适合单人开发。Windows 可通过 Docker Desktop 或 WSL2 运行。
完成迁移后运行 python -m backend.seed，再到 frontend 执行 npm ci 与 npm run build。回根目录运行 python -m scripts.serve，访问 http://127.0.0.1:8079 。开发热更新可另开 npm run dev。
另一个终端激活环境并运行 python -m workers.run。本地无 FFmpeg 时测试依赖提供 imageio-ffmpeg。python -m samples.generate 在 .local/samples/ 创建非敏感样本。

## PostgreSQL 备份与恢复
1. 停止入口、API、Worker，保留数据库运行。确认没有写入者。配置 DATABASE_URL 和 STORAGE 指向要备份的 PostgreSQL 与本地卷路径，安装匹配的 PostgreSQL 客户端。仅可信运维账号执行。
2. 运行 python -m scripts.backup backup /安全目录/本次备份 。目录须尚不存在。会生成 database.dump、storage 与 SHA-256 清单。另存于加密离线介质，密钥与配置分开保管。
3. 用独立空库和未创建的卷目录重新设置环境变量。运行 python -m scripts.backup restore /安全目录/本次备份 。仅恢复可信备份。校验不符、目标目录存在或目标已有表会拒绝执行。恢复后清除旧会话。
4. 在隔离环境先执行 alembic check，启动同版本服务并登录，核对授权、进度、成绩与课件。保留旧环境作为回退点。容器场景需要将命名卷挂到有 PostgreSQL 客户端的维护环境，提供可访问 db 的内网连接，勿把数据库端口公开。
