"""Prepare optional recognition tools in .local. No application data or .env access."""

import argparse
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local/recognition"
MODEL = LOCAL / "ggml-base-q5_1.bin"
SHA256 = "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"
URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + MODEL.name


def verify(path):
    if not path.is_file():
        raise SystemExit("缺少离线模型。请指定 --model-file 或 --download-model。")
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != SHA256:
            raise SystemExit("模型 SHA-256 不符，已停止。")


def prepare_model(args):
    if not args.download_model and not args.model_file:
        verify(MODEL)
        return
    with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
        candidate = Path(tmp) / MODEL.name
        if args.model_file:
            shutil.copyfile(args.model_file, candidate)
        else:
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--proto",
                    "=https",
                    "--connect-timeout",
                    "15",
                    "--max-time",
                    "240",
                    "--max-filesize",
                    "64000000",
                    "--output",
                    candidate,
                    URL,
                ],
                check=True,
            )
        verify(candidate)
        os.replace(candidate, MODEL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vision", action="store_true", help="编译 macOS Apple Vision 辅助程序")
    parser.add_argument("--whisper", action="store_true", help="在独立虚拟环境中安装 Whisper CPU 引擎")
    parser.add_argument("--check", action="store_true", help="仅检查已选组件，不联网或安装")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--model-file", type=Path, help="从本地复制已下载的 GGML Base Q5_1 权重并核对摘要"
    )
    group.add_argument(
        "--download-model", action="store_true", help="从官方仓库下载约 60 MB 模型并核对摘要"
    )
    args = parser.parse_args()
    if not (args.vision or args.whisper):
        parser.error("请选择 --vision、--whisper 或两者。")
    if (args.model_file or args.download_model) and (not args.whisper or args.check):
        parser.error("模型获取参数只能配合 --whisper 安装时使用。")
    if not args.check:
        LOCAL.mkdir(parents=True, exist_ok=True)
    settings = {}
    if args.vision:
        if sys.platform != "darwin":
            parser.error("Apple Vision 只适用于 macOS。Linux 使用 Tesseract。")
        executable = LOCAL / "vision"
        if not args.check:
            with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
                candidate = Path(tmp) / "vision"
                subprocess.run(
                    [
                        "swiftc",
                        "-module-cache-path",
                        LOCAL / "modulecache",
                        ROOT / "workers/vision.swift",
                        "-o",
                        candidate,
                    ],
                    check=True,
                )
                os.replace(candidate, executable)
        if not os.access(executable, os.X_OK):
            raise SystemExit("缺少可执行的 Vision 辅助程序。")
        settings.update(OCR_ENGINE="vision", VISION_BIN=str(executable))
    if args.whisper:
        prepare_model(args)
        env = LOCAL / "venv"
        python = env / "bin/python"
        if not args.check:
            subprocess.run([sys.executable, "-m", "venv", env], check=True)
            subprocess.run(
                [
                    python,
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "--cache-dir",
                    LOCAL / "cache",
                    "--only-binary=:all:",
                    "-r",
                    ROOT / "workers/recognition-requirements.txt",
                ],
                check=True,
            )
        if not python.exists():
            raise SystemExit("缺少 Whisper 独立虚拟环境。")
        subprocess.run([python, "-I", "-B", "-c", "from pywhispercpp.model import Model"], check=True)
        settings.update(WHISPER_PYTHON=str(python), WHISPER_MODEL=str(MODEL), WHISPER_LANGUAGE="auto")
    for key, value in settings.items():
        print(f"export {key}={shlex.quote(value)}")


if __name__ == "__main__":
    main()
