# 本地文字识别与视频字幕

讲师上传一份新的课件版本，Worker 先生成可供预览的文件，再按部署配置补充全文检索或字幕。原生 Worker 默认关闭两项识别。项目的 Compose 配置默认启用 Tesseract，Whisper 需另行开启。旧课件不自动重建。试验时用独立的临时库，避免将公开测试内容或字幕写入企业资料库。

## 讲师和审核员操作

* 扫描 PDF、Office 预览里没有可提取正文的页面和图片首帧可参与识别。转换完成后在课件资源库搜索图片中的文字。识别文字只增加搜索索引，原预览保持不变。手写体、工程符号和低清晰度图片应核对原件。
* 视频含音轨且时长不超过 30 分钟时，可生成一条 WebVTT 字幕草稿。审核员在预览中核对时间和内容，点击“确认已校对字幕”后方可批准带有自动草稿的视频。需修订时，管理员或所属讲师可在“编辑字幕”中直接修改文字和时间码，也可用“替换字幕”上传 WebVTT。保存后按人工字幕处理，视频仍需审核，通过后字幕锁定。
* 请重点检查专业名词、型号和数字。支持普通话、英文、日文、德文，自动判断依据开头最多 30 秒音频。片头音乐和多语种混讲可能引起误判。
* 识别引擎缺失、超时或模型未能加载时保留已完成的预览，资源库显示提示。未识别到语音或视频过长时，可以上传人工字幕。纯音频暂不生成字幕。识别不能代替技术审核。

## 在已有 macOS 开发环境启用

需 Python 3.12、项目依赖、FFmpeg、Poppler 和可用的 Swift 编译器。下列命令在 MotorLearn 根目录运行。按需选择其中一项或两项。下载模型是明确的安装操作，Worker 平时只读取本地文件。

```sh
.venv/bin/python -m scripts.setup_recognition --vision
.venv/bin/python -m scripts.setup_recognition --whisper --download-model
.venv/bin/python -m scripts.setup_recognition --vision --whisper --check
```

若已准备离线权重，用 `--whisper --model-file /路径/ggml-base-q5_1.bin` 代替第二行。依赖安装从 PyPI 获取锁定版本；完全离线安装需先准备适配平台和 Python 版本的 wheel 目录，并设置 `PIP_NO_INDEX=1` 与 `PIP_FIND_LINKS`。安装助手只使用 `.local/recognition/` 下的独立虚拟环境、缓存和模型，不修改业务配置。`--check` 校验目标模型摘要、Python 引擎导入和 Vision 可执行文件，识别质量需要下文的实测另行确认。

将助手打印的 export 命令在启动 Worker 的终端执行。也可将相应变量写入受控的服务环境配置，之后重启 Worker。可使用以下等效配置。

```sh
export OCR_ENGINE=vision
export VISION_BIN="$PWD/.local/recognition/vision"
export WHISPER_PYTHON="$PWD/.local/recognition/venv/bin/python"
export WHISPER_MODEL="$PWD/.local/recognition/ggml-base-q5_1.bin"
export WHISPER_LANGUAGE=auto
```

退出试验时将 `OCR_ENGINE` 设为 `off`，清空 `WHISPER_MODEL` 并重启 Worker。单独启动的服务进程不会自动收到另一个终端中设置的变量。

## Linux Worker 配置

* OCR 使用 `OCR_ENGINE=tesseract`，需要 `tesseract-ocr`、`tesseract-ocr-chi-sim`、`tesseract-ocr-eng` 和 `poppler-utils`。命令行按 `chi_sim+eng` 识别。macOS 的 Vision 二进制不可复制到 Linux。
* Whisper 使用 Python 3.12 独立环境，根据 `workers/recognition-requirements.txt` 安装 CPU 版依赖，设置 `WHISPER_PYTHON` 为该环境 Python 的绝对路径。将核对过摘要的模型以只读方式挂载到 Worker 可访问的位置，将 `WHISPER_MODEL` 指向容器内的实际文件。语言可选 `zh`、`en`、`ja`、`de` 和 `auto`。Worker 未设该变量时以中文处理，安装助手示例明确选择自动判断。
* 识别参数只交给 Worker。模型与可执行文件路径由管理员维护，勿将路径交给上传者设置。建议 Worker 运行网络保持隔离。识别子进程仅继承必要的路径和语言变量，临时音频与页面图片逐任务清理。Whisper 使用绝对路径加载权重，子进程限制 Python 网络连接。无需上传课程、音频或索引到外部识别服务。

Compose 需在构建 Worker 前设置 `WITH_WHISPER=1`，仅设置运行期模型路径不会安装依赖。配置中 Worker 以只读方式挂载 `models` 卷到 `/models`。管理员可事先将核对过的文件写入该卷，或用下面的额外 Compose 配置将同一挂载点换成项目内专用模型目录。模型目录只放已核对的权重，容器内 UID 10001 需有读取权限。

```yaml
services:
  worker:
    build:
      args:
        WITH_WHISPER: "1"
    environment:
      WHISPER_MODEL: /models/ggml-base-q5_1.bin
      WHISPER_LANGUAGE: auto
    volumes:
      - type: bind
        source: ./.local/models
        target: /models
        read_only: true
        bind:
          create_host_path: false
```

将上段另存为 `.local/compose-whisper.yaml`，把权重置于 `.local/models/ggml-base-q5_1.bin`。在仓库根目录通过 `docker compose -f docker-compose.yml -f .local/compose-whisper.yaml config --quiet` 检查合并配置。后续镜像构建和启动沿用相同的两个配置文件及独立部署环境文件。未配置 Whisper 时保留默认构建即可。

## 资源边界

OCR 对每份文档检查前 20 页，跳过能提取原文的页面。PDF 按最长边 2100 像素渲染，图片最长边缩至 2400 像素。单页 OCR 超时 40 秒，总预算约 180 秒，单页最多 1 万字符，全文索引最多 30 万字符。视频使用第一条音轨，转成 16 kHz 单声道 PCM，提取限时 90 秒，识别限时 600 秒，CPU 两线程。仅保存最多 1 MiB、1 万条纯文本 WebVTT，超限时不发布残缺字幕。

## 本机验证

2026-12-13，macOS arm64、Python 3.12.16，使用临时 SQLite 和独立存储。单次本机计时仅含识别步骤。

| 验证对象 | 结果 |
| --- | --- |
| 1180 × 410 的合成中英混排 PNG | 约 0.80 秒，搜索“电机设计基础”“额定转速”“1500 rpm”“MotorLearn Training 3052”均命中 |
| 同一页面的扫描 PDF | 约 0.59 秒，四组检索词均命中 |
| [NASA 太阳系视频](https://science.nasa.gov/eclips/videos/what-is-a-solar-system/) | 358.16 秒原件，提取音频与本地推理约 7.93 秒，自动判断英文，生成 125 条字幕。通过 WebVTT 校验及搜索。未校对直接审批返回 409，校对后审批成功 |

本次单独使用原视频生成字幕。课程配套的 147 条人工字幕未输入识别模型。自动分段与人工分段不同，条数不能代表识别准确率。尚未用企业中文录音评估专业词汇错误率。

```sh
.venv/bin/pytest -q tests/test_recognition.py
MOTORLEARN_REAL_RECOGNITION=1 .venv/bin/pytest -q tests/test_recognition.py
```

首条命令是常规测试，无需模型。第二条仅在上述 Mac 已完成安装，且已按[公开音视频复测记录](FIELD_AV.md)准备 `.local/field/materials/av-solar.mp4` 时运行。先验证素材 SHA-256，再自动执行分片上传、转换、字幕校对和审批。实测十项通过，其中七项为常规测试，三项是 Apple Vision 与本地 Whisper 的完整流程。

### Chrome 验收

在上述开发机准备本地模型、NASA 原视频、Chrome 和前端依赖，在仓库根目录执行以下命令。脚本仅使用临时数据库和文件目录，不会连接试用库。

```sh
(cd frontend && npm run build)
WHISPER_MODEL="$PWD/.local/recognition/ggml-base-q5_1.bin" \
WHISPER_PYTHON="$PWD/.local/recognition/venv/bin/python" \
WHISPER_LANGUAGE=auto .venv/bin/python frontend/field/employee.py --recognition
```

两轮网页分片上传后，Chrome 每次均载入 125 条自动字幕。未校对时审核按钮禁用，直接提交返回 409。错误字幕返回 422 并保留原草稿。第二轮搜索“solar system”并点击首条结果，播放器跳到约 00:15 并显示对应字幕。确认校对、在线修改、重新打开检索和审核均通过。审核后编辑入口隐藏，再次写入返回 409。

预览水印与审计记录中的标识一致。测试将浏览器动画依次定位到四个阶段，四个不同位置均在视频框内。模拟“减少动态效果”后，水印保持显示并停止移动。390 × 844 的移动端视口中水印和修订后的字幕搜索结果均完整可见。验收截图保存在 `.local/field/recognition/`。

## 来源与许可核对

本次使用 [GGML Base Q5_1 多语种权重](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-base-q5_1.bin)，约 59.7 MB。开发机访问上游直链超时，改从 hf-mirror.com 的相同路径取得，并与上游公布的 SHA-256 一致。安装助手默认只使用官方地址，亦接受管理员提供的相同权重。本次额外验证了摘要不符会中止安装并保留原模型。

```text
422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898
```

[OpenAI Whisper](https://github.com/openai/whisper/blob/main/LICENSE)、[whisper.cpp](https://github.com/ggml-org/whisper.cpp/blob/master/LICENSE)、[pywhispercpp 1.5.1](https://pypi.org/project/pywhispercpp/1.5.1/)及[模型仓库](https://huggingface.co/ggerganov/whisper.cpp)均标示 MIT。[Tesseract](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE)与[上游快速语言包](https://github.com/tesseract-ocr/tessdata_fast/blob/main/LICENSE)标示 Apache-2.0。Vision 使用 macOS 系统框架，仓库仅含调用源码。

独立环境中其余依赖按本机包元数据记录。certifi 为 MPL-2.0，charset-normalizer、platformdirs、urllib3 为 MIT，idna 为 BSD-3-Clause，NumPy 列出 BSD-3-Clause、0BSD、MIT、Zlib 与 CC0-1.0，requests 为 Apache-2.0，tqdm 为 MPL-2.0 与 MIT。分发镜像或第三方依赖时还应核对对应平台实际安装包中的许可及版权声明。源码包不包含模型、样本、已编译助手或虚拟环境。

## Linux ARM64 容器复测

本机 Docker 验收库由原始空库创建。Tesseract 从合成图片识别并检索到 1500。随后在只读模型卷挂载已校验的同一权重，上传相同 SHA-256 的 NASA 视频。分片上传、转换、语音识别和轮询至就绪共约 91 秒。最终产生英文字幕草稿 118 条，WebVTT 条目数与接口一致。未校对审批返回 409。不同运行环境与引擎的字幕分段可能不同，不能用条数衡量识别质量。识别大约在第 35 秒开始，界面在此阶段显示「正在生成字幕」，允许关闭该页面。未对该批字幕逐句人工校正。
