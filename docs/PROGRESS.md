# 测试与进度
## 0 · 2026-12-12
新建独立 Git 项目，锁定依赖并提取许可证。PostgreSQL 16.13 专用测试库、SQLite 执行 0001 升级、alembic check、回滚无错误。PostgreSQL 再升级成功。pytest 2 项通过，ruff 与 TS/Vite 构建通过。Compose 仅验证 YAML 与隔离配置字段。
## 1 · 2026-12-12
pytest 5 通过。已覆盖员工停用、下属部门范围、自定义角色、写请求标记和登录限流。首轮 SQLite 自引用表清理失败，改为每例新临时库后通过。ruff、前端构建通过。Chrome Playwright 1440×900 与 390×900 登录、切换端、进入组织页 2 项通过。测试客户端有 httpx 兼容性弃用提示。
