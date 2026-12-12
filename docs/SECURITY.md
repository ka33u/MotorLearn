# 安全与上线门槛
本地试用仅限合成或可信资料。生产入口必须启用 HTTPS、限制请求体和登录频率，隔离网络、开启恶意文件扫描、备份加密并定期恢复演练。不得把 .env、日志、数据库、业务文件或原始密钥放进 Git。审查参考 [OWASP 文件上传](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) 与 [密码存储](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)。离职停用，不级联清除档案。
未设置 SCAN_HOST 时只执行格式、结构与基础特征检查，不能代替防病毒。配置内网 ClamAV clamd 的主机后走 3310 INSTREAM，异常则转换失败。原件和 HLS 均验证 Cookie、会话绑定签名与实时授权。转换器容器无公网路由，仍能访问内部数据库网络与共享卷，生产需进一步逐任务隔离、限制临时盘并验证扫描服务。严禁将本地开发进程用于不受信任上传。
