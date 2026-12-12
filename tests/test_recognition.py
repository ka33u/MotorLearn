"""Local recognition is opt-in. The optional real fixture tests never download anything."""

import hashlib
import json
import os
import subprocess
from io import BytesIO
from unittest.mock import Mock

import pytest
from conftest import post
from PIL import Image, ImageDraw, ImageFont
from test_files import upload

from backend.captions import normalize
from workers import recognition
from workers.run import once


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("OCR_ENGINE", "VISION_BIN", "WHISPER_MODEL", "WHISPER_PYTHON", "WHISPER_LANGUAGE"):
        monkeypatch.delenv(name, raising=False)


def test_opt_in_and_existing_track(monkeypatch, tmp_path):
    callback = Mock()
    monkeypatch.setattr(recognition, "_run", callback)
    video = ({"tracks": 1, "duration": 20}, "")
    assert recognition.enhance("video", tmp_path, tmp_path, video, callback) is video
    scan = ({"pages": 2, "indexed_pages": 0}, "")
    assert recognition.enhance("pdf", tmp_path, tmp_path, scan, callback) is scan
    monkeypatch.setenv("OCR_ENGINE", "vision")
    monkeypatch.setenv("WHISPER_MODEL", "not-a-model")
    for kind, result in [
        ("image", ({"pages": 1}, "现有文字")),
        ("pdf", ({"pages": 1, "indexed_pages": 1}, "原生文字")),
        ("video", ({"tracks": 0, "duration": 5}, "")),
        ("video", ({"tracks": 1, "captions": {"lang": "en"}}, "WEBVTT")),
    ]:
        assert recognition.enhance(kind, tmp_path, tmp_path, result, callback) is result
    callback.assert_not_called()


def test_ocr_page_budget_and_cleanup(monkeypatch, tmp_path):
    monkeypatch.setenv("OCR_ENGINE", "tesseract")
    monkeypatch.setattr(recognition, "MAX_OCR_PAGES", 3)
    seen = []

    def mock(tmp, command, timeout):
        assert timeout <= 40
        if command[0] == "pdftotext":
            (tmp / "native.txt").write_text("native\f\f\f")
        elif command[0] == "pdftoppm":
            seen.append(int(command[command.index("-f") + 1]))
        else:
            assert command[0] == "tesseract" and command[-1] == "chi_sim+eng"
            (tmp / "result.txt").write_text(f"磁\n通\x00 {seen[-1]}")

    monkeypatch.setattr(recognition, "_run", mock)
    result = ({"pages": 8, "indexed_pages": 1}, "native")
    info, text = recognition.enhance("office", tmp_path, tmp_path, result, lambda _: None)
    assert seen == [2, 3] and text == "native\n磁通 2\n磁通 3"
    assert info["ocr"]["pages"] == 2 and info["indexed_pages"] == 3
    assert "前 3 页" in info["warnings"][0]
    assert not list(tmp_path.iterdir())


def test_ocr_timeout_does_not_break_image(monkeypatch, tmp_path):
    monkeypatch.setenv("OCR_ENGINE", "vision")
    monkeypatch.setattr(recognition, "_run", Mock(side_effect=subprocess.TimeoutExpired("vision", 40)))
    image = tmp_path / "image.png"
    Image.new("RGB", (80, 50), "white").save(image)
    info, text = recognition.enhance("image", image, tmp_path, ({"pages": 1}, ""), lambda _: None)
    assert not text and "OCR" in info["warnings"][0]
    assert list(tmp_path.iterdir()) == [image]


def test_vtt_compatible_with_manual_reupload():
    data, n = recognition._vtt(
        [[0, 1500, "电机\n\n示例"], [1500, 2500, "<test> --> 训练"], [2500, 3600, "多余"]], 2
    )
    assert n == 2 and "<" not in data and "00:00:02.000" in data
    assert normalize(data.encode(), 2) == (data, 2)
    with pytest.raises(ValueError):
        recognition._vtt([[300, 800, "a"], [0, 400, "b"]], 1)


@pytest.mark.parametrize("duration,warning", [(120, "模型"), (1801, "30 分钟")])
def test_oversize_or_missing_model(monkeypatch, tmp_path, duration, warning):
    monkeypatch.setenv("WHISPER_MODEL", str(tmp_path / "missing.bin"))
    result = ({"duration": duration, "tracks": 1}, "")
    info, text = recognition.enhance("video", tmp_path, tmp_path, result, lambda _: None)
    assert not text and "captions" not in info and warning in info["warnings"][0]


def test_whisper_subprocess_environment_and_result(monkeypatch, tmp_path):
    model = tmp_path / "model.bin"
    model.write_bytes(b"fixture")
    monkeypatch.setenv("WHISPER_MODEL", str(model))
    monkeypatch.setenv("WHISPER_LANGUAGE", "auto")
    monkeypatch.setenv("SIGNING_KEY", "not-for-subprocess")
    commands = []

    def invoke(cmd, **kwargs):
        assert "SIGNING_KEY" not in kwargs["env"] and "DATABASE_URL" not in kwargs["env"]
        commands.append(cmd)
        if "-I" in cmd:
            assert str(model) in list(map(str, cmd))
            cmd[-1].write_text(json.dumps({"lang": "zh", "segments": [[500, 1200, "电机试验"]]}))

    monkeypatch.setattr(recognition.subprocess, "run", invoke)
    result = ({"duration": 3, "tracks": 1}, "")
    info, text = recognition.enhance("video", tmp_path / "input", tmp_path, result, lambda _: None)
    assert len(commands) == 2 and "-protocol_whitelist" in commands[0]
    assert info["captions"] == dict(
        lang="zh-CN", label="简体中文", count=1, source="whisper", reviewed=False
    )
    assert normalize(text.encode(), 3) == (text, 1)
    assert list(tmp_path.iterdir()) == [model]


if os.getenv("MOTORLEARN_REAL_RECOGNITION") == "1":
    ROOT = recognition.ROOT
    LOCAL = ROOT / ".local/recognition"

    @pytest.mark.parametrize("fmt", ["PNG", "PDF"])
    def test_vision_readable_and_searchable(admin, monkeypatch, fmt):
        monkeypatch.setenv("OCR_ENGINE", "vision")
        page = Image.new("RGB", (1180, 410), "white")
        font = ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", 60)
        ImageDraw.Draw(page).multiline_text(
            (55, 35),
            "电机设计基础\n额定转速 1500 rpm\nMotorLearn Training 3052",
            font=font,
            fill="black",
            spacing=35,
        )
        out = BytesIO()
        page.save(out, format=fmt)
        vid = upload(admin, "scan." + fmt.lower(), out.getvalue())
        assert once()
        info = admin.get(f"/api/access/{vid}").json()["info"]
        assert info["ocr"] == {"engine": "vision", "pages": 1}, info
        for q in ("电机设计基础", "额定转速", "1500 rpm", "MotorLearn Training 3052"):
            assert admin.get("/api/assets", params={"q": q}).json()["files"][0]["id"] == vid

    def test_solar_local_whisper(admin, monkeypatch):
        monkeypatch.setenv("WHISPER_MODEL", str(LOCAL / "ggml-base-q5_1.bin"))
        monkeypatch.setenv("WHISPER_PYTHON", str(LOCAL / "venv/bin/python"))
        monkeypatch.setenv("WHISPER_LANGUAGE", "auto")
        monkeypatch.setenv("HLS_HEIGHTS", "360")
        source = ROOT / ".local/field/materials/av-solar.mp4"
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        assert digest == "3f4e16d88fe18f10b48363c7ea90269550def2a5fa90b36ddd61f4314821baec"
        row = post(admin, "uploads", filename="solar.mp4", size=len(data), digest=digest)
        step = 4 * 1024**2
        for offset in range(0, len(data), step):
            assert admin.put(
                f"/api/uploads/{row['id']}?offset={offset}", content=data[offset : offset + step]
            ).is_success
        vid = post(admin, f"uploads/{row['id']}/finish")["id"]
        assert once()
        access = admin.get(f"/api/access/{vid}").json()
        track = access["info"]["captions"]
        assert track["source"] == "whisper" and not track["reviewed"] and track["lang"] == "en"
        assert track["count"] > 50
        response = admin.get(access["base"] + "captions.vtt")
        assert normalize(response.content, access["info"]["duration"]) == (
            response.text,
            track["count"],
        )
        assert admin.get("/api/assets", params={"q": "solar system"}).json()["files"][0]["id"] == vid
        assert admin.post(f"/api/versions/{vid}/approve").status_code == 409
        post(admin, f"versions/{vid}/confirm-captions")
        post(admin, f"versions/{vid}/approve")
        assert admin.get(f"/api/access/{vid}").json()["info"]["captions"]["reviewed"]
