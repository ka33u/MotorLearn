# MotorLearn · 企业学习培训中心

制造企业内训平台。当前交付范围及验证证据见 [进度](docs/PROGRESS.md) 和 [限制](docs/KNOWN_ISSUES.md)。仅供受控试用，正式数据入场前须完成安全与恢复演练。

在空项目配置上执行以下命令。首次账号 admin，随机口令保存在本机 .env 的 BOOTSTRAP_PASSWORD。不要上传该文件。

```sh
python3 scripts/configure.py
docker compose up --build -d
```

访问 http://127.0.0.1:8080 。详见 [部署](docs/DEPLOYMENT.md) · [使用](docs/USER_GUIDE.md) · [接口](docs/API.md) · [测试](docs/TEST_PLAN.md) · [路线图](docs/ROADMAP.md)。
