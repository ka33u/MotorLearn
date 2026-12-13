# HTTP 接口
同源 /api，运行时 /api/openapi.json 列出路径、请求模型与字段约束。JSON 使用 UTF-8，时间为 Unix 秒。写操作带 X-MotorLearn: 1 与会话 Cookie。401 重新登录，403 权限不足，404 无资源，409 状态冲突，422 参数错误，429 限流。客户端不应自动重试普通写请求。文件接口使用二进制流。
账号接口包括 POST /login、/logout、/password、/read，GET /me。管理员 GET /org、/audit，POST /departments、/positions、/roles、/users、/settings，PUT /users/{id}。org 权限能授予管理角色，等同受信任的系统管理员。
POST /uploads 传 filename、size、digest、可选 asset，按返回的 received 从 PUT /uploads/{id}?offset=… 续传，每块不超过 4 MiB。POST /uploads/{id}/finish 后轮询 GET /assets?q=…。POST /versions/{id}/approve 或 retry。GET /access/{id} 获取 15 分钟会话绑定地址前缀。
GET /courses 查询可管理版本，POST /categories、/courses 与 /courses/{id}/{submit|publish|reject|retire|archive} 编排发布。学员 GET /learning，POST /units/{id}/heartbeat 传 mode、position 与唯一 nonce，POST /units/{id}/notes 和 /feedback/{id}。

## 培训与考试
* POST /questions 维护题库，previous 指向旧版本。POST /papers 传 questions 数组，draw 为 0 时使用全部命题。GET /bank 返回本人题库与可用试卷。
* POST /tasks 传 title、kind、due、courses、papers、users、departments、positions 和 everyone，人员范围取并集。GET /tasks 查询本人培训和答卷摘要。POST /tasks/{id}/remind 站内催办未完成人员。
* POST /start/{enrollment}/{paper} 创建或恢复，GET /attempts/{id} 读取。POST /attempts/{id}/save 或 submit 传 values 映射，键是题号，值为字符串数组。switched 标记切屏。超时仅结算已保存的内容。提交后再次提交只读结果。
* GET /grading 查待阅非本人卷，POST /grading/{id} 传 points 映射，主观题每题 0 至 100。客观题完全匹配计 100，其他计 0。空白主观题 0 分。总分取各题算术平均保留两位小数。
* GET /report 可按 dept、position、person、start、end 筛选，时间按名单创建时间左闭右开，excel=true 返回工作簿。部门权限要求指派快照与当前部门均在下属范围。

## 批量导入
GET /excel/employees 下载员工模板，GET /excel/questions 下载题库模板，追加 ?export=true 导出本人题目。POST 同一路径，multipart/form-data 字段 file 上传 XLSX。整批在同一事务中，校验失败不返回密码或其他输入内容。可用 python -m scripts.openapi 刷新离线接口描述 docs/openapi.json。运行时地址为 /api/openapi.json。

## 课件预览与字幕

* 转换成功后，资源的 `info` 可含 `warnings`、`indexed_pages`、`encoding`、`frames` 和 `animated`。老版本可能缺少这些字段。仅当 `animated` 为真时通过签名地址读取 `motion.webp`，静态首帧仍为 `image.png`。访问返回的 `preview_size` 是 PDF 预览的字节数。
* `PUT /captions/{vid}?lang=en` 直接发送 UTF-8 WebVTT 文件，需带 Content-Length，最大 1 MiB。支持 en、zh-CN、zh-TW、ja、de。限视频所属讲师或审核员，状态须已转换且未通过审核。重复提交替换当前字幕轨。仅支持纯文本和可选数字序号，1 至 10000 段，每段最多 2000 字。返回 lang、label、count，写入版本元数据并审计。签名地址加 `captions.vtt` 读取，同视频鉴权。课件库可搜索字幕正文。

## 学习位置与阅读覆盖

`GET /learning` 中已有进度的单元，以及 `POST /units/{id}/heartbeat` 的成功或重复响应，均含 position、seconds、updated、done、percent。文档额外含 read_pages 和 next_unread，页码从 1 开始，全部读过后 next_unread 为空。音视频的 position 单位为秒，percent 按合并后的区间计算。跳转用 start 重新定位，不补计跳过的时长。重试需沿用原 nonce。

## 0.3 预览扩展

访问授权额外返回 watermark。审计中的「课件预览」记录版本和短码，不应把短码作为凭证。签名路径下，只有 info.adaptive 为真时才提供 master.m3u8。info.steps 按页码字符串列出可用分步图片数量，step-页码-序号.png 的页码从 1 开始，序号从 0 开始。
自动字幕的 info.captions.source 为 whisper。reviewed 为 false 时审批返回 409。审核员使用 POST /versions/{vid}/confirm-captions 确认已校对，或编辑并以人工字幕替换。审批后不可替换。

## 实操带教

`GET /practice` 返回当前用户可查看的任务、项目与历史。拥有 assign 的人员可查在职人员和可指派模板，拥有 assign 和 report 的人员可查看所有实操记录。仅有部门报表权限的人员可按原范围查看摘要。
`POST /practice/projects` 创建模板，`POST /practice/assign` 指派任务。以实操任务 ID 调用 `POST /practice/{id}/submit`、`/mentor`、`/grade`。导师及考评员必须传本轮 submission ID。错误角色返回 403，状态已改变返回 409，参数错误返回 422。任务和报表行的 practice 为 null 或包含 id、status、score、veto 的对象。字段约束详见 openapi.json。

## 0.4 学习与实操

- GET /learning 增加 week 七日学习秒数，笔记可有 at。GET /learning/search?q=… 在获准课件中检索，at 表示文档页码、媒体秒数或空。GET /learning/{edition}/cover 仅返回已指派的视频或文档封面。
- POST /units/{unit_id}/bookmarks 提交 at、可选 body，按用户与单元保存。DELETE /notes/{nid} 只允许删除本人笔记。GET /assets 增加排队中的 ahead、waiting 和处理尝试次数 attempts、更新时间 updated。
- GET /paths 查询本人的岗位阶段。GET /paths/setup?position=… 查询配置及候选。POST /paths 以 position、level、title、goal、days、courses 和可选 paper 顺序发布。POST /paths/{enrollment}/reopen 为符合条件的员工开放一次岗位补考或延期，需指派权限，操作范围受任务所有者或全局报表权限控制。
- POST /practice/{id}/submit-files 接受 multipart 表单。GET /practice/{id}/evidence/{submission}/{index} 按任务、轮次和序号鉴权，详见 [实操](PRACTICE.md)。完整字段见 [OpenAPI](openapi.json)。

## 0.5 技能与证书

接口统一位于 /api/skills，需要登录，修改请求仍须 X-MotorLearn 校验。请求结构见 [OpenAPI](openapi.json)，权限见[角色说明](SKILLS_05.md)。

|方法与路径|用途|
|---|---|
|GET /mine|本人当前岗位要求、实际等级、差距、证书、评定记录与证据状态|
|GET /manage|当前权限范围内的在职人员矩阵、岗位要求、储备、内外部证书和管理选项|
|GET /people/{uid}|授权员工的技能和证书明细。checks 提供当前可用考试、实操及最后一条签核或退回记录编号|
|POST /catalog|新增分类下的技能，绑定等级名称列表、试卷、项目、有效天数、可选复训课程版本|
|POST /requirements|按岗位与技能更新目标等级。0 表示移除要求|
|POST /decide|提交 user、skill、level、approve、observation、comment、attempt、submission、previous。服务端复核范围、证据、成绩、时序与重复提交。previous 初次为 0，冲突时重新获取明细|
|POST /external|登记员工外部资质 title、issuer、serial 和未来到期时间 expires|
|POST /certificates/{cid}/revoke|按证书编号对应的内部 id 作废，reason 必填|
|POST /sweep|立即检查证书到期，返回本次临期提醒、到期提醒和复训指派数|

技能认证复用 POST /api/paths/{enrollment}/reopen 对未通过且已逾期或用尽次数的复训任务开放补考。新的签核不能使用同一试卷的其他指派替代已下发的复训名单。
