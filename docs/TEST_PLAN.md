# 验收
使用随机测试凭据和独立测试库。常规回归用本地合成文件，公开课件复测用另行下载并核对来源的样本，原件和衍生物均不纳入版本库。禁止在业务库清表。每次运行 pytest、ruff check 及前端 npm run build。浏览器按桌面和手机宽度检查，恢复演练使用另一库和另一目录。详细放行标准沿用 PRODUCT_REQUIREMENTS.md 第十一节 1 至 15；实际结果单列在 PROGRESS.md。未记录通过的项目均未验证。
浏览器回归需先构建前端，再在根目录运行 python -m scripts.browser。默认使用本机 Chrome，SQLite 临时库自动创建与清理。

执行 python -m scripts.browser --postgres 进行完整验收。使用 PG_TEST_URL 或项目 .env 的 PostgreSQL 连接，必须指向独立测试实例并有建库权限。创建随机 ml_test_ 前缀的全新数据库，复核完成后保留测试库供诊断，临时卷自动释放。未指定 --postgres 时只跑临时 SQLite 与应用重启。测试命令和覆盖条目见 PROGRESS.md。

## 可复现检查
```sh
python -m pip check
ruff check
ruff format --check
pytest -q
cd frontend
npm run build
cd ..
python -m scripts.browser --postgres
```

数据库回归仅对测试环境操作。后端测试始终使用独立临时 SQLite 文件，浏览器集成指定 --postgres 后通过本机 PostgreSQL 工具新建两库，执行真实迁移、备份、恢复与跨进程复查。浏览器工具监听随机回环端口。本机需要 Chrome，CI 配置安装 Chromium。screenshots、日志和敏感环境配置均排除在版本库之外。

## 可选公开课件回归

真实文件放在忽略目录。复测前核对来源和摘要，保持测试库与业务库分离。按[文档](FIELD_DOCS.md)、[音视频](FIELD_AV.md)、[员工首页](FIELD_EMPLOYEE.md)、[阅读器与播放器](FIELD_READER.md)中的样本清单与命令执行。脚本不负责下载。文件和含课件的截图不得打入源码或演示包。
