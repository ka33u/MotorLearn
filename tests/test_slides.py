"""PPTX click grouping, static fallback and protected step snapshots."""

from io import BytesIO
from zipfile import ZipFile

import pytest
from conftest import client, staff
from defusedxml.ElementTree import fromstring
from PIL import Image
from pypdf import PdfReader
from test_files import upload

from samples.step_slides import make_deck
from workers import documents, slides
from workers.run import once


def _sample():
    stream = BytesIO()
    make_deck().save(stream)
    return stream.getvalue()


def _slide():
    with ZipFile(BytesIO(_sample())) as z:
        return fromstring(z.read("ppt/slides/slide1.xml"))


def test_order_and_click_groups():
    slide = _slide()
    groups = slides._groups(slide)
    assert groups == [["3", "4"], ["5"]]
    frames = slides._frames(slide, groups)
    assert len(frames) == 3
    strings = [list(fromstring(frame).itertext()) for frame in frames]
    assert "380 V" not in strings[0] and "额定电压" not in strings[0]
    assert "380 V" in strings[1] and "额定电压" in strings[1]
    assert not any("50 Hz" in s for s in strings[1])
    assert any("50 Hz" in s for s in strings[2])
    assert all(fromstring(frame).find(slides.P + "timing") is None for frame in frames)


@pytest.mark.parametrize(
    "tag,field,value",
    [
        ("clickEffect", "presetClass", "exit"),
        ("clickEffect", "presetClass", "emph"),
        ("clickEffect", "nodeType", "afterEffect"),
        ("clickEffect", "autoRev", "1"),
        ("withEffect", "repeatCount", "indefinite"),
        ("mainSeq", "nodeType", "interactiveSeq"),
    ],
)
def test_no_guessing_unsupported_timing(tag, field, value):
    slide = _slide()
    slide.find(f".//{{*}}cTn[@nodeType='{tag}']").set(field, value)
    assert not slides._groups(slide)


def test_reject_partial_or_missing_targets(monkeypatch):
    slide = _slide()
    target = slide.find(".//{*}spTgt")
    target.set("spid", "1729")
    assert not slides._groups(slide)
    target.set("spid", "3")
    slides.ET.SubElement(target, slides.P + "txEl")
    assert not slides._groups(slide)
    monkeypatch.setattr(slides, "MAX_STEPS", 1)
    assert not slides._groups(_slide())


def test_trigger_or_delay_keeps_static_page():
    for attr, value in [("evt", "onClick"), ("delay", "500")]:
        slide = _slide()
        slide.find(".//{*}cTn[@nodeType='withEffect']/{*}stCondLst/{*}cond").set(attr, value)
        assert not slides._groups(slide)


def test_slide_count_and_budget_mismatch(tmp_path, monkeypatch):
    source = tmp_path / "sample.pptx"
    source.write_bytes(_sample())
    output = tmp_path / "builds.pptx"
    assert slides._prepare(source, output, 1) == {}
    monkeypatch.setattr(slides, "MAX_FRAMES", 2)
    assert slides._prepare(source, output, 2) == {}
    assert not output.exists()


@pytest.mark.parametrize("cause", ["external", "hidden", "macro"])
def test_unsupported_deck_falls_back(tmp_path, cause):
    source = tmp_path / "preview.pptx"
    with ZipFile(BytesIO(_sample())) as original, ZipFile(source, "w") as deck:
        for path in original.namelist():
            data = original.read(path)
            if cause == "external" and path == "ppt/slides/_rels/slide1.xml.rels":
                data = data.replace(b"<Relationship ", b'<Relationship TargetMode="External" ', 1)
            if cause == "hidden" and path == "ppt/slides/slide2.xml":
                data = data.replace(b"<p:sld ", b'<p:sld show="0" ', 1)
            if cause == "macro" and path == "[Content_Types].xml":
                data = data.replace(b"presentation.main+xml", b"presentation.macroEnabled.main+xml")
            deck.writestr(path, data)
    assert slides._prepare(source, tmp_path / "builds.pptx", 2) == {}


@pytest.mark.parametrize("initial,first,control", [(0, 1, 3), (0, 0, 2), (0, 2, 2)])
def test_mismatch_or_duplicate_is_not_published(tmp_path, monkeypatch, initial, first, control):
    (tmp_path / "plan.json").write_text('[{"1": 2}, ["1"]]')
    states = [initial, first, control]
    for index in range(len(states)):
        (tmp_path / f"frame-{index}.png").touch()

    def pixels(path):
        digest = 2 if path.name == "check.png" else states[int(path.stem.split("-")[1])]
        return (1600, 900), digest

    monkeypatch.setattr(slides, "_pixels", pixels)
    assert slides.render_steps(tmp_path, 2, lambda *args: None) == ({}, ["1"])
    assert not list(tmp_path.glob("step-*.png"))


def test_failure_preserves_full_preview(tmp_path, monkeypatch):
    def fail(*args):
        raise ValueError("超时")

    monkeypatch.setattr(slides, "render_steps", fail)
    source = tmp_path / "original"
    source.write_bytes(_sample())
    result, text = documents.document(source, tmp_path, "pptx", lambda _: None)
    assert result["pages"] == 2 and "380 V" in text and not result.get("steps")
    assert "完整静态页" in result["warnings"][0]
    assert not list(tmp_path.glob("step-*.png"))
    assert (tmp_path / "cover.jpg").is_file() and (tmp_path / "preview.pdf").is_file()


def test_signed_step_images(admin):
    staff(admin)
    outsider = client("learner")
    original = _sample()
    vid = upload(admin, "铭牌.pptx", original)
    assert once()
    access = admin.get(f"/api/access/{vid}").json()
    url = access["base"]
    assert access["info"]["steps"] == {"1": 2}
    assert access["info"]["pages"] == 2
    assert admin.get(url + "original").content == original
    pdf = PdfReader(BytesIO(admin.get(url + "preview.pdf").content))
    assert len(pdf.pages) == 2 and "380 V" in pdf.pages[0].extract_text()
    first = pdf.pages[0].extract_text()
    assert "额定电压" in first and "额定频率" in first
    for index in [0, 1]:
        route = url + f"step-1-{index}.png"
        assert outsider.get(route).status_code == 403
        image = admin.get(route)
        assert image.is_success and image.headers["content-type"].startswith("image/png")
        with Image.open(BytesIO(image.content)) as frame:
            assert frame.size[0] == 1600
            blue = (20, 89, 202)
            white = (255, 255, 255)
            # The two blue shapes enter together. The green shape only appears in the PDF final.
            assert frame.getpixel((120, 400)) == (blue if index else white)
            assert frame.getpixel((600, 400)) == (blue if index else white)
            assert frame.getpixel((120, 655)) == white
    for name in ["step-1-2.png", "step-2-0.png", "step-01-0.png", "builds.pptx", "builds.pdf"]:
        assert admin.get(url + name).status_code == 404
