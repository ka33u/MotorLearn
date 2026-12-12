# 验收
只用随机测试凭据、独立测试库和本地合成文件。禁止在业务库清表。每次运行 pytest、ruff check 及前端 npm run build。浏览器按桌面和手机宽度检查，恢复演练使用另一库和另一目录。详细放行标准沿用 PRODUCT_REQUIREMENTS.md 第十一节 1 至 15；实际结果单列在 PROGRESS.md。未记录通过的项目均未验证。
浏览器回归需先构建前端，再在根目录运行 python -m scripts.browser。默认使用本机 Chrome，测试临时库自动创建与清理。
