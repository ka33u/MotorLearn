"""PPTX click grouping, static fallback and protected step snapshots."""

import hashlib
import os
from io import BytesIO
from pathlib import Path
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


def _with_equation_previews():
    # XML placeholders only. No OLE binary or active content is needed.
    slide = _slide()
    tree = slide.find(".//{*}spTree")
    child = slides.ET.SubElement
    for n in ("21", "22"):
        frame = child(tree, slides.P + "graphicFrame")
        child(child(frame, slides.P + "nvGraphicFramePr"), slides.P + "cNvPr", id=n)
        data = child(
            child(frame, slides.A + "graphic"),
            slides.A + "graphicData",
            uri="http://schemas.openxmlformats.org/presentationml/2006/ole",
        )
        fallback = child(child(data, slides.MC + "AlternateContent"), slides.MC + "Fallback")
        equation = child(fallback, slides.P + "oleObj", progId="Equation.3")
        child(equation, slides.P + "embed")
        picture = child(equation, slides.P + "pic")
        child(child(picture, slides.P + "nvPicPr"), slides.P + "cNvPr", id="0")
        child(child(picture, slides.P + "blipFill"), slides.A + "blip", {slides.R + "embed": "rId" + n})
    return slide


def test_unreferenced_equation_previews_survive_every_click():
    slide = _with_equation_previews()
    groups = slides._groups(slide)
    assert groups == [["3", "4"], ["5"]]
    for frame in slides._frames(slide, groups):
        root = fromstring(frame)
        assert [pic.get(slides.R + "embed") for pic in root.iter(slides.A + "blip")] == [
            "rId21",
            "rId22",
        ]
        assert len(root.findall(".//{*}cNvPr[@id='0']")) == 2


@pytest.mark.parametrize(
    "kind", ["shape", "group", "target", "build", "connector", "ambiguous", "other"]
)
def test_ambiguous_or_referenced_shape_ids_stay_static(kind):
    slide = _with_equation_previews()
    tree = slide.find(".//{*}spTree")
    child = slides.ET.SubElement
    if kind == "shape":
        tree.find(".//{*}cNvPr[@id='2']").set("id", "0")
    elif kind == "group":
        group = child(tree, slides.P + "grpSp")
        child(child(group, slides.P + "nvGrpSpPr"), slides.P + "cNvPr", id="0")
    elif kind == "target":
        slide.find(".//{*}spTgt").set("spid", "0")
    elif kind == "build":
        child(child(slide.find(slides.P + "timing"), slides.P + "bldLst"), slides.P + "bldP", spid="0")
    elif kind == "connector":
        child(tree, slides.A + "stCxn", id="0")
    elif kind == "ambiguous":
        tree.find(".//{*}cNvPr[@id='21']").set("id", "3")
    else:
        tree.find(".//{*}oleObj").set("progId", "Unrecognized")
    assert slides._groups(slide) == []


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


# Optional local fixture. CI never downloads third-party materials.
if directory := os.getenv("MOTORLEARN_DOC_FIXTURES"):

    def test_mit_slide_twelve_preserves_equation_frames():
        raw = (Path(directory) / "doc-mit-magnetic.pptx").read_bytes()
        assert (
            hashlib.sha256(raw).hexdigest()
            == "ecfb7aa460340ef7ca841afa3d0a4751a52ffe81c9b9587e41a932c54e76812d"
        )
        with ZipFile(BytesIO(raw)) as package:
            slide = slides._xml(package, "ppt/slides/slide12.xml")
        groups = slides._groups(slide)
        assert groups == [["23564"], ["23565"]]

        def equations(root):
            return [slides.ET.tostring(node) for node in root.iter(slides.P + "graphicFrame")]

        originals = equations(slide)
        assert len(originals) == 2
        for frame in slides._frames(slide, groups):
            assert equations(fromstring(frame)) == originals
