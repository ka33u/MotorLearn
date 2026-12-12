"""Convert pre-screened Office/PDF files into a static preview and a bounded search index."""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unicodedata
from contextlib import suppress
from pathlib import Path
from zipfile import ZipFile

from pypdf import PdfReader

MAX_PAGES = 3000
INDEX_PAGES = 100
PAGE_CHARS = 10_000
TOTAL_CHARS = 300_000
OFFICE = {"doc", "docx", "ppt", "pptx", "xls", "xlsx"}
CJK = r"\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff"
EFFECT = re.compile(rb"<(?:[\w.-]+:)?(?:anim\w*|set|transition|audio|video)(?=[\s/>])")
STATIC = "当前为静态预览，无法播放动画、切换效果或内嵌音视频。"


class _InvalidPDF(ValueError):
    """Only these diagnostics may cross the parser process boundary."""


def _slide_warnings(source, ext):
    if ext == "ppt":
        return [STATIC]
    if ext != "pptx":
        return []
    # A p:timing container alone is present even in slides with no effects.
    remaining = 16 * 1024**2
    with ZipFile(source) as archive:
        for member in archive.infolist():
            if not re.fullmatch(r"ppt/slides/slide\d+\.xml", member.filename):
                continue
            remaining -= member.file_size
            if remaining < 0:
                return [STATIC]
            if EFFECT.search(archive.read(member)):
                return ["检测到动态内容。" + STATIC]
    return []


def _clean_text(text):
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"[\u200b\ufeff]", "", text)
    text = re.sub(r"\xad\s*", "", text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]", " ", text)
    # A line wrap can divide a Chinese word. Preserve spaces between Latin words.
    text = re.sub(rf"(?<=[{CJK}])[ \t]*[\r\n]\s*(?=[{CJK}])", "", text)
    text = re.sub(r"(?<=[A-Za-z])-[ \t]*[\r\n]\s*(?=[a-z])", "-", text)
    return " ".join(text.split())


def _index(reader):
    if reader.is_encrypted and not reader.decrypt(""):
        raise _InvalidPDF("PDF 已加密，请解除密码保护后重新上传")
    count = len(reader.pages)
    if not 1 <= count <= MAX_PAGES:
        raise _InvalidPDF(f"PDF 为空或超过 {MAX_PAGES} 页，请检查文件或拆分上传")
    pages, warnings, numbers = [], [], []
    remaining = TOTAL_CHARS
    failed = 0
    limited = count > INDEX_PAGES
    for i in range(min(count, INDEX_PAGES)):
        if remaining <= 0:
            limited = True
            break
        try:
            text = _clean_text(reader.pages[i].extract_text())
        except (MemoryError, RecursionError):
            raise
        except Exception:
            # A malformed font or content stream need not break all other pages.
            failed += 1
            continue
        if text:
            size = min(remaining, PAGE_CHARS)
            limited |= len(text) > size
            pages.append(text[:size])
            numbers.append(i + 1)
            remaining -= len(pages[-1]) + 1
    if not pages:
        warnings.append("未提取到可检索文字。扫描件可先识别文字再上传。")
    elif failed:
        warnings.append(f"有 {failed} 页文字提取失败，部分内容无法检索。")
    if limited:
        warnings.append("文档较长，仅部分内容可检索，仍可逐页阅读。")
    return {
        "pages": count,
        "indexed_pages": len(pages),
        "index_page_numbers": numbers,
        "warnings": warnings,
    }, "\n".join(pages)


def _parse_pdf(path):
    # Keep untrusted object streams, font decoders and their memory use outside the queue worker.
    if sys.platform.startswith("linux"):
        import resource

        # Leave headroom for the parent in the 2 GiB worker. Never relax an inherited soft limit.
        for key, cap in ((resource.RLIMIT_AS, 1536 * 1024**2), (resource.RLIMIT_CPU, 80)):
            soft, hard = resource.getrlimit(key)
            if soft == resource.RLIM_INFINITY or soft > cap:
                resource.setrlimit(key, (cap, hard))
    try:
        with path.open("rb") as stream:
            return _index(PdfReader(stream))
    except _InvalidPDF as exc:
        return str(exc)
    except (MemoryError, RecursionError):
        return "PDF 内容过于复杂，请拆分或简化后上传"
    except Exception:
        return "PDF 无法解析，请检查文件是否损坏或重新导出"


def _run(tmp, label, timeout, *args):
    allow = {"PATH", "LANG", "SYSTEMROOT", "DYLD_LIBRARY_PATH"}
    env = {k: v for k, v in os.environ.items() if k in allow}
    # Per-job scratch space lives on the data volume, outside the worker's RAM-backed /tmp.
    env.update(dict.fromkeys(("HOME", "TMPDIR", "TMP", "TEMP"), str(tmp)))
    env["MAX_CONCURRENCY"] = "2"
    if args[0] == "pdftoppm":
        # Reuse Fontconfig's cache instead of rebuilding it for every PDF.
        env["XDG_CACHE_HOME"] = str(Path.home() / ".cache")
    posix = os.name == "posix"
    try:
        proc = subprocess.Popen(
            args,
            cwd=tmp,
            start_new_session=posix,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError as exc:
        raise ValueError(f"{label}工具未安装，请联系管理员检查转换环境") from exc
    with proc:
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            # The soffice launcher can spawn a separate process that keeps using the profile.
            if posix:
                with suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            raise ValueError(f"{label}超时，请简化文档或拆分后上传") from exc
    if code < 0:
        raise ValueError(f"{label}进程被中止，请检查资源限制或拆分上传")
    if code:
        raise ValueError(f"{label}失败，请检查文件是否损坏或加密")


def _profile(folder):
    # Use an isolated user profile for both conversions, never the operator's trusted locations.
    profile = folder / "profile"
    user = profile / "user"
    user.mkdir(parents=True)
    (user / "registrymodifications.xcu").write_text(
        '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
        '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
        '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>'
        '<prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop>'
        "</item></oor:items>",
        encoding="utf8",
    )
    if sys.platform == "darwin":
        # Sandboxed headless builds may not discover CJK fonts via CoreText.
        # Point only the temporary profile at one local fallback. Do not install or copy fonts.
        fonts = user / "fonts"
        fonts.mkdir()
        for family in ("Hiragino Sans GB.ttc", "STHeiti Light.ttc", "Supplemental/Arial Unicode.ttf"):
            source = Path("/System/Library/Fonts") / family
            if source.is_file():
                with suppress(OSError):
                    (fonts / source.name).symlink_to(source)
                    break
    return profile.as_uri()


def document(source, out, ext, progress):
    """Stage all work privately. The caller exposes files only after successful return."""
    if ext not in OFFICE | {"pdf"}:
        raise ValueError("不支持的文档格式")
    progress(10)
    warnings = _slide_warnings(source, ext)
    with tempfile.TemporaryDirectory(dir=out) as directory:
        tmp = Path(directory).resolve()
        pdf = tmp / "preview.pdf"
        progress(20)
        if ext in OFFICE:
            original = tmp / f"preview.{ext}"
            shutil.copyfile(source, original)
            _run(
                tmp,
                "Office 转换",
                180,
                shutil.which("soffice") or "libreoffice",
                "-env:UserInstallation=" + _profile(tmp),
                "--headless",
                "--norestore",
                "--convert-to",
                "pdf",
                "--outdir",
                tmp,
                original,
            )
            if not pdf.is_file() or pdf.is_symlink():
                raise ValueError("Office 未生成预览，请检查文件是否损坏、加密或格式不符")
        else:
            shutil.copyfile(source, pdf)
        with pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise ValueError("PDF 文件头错误，请重新导出 PDF")
        progress(55)
        result = tmp / "index.json"
        _run(tmp, "PDF 解析", 90, sys.executable, "-I", "-B", Path(__file__).resolve(), pdf, result)
        data = json.loads(result.read_text(encoding="utf-8"))
        if isinstance(data, str):
            raise ValueError(data)
        info, text = data
        info["warnings"] = warnings + info["warnings"]
        progress(80)
        _run(
            tmp,
            "PDF 封面生成",
            60,
            "pdftoppm",
            "-f",
            "1",
            "-l",
            "1",
            "-scale-to",
            "520",
            "-jpeg",
            "-singlefile",
            pdf,
            tmp / "cover",
        )
        cover = tmp / "cover.jpg"
        if not cover.is_file() or not cover.stat().st_size:
            raise ValueError("未生成 PDF 封面，请重新导出文档")
        if ext == "pptx" and warnings:
            # Optional, separately staged click states can fail without discarding the full PDF.
            from workers.slides import render_steps

            progress(85)
            try:
                steps, skipped = render_steps(tmp, info["pages"], _run)
                if steps:
                    for page, count in steps.items():
                        for index in range(count):
                            name = f"step-{page}-{index}.png"
                            (tmp / name).replace(out / name)
                    info["steps"] = steps
                    fallback = ""
                    if skipped:
                        numbers = "、".join(skipped[:6])
                        suffix = "等" if len(skipped) > 6 else ""
                        fallback = f"第 {numbers} 页{suffix}仅显示完整静态页。"
                    info["warnings"][0] = (
                        f"检测到动态内容。{len(steps)} 页可按原点击顺序分步演示。"
                        f"{fallback}仅展示各步结果，其他效果和内嵌音视频请查看授权原件。"
                    )
            except (ValueError, OSError):
                info["warnings"][0] = "检测到动态内容，分步预览未通过校验，已保留完整静态页。"
        progress(95)
        pdf.replace(out / pdf.name)
        cover.replace(out / cover.name)
        return info, text


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(json.dumps(_parse_pdf(Path(sys.argv[1]))), encoding="utf-8")
