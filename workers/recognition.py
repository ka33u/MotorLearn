"""Optional local search text and unreviewed captions for validated previews."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

from workers.documents import CJK, INDEX_PAGES, PAGE_CHARS, TOTAL_CHARS, _clean_text
from workers.media import _INPUT, ffmpeg

ROOT = Path(__file__).resolve().parents[1]
MAX_OCR_PAGES = 20
MAX_AUDIO_SECONDS = 1800
LANGUAGES = {
    "zh": ("zh-CN", "简体中文"),
    "en": ("en", "English"),
    "ja": ("ja", "日本語"),
    "de": ("de", "Deutsch"),
}


def _run(tmp, command, timeout):
    env = {k: os.environ[k] for k in ("PATH", "LANG", "SYSTEMROOT") if k in os.environ}
    env.update(HOME=str(tmp), TMPDIR=str(tmp), OMP_THREAD_LIMIT="1", OPENBLAS_NUM_THREADS="1")
    subprocess.run(
        command,
        cwd=tmp,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
        check=True,
    )


def _recognize(tmp, image, engine, timeout):
    dest = tmp / "result.txt"
    if engine == "vision":
        executable = Path(os.getenv("VISION_BIN", ROOT / ".local/recognition/vision")).resolve()
        cmd = [executable, image, dest]
    else:
        cmd = ["tesseract", image, tmp / "result", "-l", "chi_sim+eng"]
    _run(tmp, cmd, timeout)
    with dest.open("rb") as file:
        text = file.read(100_000).decode("utf8", "ignore")
    text = re.sub(rf"(?<=[{CJK}]) +(?=[{CJK}])", "", _clean_text(text))
    return text[:PAGE_CHARS]


def _ocr(tmp, kind, out, info, text, engine, progress):
    deadline = time.monotonic() + 180
    pages = info.get("pages", 1)
    limit = min(MAX_OCR_PAGES, pages)
    indices = list(range(1, limit + 1))
    numbers = list(info.get("index_page_numbers", [None] * info.get("indexed_pages", 0)))
    pdf = out / "preview.pdf"
    if text.strip() and kind != "image":
        # On hybrid documents, avoid duplicating the native text index.
        raw = tmp / "native.txt"
        _run(tmp, ["pdftotext", "-l", str(limit), pdf, raw], 20)
        if raw.stat().st_size > 4 * 1024**2:
            return info, text
        parts = raw.read_text(encoding="utf8").split("\f")
        indices = [i for i in indices if i <= len(parts) and not parts[i - 1].strip()]
    count = 0
    incomplete = False
    warnings = [*info.get("warnings", [])]
    for i in indices:
        if time.monotonic() >= deadline or len(text) >= TOTAL_CHARS:
            incomplete = True
            break
        progress(96 + int(3 * i / limit))
        try:
            image = tmp / "page.png"
            if kind == "image":
                with Image.open(out / "image.png") as original:
                    original.thumbnail((2400, 2400))
                    rgba = original.convert("RGBA")
                    white = Image.new("RGB", rgba.size, "white")
                    white.paste(rgba, mask=rgba.getchannel("A"))
                    white.save(image)
            else:
                _run(
                    tmp,
                    [
                        "pdftoppm",
                        "-f",
                        str(i),
                        "-l",
                        str(i),
                        "-singlefile",
                        "-scale-to",
                        "2100",
                        "-png",
                        pdf,
                        tmp / "page",
                    ],
                    min(15, max(1, deadline - time.monotonic())),
                )
            line = _recognize(tmp, image, engine, min(40, max(1, deadline - time.monotonic())))
        except (OSError, subprocess.SubprocessError):
            incomplete = True
            break
        if line:
            text = (text + ("\n" if text else "") + line)[:TOTAL_CHARS]
            count += 1
            numbers.append(i)
    if count:
        warnings = [w for w in warnings if not w.startswith("未提取到可检索文字")]
        info = {
            **info,
            "ocr": {"engine": engine, "pages": count},
            "index_page_numbers": numbers,
            "indexed_pages": min(pages, info.get("indexed_pages", 0) + count),
        }
    if incomplete:
        warnings.append("本地 OCR 未全部完成，请检查识别引擎、语言包和文档大小。")
    elif indices and not count:
        warnings.append("本地 OCR 未识别出文字，仍可预览。")
    if pages > limit:
        warnings.append(f"本地 OCR 仅检查前 {limit} 页。")
    return {**info, "warnings": warnings}, text


def _clock(milliseconds):
    seconds, ms = divmod(milliseconds, 1000)
    minutes, sec = divmod(seconds, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours:02}:{minute:02}:{sec:02}.{ms:03}"


def _vtt(segments, duration):
    limit = round(duration * 1000)
    blocks = ["WEBVTT"]
    previous = 0
    for start, end, body in segments:
        start, end = max(0, int(start)), min(limit, int(end))
        body = re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", body)
        body = " ".join(body.split()).replace("-->", "→").replace("<", "＜")
        if not body or end <= start:
            continue
        if start < previous or len(body) > 2000 or len(blocks) > 10000:
            raise ValueError("Invalid cue")
        blocks.append(f"{_clock(start)} --> {_clock(end)}\n{body}")
        previous = start
    data = "\n\n".join(blocks) + "\n"
    if len(data.encode("utf8")) > 1024**2:
        raise ValueError("Oversized captions")
    return data, len(blocks) - 1


def _warn(info, text, message):
    return {**info, "warnings": [*info.get("warnings", []), message]}, text


def _speech(tmp, source, model, info, text, progress):
    duration = info["duration"]
    if duration > MAX_AUDIO_SECONDS:
        return _warn(info, text, "超过 30 分钟，请分段或上传人工字幕。")
    if not model.is_file():
        return _warn(info, text, "未找到本地 Whisper 模型，可上传人工字幕。")
    language = os.getenv("WHISPER_LANGUAGE", "zh")
    if language not in (*LANGUAGES, "auto"):
        return _warn(info, text, "未支持该语音识别语言，请核对设置或上传人工字幕。")
    progress(98)
    pcm, output = tmp / "audio.pcm", tmp / "cues.json"
    _run(
        tmp,
        [
            ffmpeg(),
            "-nostdin",
            "-v",
            "error",
            *_INPUT,
            "-i",
            source,
            "-map",
            "0:a:0",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-t",
            str(MAX_AUDIO_SECONDS),
            "-f",
            "s16le",
            pcm,
        ],
        90,
    )
    progress(99)
    runner = Path(__file__).with_name("whisper_local.py").resolve()
    # Keep the venv path intact, since its python executable can be a symlink.
    python = Path(os.getenv("WHISPER_PYTHON", sys.executable)).absolute()
    _run(tmp, [python, "-I", "-B", runner, model, pcm, language, output], 600)
    if output.stat().st_size > 3 * 1024**2:
        raise ValueError("Oversized transcript")
    result = json.loads(output.read_text(encoding="utf8"))
    vtt, count = _vtt(result["segments"], duration)
    if not count or result["lang"] not in LANGUAGES:
        return _warn(info, text, "未检测到可用的语音或支持的语言，可上传人工字幕。")
    lang, label = LANGUAGES[result["lang"]]
    track = {"lang": lang, "label": label, "count": count, "source": "whisper", "reviewed": False}
    return {**info, "captions": track}, vtt


def enhance(kind, source, out, result, progress):
    """Add optional inferences. Never replace a reviewed or manually provided track."""
    info, text = result
    engine = os.getenv("OCR_ENGINE", "off")
    model = os.getenv("WHISPER_MODEL", "")
    ocr = engine != "off" and (
        (
            kind in {"office", "pdf"}
            and info.get("indexed_pages", 0) < min(info.get("pages", 1), INDEX_PAGES)
        )
        or (kind == "image" and not text)
    )
    speech = kind == "video" and model and info.get("tracks") and not info.get("captions") and not text
    if not (ocr or speech):
        return result
    try:
        with tempfile.TemporaryDirectory(dir=Path(out).resolve(), prefix="recognize-") as work:
            tmp = Path(work)
            if ocr:
                if engine not in {"vision", "tesseract"}:
                    return _warn(info, text, "OCR 引擎配置无效，已跳过识别。")
                return _ocr(tmp, kind, Path(out).resolve(), info, text, engine, progress)
            return _speech(tmp, Path(source).resolve(), Path(model).resolve(), info, text, progress)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return _warn(info, text, "本地识别失败，原预览可用。请检查引擎与模型，或补充人工字幕。")
