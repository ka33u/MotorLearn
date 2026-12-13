# 数据与迁移
精确列、默认值和约束见 backend/models.py 与冻结迁移 0001、0002。时间为 Unix 秒，展示按客户端本地时区。主键内部整数，所有引用限制物理删除。变更先在临时 PostgreSQL 执行 alembic upgrade head、alembic check、downgrade 与再升级。上线前备份。不对有业务数据的库降到 base。

* departments 自引用，users 引用部门与岗位。user_roles、role_permissions 多对多。sessions 存令牌摘要。audit、reviews、messages、settings 分离。转岗修改现岗，停用保留历史。
* folders → assets → file_versions → jobs。uploads 记录分片偏移，原件以 SHA-256 寻址。版本序号和资源内摘要唯一，审批绑定具体版本。转换 queued → running → ready / failed，可重试。
* categories → courses → course_versions → chapters → units → file_versions。章节和单元序号在父级唯一，版本 draft → pending → published，可退回或下架。progress 在人员和单元上唯一，learning_events 在进度和幂等键上唯一，notes、course_feedback 以用户隔离。
* plans → tasks → enrollments 固化人和原部门。task_courses、task_exams 绑定多版课程、试卷。banks → questions，paper_items 关联 papers。attempts 以名单、试卷、次数唯一，active → grading / graded。answers 按答卷题目唯一。快照保留题干、答案、分值与通过线。
* practical_projects → practical_assignments → practical_submissions → practical_scores，learning_map 引用岗位。skill_requirements、skill_history 连接技能与岗位或人员，certificates 区分外部资质。knowledge 关联文件版本、课程、部门及外部受控引用。knowledge 仍为预留表。
* 外键、时间、状态、摘要与限流查询有索引。用户写入、评分、指派、审核与对应日志使用同一请求事务。卷写入与数据库无法跨介质原子提交，故先持久化内容后登记；未引用文件需离线对账后处理。

## 0002 技能认证

- skills 新增分类、试卷、实操项目、可选复训课程版本、配置者及有效天数。相同分类内标题唯一。迁移时遇到重名，首条归通用，其余保留编号和名称，分别进入按编号命名的历史分类。skill_requirements 的岗位和技能组合唯一。
- skill_history 保存每次通过或退回的主管、证据编号、理论和实操结果、现场观察与评语。退回写 0 级，不签发证书。certificates 保存外部标识、全局唯一编号、签发单位、有效期和作废记录。当前等级取同员工同技能的最新已发证记录，另行检查有效期及作废状态。
- renewals 的 certificate 与可空 enrollment 各自唯一。临期及到期时间标记与提醒、复训名单、审计同事务提交。降级将删除新增列及 renewals 表，必须先备份。详见[升级注意事项](DEPLOYMENT.md)。
