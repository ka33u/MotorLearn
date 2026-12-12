import hashlib
import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from zipfile import ZipFile

import pytest
from pypdf import PdfWriter

from workers import documents


def test_normalize_search_text():
    text = "电机 \r\n 设计\u200b培训\x00 Multi-\ncommodity   Flows\t\x01\x02e\u0301"
    assert documents._clean_text(text) == "电机设计培训 Multi-commodity Flows é"
    assert (
        documents._clean_text("produces an \nemf\u202fin a solenoid") == "produces an emf in a solenoid"
    )


@pytest.mark.parametrize("tag", ["timing", "animEffect", "audio", "video", "transition"])
def test_slide_warnings(tmp_path, tag):
    pptx = tmp_path / "demo.pptx"
    with ZipFile(pptx, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", f"<p:sld><p:{tag}/></p:sld>")
    warnings = documents._slide_warnings(pptx, "pptx")
    assert bool(warnings) == (tag != "timing")


def test_partial_index_and_limits(monkeypatch):
    broken = Mock()
    broken.extract_text.side_effect = ValueError("embedded font")
    page = Mock()
    page.extract_text.return_value = "abcde"
    pdf = SimpleNamespace(is_encrypted=False, pages=[broken, page, page, page])
    monkeypatch.setattr(documents, "INDEX_PAGES", 3)
    monkeypatch.setattr(documents, "PAGE_CHARS", 4)
    monkeypatch.setattr(documents, "TOTAL_CHARS", 7)
    info, text = documents._index(pdf)
    assert info["indexed_pages"] == 2 and info["pages"] == 4
    assert text == "abcd\nab"
    assert len(info["warnings"]) == 2
    monkeypatch.setattr(documents, "MAX_PAGES", 3)
    with pytest.raises(ValueError, match="超过 3 页"):
        documents._index(pdf)


@pytest.mark.parametrize(
    "variant, reason",
    [
        ("bad_header", "文件头错误"),
        ("broken", "无法解析"),
        ("encrypted", "已加密"),
        ("empty", "为空"),
    ],
)
def test_bad_pdfs_preserve_existing_preview(tmp_path, variant, reason):
    source = tmp_path / "document"
    preview = tmp_path / "preview.pdf"
    preview.write_bytes(b"prior preview")
    if variant in ("bad_header", "broken"):
        source.write_bytes(b"%PDF-1.6\n" if variant == "broken" else b"invalid")
    else:
        writer = PdfWriter()
        if variant == "encrypted":
            writer.add_blank_page(width=100, height=100)
            writer.encrypt("example-password")
        writer.write(source)
    with pytest.raises(ValueError, match=reason):
        documents.document(source, tmp_path, "pdf", lambda _: None)
    assert preview.read_bytes() == b"prior preview"
    assert set(tmp_path.iterdir()) == {source, preview}


def test_no_text_still_readable(tmp_path):
    source = tmp_path / "document"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(source)
    progress = []
    info, text = documents.document(source, tmp_path, "pdf", progress.append)
    assert not text and info["indexed_pages"] == 0 and info["pages"] == 1
    assert "扫描件" in info["warnings"][0]
    assert progress == sorted(set(progress)) and 5 < progress[0] < progress[-1] < 100
    assert (tmp_path / "cover.jpg").read_bytes().startswith(b"\xff\xd8")
    assert (tmp_path / "preview.pdf").read_bytes() == source.read_bytes()


def test_office_no_output_and_timeout(tmp_path, monkeypatch):
    source = tmp_path / "file"
    source.write_bytes(b"placeholder")
    command = MagicMock()
    command.return_value.wait.return_value = 0
    monkeypatch.setattr(documents.subprocess, "Popen", command)
    with pytest.raises(ValueError, match="未生成预览"):
        documents.document(source, tmp_path, "doc", lambda _: None)
    env = command.call_args.kwargs["env"]
    assert "SIGNING_KEY" not in env and "DATABASE_URL" not in env
    assert env["MAX_CONCURRENCY"] == "2" and Path(env["TMPDIR"]).parent == tmp_path.resolve()
    kill = Mock()
    if os.name == "posix":
        monkeypatch.setattr(os, "killpg", kill)
    command.return_value.wait.side_effect = subprocess.TimeoutExpired("soffice", 180)
    with pytest.raises(ValueError, match="Office 转换超时"):
        documents.document(source, tmp_path, "doc", lambda _: None)
    if os.name == "posix":
        kill.assert_called_once_with(command.return_value.pid, documents.signal.SIGKILL)
    assert list(tmp_path.iterdir()) == [source]


# Public samples are never bundled or fetched by CI. See docs/FIELD_DOCS.md.
if directory := os.getenv("MOTORLEARN_DOC_FIXTURES"):

    @pytest.mark.parametrize(
        "filename,digest,count,query",
        [
            (
                "doc-mit-linear.ppt",
                "ef0081f52a3d5a7160d1ccdaafb08a62aac6293fb8d4fc75c318a77ec8472e37",
                61,
                "Multi-commodity Flows",
            ),
            (
                "doc-mit-magnetic.pdf",
                "feef6b6e4dc9ff4c43b5d0920eb5ecb885440675793e2fbe6615b31e7d85bbce",
                25,
                "produces an emf",
            ),
            (
                "doc-mit-magnetic.pptx",
                "ecfb7aa460340ef7ca841afa3d0a4751a52ffe81c9b9587e41a932c54e76812d",
                25,
                "produces an emf",
            ),
        ],
    )
    def test_mit_courseware(admin, filename, digest, count, query):
        from test_files import upload

        from backend.db import Session
        from backend.models import FileVersion
        from workers.run import once

        data = (Path(directory) / filename).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest
        version = upload(admin, filename, data)
        assert once()
        rows = admin.get("/api/assets", params={"q": query}).json()["files"]
        assert len(rows) == 1
        row = rows[0]
        assert row["state"] == "ready" and row["filename"] == filename
        assert row["info"]["pages"] == row["info"]["indexed_pages"] == count
        if filename.endswith(".pptx"):
            assert "检测到动态内容" in row["info"]["warnings"][0]
        with Session() as session:
            text = session.get(FileVersion, version).content
            assert not re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", text)
        base = admin.get(f"/api/access/{version}").json()["base"]
        assert admin.get(base + "cover.jpg").content.startswith(b"\xff\xd8")
        assert admin.get(base + "preview.pdf").content.startswith(b"%PDF-")
