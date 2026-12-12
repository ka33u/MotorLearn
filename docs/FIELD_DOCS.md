# 公开课件实测记录

2026-12-12 在临时 SQLite 库和独立存储中验证。三份测试输入来自 MIT OpenCourseWare，两份为同一讲的不同格式。仅用于本地兼容性验证。库中不分发原件、预览、截图或提取的正文。企业使用其他机构课件前需核对[来源使用条款](https://ocw.mit.edu/pages/privacy-and-terms-of-use/)。

| 公开下载页 | 本地样本名 | 原件字节 | 预览页数 | 含索引文字页数 | 跨行检索词 |
| --- | --- | ---: | ---: | ---: | --- |
| [1.206J 第 4 讲，旧版 PPT](https://ocw.mit.edu/courses/1-206j-airline-schedule-planning-spring-2003/resources/lec4_mcfs_linear_and_integer_2003/) | `doc-mit-linear.ppt` | 459264 | 61 | 61 | `Multi-commodity Flows` |
| [6.007 第 9 讲，PDF](https://ocw.mit.edu/courses/6-007-electromagnetic-energy-from-motors-to-lasers-spring-2011/resources/mit6_007s11_lec09/) | `doc-mit-magnetic.pdf` | 2748884 | 25 | 25 | `produces an emf` |
| [6.007 第 9 讲，PPTX](https://ocw.mit.edu/courses/6-007-electromagnetic-energy-from-motors-to-lasers-spring-2011/resources/mit6_007s11_lec09-1/) | `doc-mit-magnetic.pptx` | 3341120 | 25 | 25 | `produces an emf` |

## 分轮结果

1. **原版基线**。三份文件都能生成预览，但表内三个查询均无法匹配原索引。PDF 的索引中还有 15 个非空白控制字符。转换函数没有上报中间进度，PPTX 也没有动态内容提示。
2. **转换器复测**。按页清洗索引后，三个查询均能匹配，PDF 的 15 个控制字符已清除。三次转换都依次报告 10%、20%、55%、80%、95%，成功入库后由队列写入 100%。每份文件首、中、末页按长边 620 像素渲染，共 9 张，与同环境下原版逐像素比对无差异。另抽看公式页、示意图和末页。两种格式的布局有差异，未要求 PPTX 与发布方 PDF 逐像素一致。
3. **上传与检索回归**。从分片上传进入实际队列，逐个调用 `/api/assets?q=…`，每个查询在独立测试库中均命中对应文件。校验状态、可检索页数、动态内容提示、授权封面和 PDF 访问。文档常规测试 13 项、真实样本 3 项、既有文件测试 4 项，合计 20 项通过。
4. **隔离与缓存复测**。为每次任务创建独立工作目录后，发现 PDF 封面会反复构建约 35 MiB 的字体缓存。在同一份 PDF 上，独立缓存首次生成封面耗时 7.07 秒，允许 Poppler 复用字体缓存后耗时 0.86 秒。该数值仅为本机单次对比。调整后上述 20 项再次通过，耗时 22.12 秒，另有 1 条 Starlette 测试客户端依赖弃用提醒。

## 处理范围

- PPTX 的 25 页都含时间轴容器，只有 7 页含动画指令。转换器检查幻灯片中的实际效果或音视频标记，遇到旧 PPT 或幻灯片 XML 总量超过 16 MiB 时给出通用静态预览提示。此检查无法识别每一种外链媒体。预览不播放动画。
- 预览上限为 3000 页。索引检查前 100 页，单页最多 1 万字符，全文共 30 万字符。中日韩文字间的换行会合并，英文跨行保留合理词间距与显式连字符。扫描件无文字层时提示先识别文字。复杂公式、分栏和字体编码仍可能影响文本顺序与检索准确度。
- Office 转换、PDF 解析和封面生成各自限时 180、90、60 秒。解析在独立 Python 进程中进行，Linux 上另设最高 1.5 GiB 虚拟地址空间与 80 秒 CPU 时间软限制。超时后，在 POSIX 系统上终止本次转换进程组。使用临时目录和独立 Office 配置，所有步骤成功后才发布文件。原始文档不修改。已有索引需重新转换后才能应用新规则。

## 部署核对

本机没有 Docker 或 Podman，以下为配置核对。项目的 worker 镜像包含转换模块和固定版本的 pypdf，安装了 LibreOffice 和 [Poppler 命令行工具](https://packages.debian.org/bookworm/amd64/poppler-utils/filelist)。当前 Compose 配额为 2 CPU、2 GiB 内存、128 个进程。保持只读根文件系统，临时文档与 Office 配置写入可写的数据卷，避免使用 1 GiB 的内存盘存放大文件。按 [LibreOffice 线程池配置](https://raw.githubusercontent.com/LibreOffice/core/libreoffice-7-4/comphelper/source/misc/threadpool.cxx)设置 `MAX_CONCURRENCY=2`。

macOS 上连续转换三份样本时，子进程最大常驻内存约 288 MiB。该读数只反映单个子进程的峰值。Linux 容器总内存、CPU 限制与超大文档压力仍需在部署环境复测。

## 复现

常规测试使用合成输入。复测公开课件时，从上表下载对应文件并按样本名放入已忽略的 `.local/field/materials/`。可选用例在分片上传前校验各文件的 SHA-256。测试不会自行联网。实测环境为 Python 3.12.16、pypdf 7.3.1、LibreOfficeDev 26.8.0.0.alpha0 和 Poppler 26.11.0。

```sh
.venv/bin/pytest -q tests/test_documents.py
MOTORLEARN_DOC_FIXTURES=.local/field/materials .venv/bin/pytest -q tests/test_documents.py tests/test_files.py
```
