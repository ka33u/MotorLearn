# 安全与上线门槛
本地试用仅限合成或可信资料。生产入口必须启用 HTTPS、限制请求体和登录频率，隔离网络、开启恶意文件扫描、备份加密并定期恢复演练。不得把 .env、日志、数据库、业务文件或原始密钥放进 Git。审查参考 [OWASP 文件上传](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) 与 [密码存储](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)。离职停用，不级联清除档案。
