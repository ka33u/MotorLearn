# MotorLearn · 企业学习培训中心

面向制造型企业的私有化培训平台。首个试运行版本已在本机 PostgreSQL 上验证上传、转换、课程审批、按人指派、断点学习、在线考试、导出与恢复。请先看 [验收记录](docs/PROGRESS.md) 和 [尚未验证的部分](docs/KNOWN_ISSUES.md)。仅在受控环境使用可信资料。

## 0.5 技能矩阵与认证

[打开本机技能管理](http://127.0.0.1:8080/skills) · [员工技能与证书](http://127.0.0.1:8080/profile?tab=skills) · [首次认证操作手册](docs/SKILLS_05.md) · [到期复训](docs/RENEWALS.md)

按岗位设置等级要求，核对部门技能缺口与人员储备。理论和实操合格后，主管依据工作观察与评价签核内部技能等级。员工可查看、打印电子证书。外部资质单独登记。0.4 升级前须备份数据库及文件，使用迁移 0002，见[部署说明](docs/DEPLOYMENT.md)。

## 0.4 岗位地图、课件检索与实操附件

推荐本机 Docker 入口 http://127.0.0.1:8080 。管理员从「岗位地图」按岗位添加课程阶段。员工可以从课件正文跳到具体页，也能从字幕跳到视频时间点，保存个人书签。实操每轮可附照片、PDF 或短视频。新建地图目前仅可追加阶段，请用试点岗位验证。

[试用步骤和管理规则](docs/LEARNING_04.md) · [实操附件](docs/PRACTICE.md) · [千人模拟与限制](docs/LOAD_04.md) · [三个本机入口](docs/DEPLOYMENT.md)

## 0.3 实操带教和离线课件处理

新增[实操带教](docs/PRACTICE.md)、[幻灯片分步](docs/DYNAMIC_SLIDES.md)、[本机 OCR 和字幕草稿](docs/RECOGNITION.md)、自适应视频和预览审计。参阅[并发与弱网验证](docs/LOAD_STUDY.md)。该版本实操收集文字现场记录，导师放行后由指定考评员逐项评分，返工后保留所有轮次。

本次配置好的 Mac 可以打开 [Docker 试用](http://127.0.0.1:8080/practice)。初始账号为 admin，初始密码仅在本机 `.local/deploy03/docker.env` 的 BOOTSTRAP_PASSWORD。先改密，再从「实操带教」新建评分模板。停止后双击「启动 Docker 试用.command」。原生 8079 与 HTTPS 8443 是独立实例，账号不通用，详见[部署与恢复](docs/DEPLOYMENT.md)。

## 0.2 课件与员工体验

使用公开课件开展多轮验证，覆盖 Office/PDF 转换和索引、音视频转码、字幕定位、阅读进度、跨会话续学和手机布局。测试资料单独存放，未加入试用库。

[阅读器和播放器实测](docs/FIELD_READER.md) · [员工首页与检索](docs/FIELD_EMPLOYEE.md) · [文档转换记录](docs/FIELD_DOCS.md) · [音视频验证数据](docs/FIELD_AV.md)


## 这台 Mac
Docker 试用请访问 http://127.0.0.1:8080 。原生模式启动后单独访问 http://127.0.0.1:8079 。服务停止后双击「启动 MotorLearn.command」。账号 admin，首次口令见本机 .env 的 BOOTSTRAP_PASSWORD。首次进入请从头像菜单改密。左侧下方切换至管理端。

## 新环境
空目录部署需要解压源码、安装 Docker 与 Compose，并进入含 docker-compose.yml 的目录。配置工具只会新建文件，不会替换现有 .env。本机已在专用 Linux ARM64 虚拟机验证 Compose 部署。首次构建需能访问基础镜像和依赖源。

```sh
python3 scripts/configure.py
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 150
docker compose ps
```

访问 http://127.0.0.1:8080 。本地原生模式与 Compose 使用各自的数据库与文件卷。不要把 .env 发送给他人。生产入场前应完成 HTTPS、病毒扫描、转换隔离、授权名单和备份恢复验收。

## 首次操作
1. 管理员建部门、岗位、讲师、员工和部门负责人。Excel 导入默认授予普通员工权限。
2. 讲师上传课件。管理员预览并审核文件。讲师按章节编排后提交课程，管理员审核发布。
3. 在题库中录入题目并创建试卷。培训管理中下发课程、试卷、人员和截止时间。
4. 员工从学习端完成单元、参加考试。主观题由阅卷人员评分，部门负责人和管理员从培训管理查看并导出结果。

## 项目资料
[使用手册](docs/USER_GUIDE.md) · [部署和备份](docs/DEPLOYMENT.md) · [需求原文](docs/PRODUCT_REQUIREMENTS.md) · [路线图](docs/ROADMAP.md) · [架构](docs/ARCHITECTURE.md) · [数据库](docs/DATABASE.md) · [接口](docs/API.md) · [OpenAPI](docs/openapi.json) · [统计口径](docs/METRICS.md) · [测试计划](docs/TEST_PLAN.md) · [安全](docs/SECURITY.md) · [许可证](docs/LICENSES.md)
