# 架构与决策
浏览器 → Nginx 同源静态前端与 /api → FastAPI 模块化单体 → PostgreSQL 16。API 与 Worker 共享持久卷。Worker 轮询数据库，短事务领取并释放锁，独立运行 Office 和 FFmpeg，成功后登记可读衍生物。前端仅通过签名路由读取，卷无公开映射。网关仅绑定回环端口。

* ADR 01 选 Python 3.12、SQLAlchemy 2、Pydantic 与 Alembic。正式与集成环境使用 PostgreSQL。SQLite 供单进程开发及快速回归，不能代替生产并发语义。
* ADR 02 任务和课件在一次数据库事务中登记，采用 PostgreSQL 行锁领取。试运行只有单机持久卷，减少 Redis、Celery、S3 的部署与双写恢复成本。扩容后再按摘要迁移对象，比较 S3 服务许可、生命周期与恢复成本后决定供应商。转换只使用独立 Worker。
* ADR 03 React、TypeScript、Vite、React Router、TanStack Query、PDF.js、HLS.js。采用本地 CSS 变量、原生表单和轻量统计图，降低组件与主题依赖，暂缓 Tailwind、shadcn、ECharts。
* ADR 04 初期无云服务。AI 接口设计为 provider、受控资料引用、操作者、授权范围及待审稿输出，禁用为默认。统一身份在认证边界映射至内部不可变 user.id。业务表不直接使用第三方账号。
