# 部署
Docker Compose 使用独立 db、init、api、worker、web。见 README。开发时安装 Python 3.12、Node 22、PostgreSQL 16、LibreOffice、FFmpeg、Poppler，项目根目录创建 .venv 并激活，pip install -r tests/requirements.txt，python scripts/configure.py，按需修改 .env 内 DATABASE_URL，alembic upgrade head。默认本地 SQLite 仅适合单人开发。Windows 可通过 Docker Desktop 或 WSL2 运行。
完成迁移后运行 python -m backend.seed，再到 frontend 执行 npm ci 与 npm run build。回根目录运行 python -m scripts.serve，访问 http://127.0.0.1:8079 。开发热更新可另开 npm run dev。
另一个终端激活环境并运行 python -m workers.run。本地无 FFmpeg 时测试依赖提供 imageio-ffmpeg。python -m samples.generate 在 .local/samples/ 创建非敏感样本。

## PostgreSQL 备份与恢复
1. 停止入口、API、Worker，保留数据库运行。确认没有写入者。配置 DATABASE_URL 和 STORAGE 指向要备份的 PostgreSQL 与本地卷路径，安装匹配的 PostgreSQL 客户端。仅可信运维账号执行。
2. 运行 python -m scripts.backup backup /安全目录/本次备份 。目录须尚不存在。会生成 database.dump、storage 与 SHA-256 清单。另存于加密离线介质，密钥与配置分开保管。
3. 用独立空库和未创建的卷目录重新设置环境变量。运行 python -m scripts.backup restore /安全目录/本次备份 。仅恢复可信备份。校验不符、目标目录存在或目标已有表会拒绝执行。恢复后清除旧会话。
4. 在隔离环境先执行 alembic check，启动同版本服务并登录，核对授权、进度、成绩与课件。保留旧环境作为回退点。容器场景需要将命名卷挂到有 PostgreSQL 客户端的维护环境，提供可访问 db 的内网连接，勿把数据库端口公开。

## 原生开发命令
从源码根目录执行。需要可用的 Python 3.12、Node 22 或更新兼容版本、soffice、pdftoppm、ffmpeg。Windows 激活命令为 .venv\Scripts\Activate.ps1，外部程序必须在 PATH。PostgreSQL 连接格式为 postgresql+psycopg://用户名:密码@主机:端口/库名，用户名和密码保存在私有配置文件内，特殊字符需 URL 编码。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r tests/requirements.txt
python scripts/configure.py
# 如使用 PostgreSQL，在继续前将 .env 中的 DATABASE_URL 改为新建的空库
cd frontend
npm ci
npm run build
cd ..
python -m scripts.launch
```

启动器执行迁移，首次写入角色与管理员，在前台启动本机 API、静态客户端与独立转换进程。Ctrl+C 停止后不清除数据。生产镜像只安装 backend/requirements.txt。前端代码变化后需重新构建，排查转换错误先确认本机依赖与 Worker 日志。

## 这台 Mac 的工作区
工作区已完成上述步骤，切勿再次初始化。根目录的「启动 MotorLearn.command」调用同一启动器。PostgreSQL 数据目录为 .local/pg，套接字在 /private/tmp/ml-pg-当前用户数字编号，端口标识为 55479，仅允许当前用户访问目录。启动器会在需要时重新启动此专用集群。停止 API 后可在本项目目录执行 pg_ctl -D .local/pg stop。文件卷在 .local/storage。验收脚本只在随机 ml_test_ 前缀的库内操作。它们只含合成数据，保留供诊断。

## 内网 HTTPS 与容器
Compose 的 init 执行迁移，成功后再启动服务。db、worker 与 api 均不映射宿主端口。web 仅在本机 8080 暴露。由企业网关持有企业证书并反向代理至该回环端口。也可在同一主机按 infrastructure/Caddyfile 配置 Caddy 内部 CA，设置 LMS_HOST 为已分配的内网域名，由企业 IT 在客户端信任对应 CA。切换 HTTPS 时在 .env 设 COOKIE_SECURE=true 并重建 api，严格限制可信代理，核验访问日志不会保存签名参数。不要直接暴露 8079。

上线前在目标目录执行 docker compose config --quiet、docker compose build 与 docker compose up -d，检查 docker compose ps、docker compose logs init api worker 和 /api/health。配置内网可达的 ClamAV 服务与匹配的流长度限制，在隔离环境实际检查拦截和超时失败路径。首次拉取依赖需要联网，离线部署须预先在构建机准备镜像与依赖。本轮已在 Colima 内的 Linux ARM64 容器验收，Windows 和其他部署环境仍需独立测试。

## 0.5 升级

先停写并完整备份业务库和文件，保留原镜像、配置及离线模型。先在独立库验证升级。使用部署对应的环境变量，原生进程先执行 `alembic upgrade head` 和 `alembic check`，再启动同版本 API、Worker 和网页。Compose 的 init 服务负责升级。核对 /api/health 中 revision 为 0002、/api/openapi.json 的版本为 0.5.0，并确认 Worker 有权连接同一数据库。禁止将试验脚本指向业务库。

0002 为历史技能补入通用分类。同名技能保留首条，其余以“历史分类 · 记录编号”分组，原名称与关联保持不变。旧技能缺少考核绑定的情况需要单独整理。停写期间可在临时库验证 `alembic downgrade 0001`。此命令移除复训记录、技能绑定及作废标记，0.5 业务写入后不能依靠降级还原这些信息。业务回退应恢复配套备份与旧版本，并单独核对升级后的增量。

## 本机入口

这次更新正在运行的 Docker 8080。原生和 HTTPS 入口使用独立数据库，本轮未启动也未迁移。首次切换新版前先各自备份，启动器将执行升级。

沿用 0.3 数据卷和目录名，数据库结构不变。新配置的 HLS_HEIGHTS 默认 180,360,720,1080，增加低带宽档会多占转码时间和存储空间。原生现有 .env 如明确指定档位仍按原值处理。历史课件不会重新转换。业务 API 和 Worker 均接受可选 SCAN_HOST，配置后请验证两端均可连接扫描服务。部署后端与前端需同步更新。

三个入口均仅绑定 127.0.0.1。课件、账号、会话和存储独立，修改一个实例的密码不会更新另外两个。新实例只初始化管理员，测试课程使用另外的临时库。请及时修改初始密码，配置文件只供本机管理员查看。

|用途|入口|启动器|本机配置|
|---|---|---|---|
|Docker 试用，Tesseract、Whisper|http://127.0.0.1:8080|启动 Docker 试用.command|.local/deploy03/docker.env|
|原生既有数据|http://127.0.0.1:8079|启动 MotorLearn.command|.env|
|独立 HTTPS 验证，Vision、Whisper|https://127.0.0.1:8443|启动 HTTPS 试用.command|.local/pilot03/pilot.env|

原生服务由启动器前台托管，使用 Ctrl+C 停止。HTTPS 入口使用自己的本地 CA，没有修改 macOS 信任库，浏览器可能提示不受信任。仅核对过指纹的测试客户端可使用根证书，勿跳过验证或分发私钥。可从项目根目录验证。

```sh
curl --noproxy '*' --cacert .local/pilot03/data/caddy/pki/authorities/local/root.crt https://127.0.0.1:8443/api/health
```

本机 Docker 由 Colima 专用配置 motorlearn 提供，4 核、6 GiB 内存，未挂载主机个人目录。下列命令只管理此次部署，避免在同目录里误用原生 .env。停止会保留数据卷。重启可使用启动器。

```sh
export DOCKER_CONFIG="$PWD/.local/docker-client"
export DOCKER_HOST="unix://$HOME/.colima/motorlearn/docker.sock"
export COMPOSE_PROJECT_NAME=motorlearn03
docker compose --env-file .local/deploy03/docker.env ps -a
docker compose --env-file .local/deploy03/docker.env stop
```

默认配置从 Docker Hub 拉取基础镜像。本次使用 `BASE_REGISTRY=public.ecr.aws/docker/library/`。本机 Colima 虚拟机首次启动存在无效的 resolv.conf 链接，已在该虚拟机内保留原链接并恢复其 DHCP 指定网关解析。Mac 网络配置未改变。构建会自动识别 infrastructure/wheelhouse 里的本地 wheel 包，目录存在时只使用该目录安装 Python 依赖。需按目标平台及 Python 3.12 准备完整依赖，使用 Whisper 时还需识别依赖。该本机缓存不包含在 Git 和交付包中。无此目录时从软件包索引安装。

新部署默认启用容器 OCR，语音功能按[识别说明](RECOGNITION.md)另行安装。本机使用命名卷 motorlearn03_models 的只读挂载，校验后写入模型，未把权重打入镜像。转换服务以 UID 10001 运行，只读根文件系统，临时目录使用 tmpfs，受 2 核和 2 GiB 内存限制。API、数据库和转换服务不映射宿主机端口。

## 独立验收和内网接入

对全新测试项目使用独立配置、项目名、回环端口和卷。先生成合成材料 `python -m samples.generate` 和 `python -m samples.step_slides`。待服务就绪后运行 `python -m scripts.compose_check --env-file .local/deploy03/check.env --port 8081 --samples .local/samples`。脚本会写入并审批合成课件，只能用于空测试库。该端口不作为常驻入口。

局域网验证需另行确认设备和访问范围。原生试用入口支持 `python -m scripts.https_pilot --address 本机私有IPv4 --network 授权网段CIDR --recognize`，仅可绑定指定本机地址，允许范围限包含该地址的私有 IPv4 子网，最大 /16。不指定时仅允许本机。还需提前落实终端信任、网络访问控制和可信材料范围。该入口不用于直接发布到公网。
