# MotorLearn · 企业学习培训中心

面向制造型企业的私有化培训平台。首个试运行版本已在本机 PostgreSQL 上验证上传、转换、课程审批、按人指派、断点学习、在线考试、导出与恢复。请先看 [验收记录](docs/PROGRESS.md) 和 [尚未验证的部分](docs/KNOWN_ISSUES.md)。仅在受控环境使用可信资料。

## 0.2 课件与员工体验

使用公开课件开展多轮验证，覆盖 Office/PDF 转换和索引、音视频转码、字幕定位、阅读进度、跨会话续学和手机布局。测试资料单独存放，未加入试用库。

[阅读器和播放器实测](docs/FIELD_READER.md) · [员工首页与检索](docs/FIELD_EMPLOYEE.md) · [文档转换记录](docs/FIELD_DOCS.md) · [音视频验证数据](docs/FIELD_AV.md)


## 这台 Mac
已经初始化的工作目录可直接访问 http://127.0.0.1:8079 。服务停止后双击「启动 MotorLearn.command」。账号 admin，首次口令见本机 .env 的 BOOTSTRAP_PASSWORD。首次进入请从头像菜单改密。左侧下方切换至管理端。

## 新环境
空目录部署需要解压源码、安装 Docker 与 Compose，并进入含 docker-compose.yml 的目录。配置工具只会新建文件，不会替换现有 .env。以下 Compose 流程已配置，尚未在本机实跑。

```sh
python3 scripts/configure.py
docker compose config --quiet
docker compose up --build -d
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
