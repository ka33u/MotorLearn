# HTTP 接口
同源 /api，运行时 /api/openapi.json 列出路径、请求模型与字段约束。JSON 使用 UTF-8，时间为 Unix 秒。写操作带 X-MotorLearn: 1 与会话 Cookie。401 重新登录，403 权限不足，404 无资源，409 状态冲突，422 参数错误，429 限流。客户端不应自动重试普通写请求。文件接口使用二进制流。
账号接口包括 POST /login、/logout、/password、/read，GET /me。管理员 GET /org、/audit，POST /departments、/positions、/roles、/users、/settings，PUT /users/{id}。org 权限能授予管理角色，等同受信任的系统管理员。
POST /uploads 传 filename、size、digest、可选 asset，按返回的 received 从 PUT /uploads/{id}?offset=… 续传，每块不超过 4 MiB。POST /uploads/{id}/finish 后轮询 GET /assets?q=…。POST /versions/{id}/approve 或 retry。GET /access/{id} 获取 15 分钟会话绑定地址前缀。
GET /courses 查询可管理版本，POST /categories、/courses 与 /courses/{id}/{submit|publish|reject|retire|archive} 编排发布。学员 GET /learning，POST /units/{id}/heartbeat 传 mode、position 与唯一 nonce，POST /units/{id}/notes 和 /feedback/{id}。
