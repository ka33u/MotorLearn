# 测试与进度
## 0 · 2026-12-12
新建独立 Git 项目，锁定依赖并提取许可证。PostgreSQL 16.13 专用测试库、SQLite 执行 0001 升级、alembic check、回滚无错误。PostgreSQL 再升级成功。pytest 2 项通过，ruff 与 TS/Vite 构建通过。Compose 仅验证 YAML 与隔离配置字段。
## 1 · 2026-12-12
pytest 5 通过。已覆盖员工停用、下属部门范围、自定义角色、写请求标记和登录限流。首轮 SQLite 自引用表清理失败，改为每例新临时库后通过。ruff、前端构建通过。Chrome Playwright 1440×900 与 390×900 登录、切换端、进入组织页 2 项通过。测试客户端有 httpx 兼容性弃用提示。
## 2 · 2026-12-12
累计 pytest 9 项通过，ruff、TS/Vite 通过。合成 PPTX 两页、DOCX、XLSX、PDF 各一页，校验 PDF 文件头、页数和 JPEG 封面。MKV、MOV、MP4 经 FFmpeg 转为 180P 并解码 HLS，未放大，输入音轨均为 1。首测把输出流计入音轨，修正后复测通过。另处理 WAV、PNG、TXT。验证断点、错偏移、摘要不匹配、伪 PDF、路径穿越 ZIP、失败重试、跨账号访问。未验证所有旧格式与复杂排版。HLS.js 按需加载包超过 Vite 500 kB 提示值。
## 3 · 2026-12-12
pytest tests/test_learning.py 2 项通过。用真实文本课件验证草稿、提审、讲师越权拒绝、管理员发布、测试名单关联、学习幂等、重新登录读取进度、旧地址失效、下架与观看区间合并。ruff 与前端生产构建通过。此阶段名单由测试夹具建立，正式指派在阶段 4。
