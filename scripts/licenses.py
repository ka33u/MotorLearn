import json
from importlib.metadata import distributions
from pathlib import Path

rows = []
for d in distributions():
    text = d.metadata.get("License-Expression") or d.metadata.get("License") or "待核查"
    rows.append(f"| Python | {d.name} | {d.version} | {text.splitlines()[0][:72]} |")
# Platform-conditional Linux wheel. Its METADATA is absent from the macOS venv.
if not any(row.lower().startswith("| python | greenlet |") for row in rows):
    rows.append("| Python Linux | greenlet | 3.5.6 | MIT AND PSF-2.0 |")
for path, item in json.loads(Path("frontend/package-lock.json").read_text())["packages"].items():
    if path:
        package = path.split("node_modules/")[-1]
        rows.append(f"| npm | {package} | {item['version']} | {item.get('license', '待核查')} |")
Path("docs/LICENSES.md").write_text(
    """# 依赖许可清单
来自当前虚拟环境与 npm 锁文件的声明，含开发工具和平台可选包。本地识别的独立依赖及权重见[识别说明](RECOGNITION.md)。未复制参考 LMS 源码。发布前保留各包版权和许可声明，特别复核 psycopg 的 LGPL、[FFmpeg 构建选项与 GPL](https://ffmpeg.org/legal.html)、[LibreOffice 许可](https://www.libreoffice.org/licenses/)、Poppler 与编解码专利。多媒体工具通过外部进程调用，清单不代表法律意见或镜像再分发许可。

|来源|依赖|版本|声明|
|---|---|---|---|
"""
    + "\n".join(sorted(rows))
    + "\n",
    encoding="utf8",
)
