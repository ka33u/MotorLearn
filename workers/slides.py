"""Render bounded PPTX click builds without running a slide show or its scripts."""

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from defusedxml.ElementTree import fromstring
from PIL import Image

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
MIME = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
TIMING_TAGS = {
    P + tag
    for tag in (
        "timing tnLst par seq cTn childTnLst stCondLst cond tn prevCondLst nextCondLst "
        "set animEffect cBhvr tgtEl spTgt sldTgt attrNameLst attrName to strVal bldLst bldP"
    ).split()
}
MAX_STEPS = 10
MAX_FRAMES = 48  # Includes a final reference image per page.
LIMIT = 1024 * 1024


def _shape_id(shape):
    return shape.find("./*/" + P + "cNvPr")


def _target(effect):
    """Only an entrance that reveals one whole shape can be reproduced safely."""
    if effect.get("presetClass") != "entr" or effect.get("autoRev", "0") != "0":
        return None
    targets = effect.findall(".//" + P + "spTgt")
    ids = {t.get("spid") for t in targets}
    if len(ids) != 1 or any(len(t) for t in targets):
        return None
    behaviors = effect.find(P + "childTnLst")
    if behaviors is None or not len(behaviors):
        return None
    for item in behaviors:
        spid = item.find(P + "cBhvr/" + P + "tgtEl/" + P + "spTgt")
        if spid is None or spid.get("spid") not in ids:
            return None
        if item.tag == P + "set":
            attribute = item.find(".//" + P + "attrName")
            val = item.find(P + "to/" + P + "strVal")
            if (
                attribute is None
                or attribute.text != "style.visibility"
                or val is None
                or val.get("val") != "visible"
            ):
                return None
        elif item.tag != P + "animEffect" or item.get("transition") != "in":
            return None
    return ids.pop()


def _unambiguous_ids(tree):
    ids = [node.get("id", "") for node in tree.iter(P + "cNvPr")]
    if any(not re.fullmatch(r"0|[1-9][0-9]*", value) for value in ids):
        return False
    if len(set(ids)) == len(ids):
        return True
    # Some legacy equations use id=0 for each nested fallback bitmap. These previews
    # are never click targets. Leave the enclosing frame and its XML untouched.
    previews = tree.findall(
        "./p:graphicFrame/a:graphic/a:graphicData[@uri='http://schemas.openxmlformats.org/presentationml/2006/ole']"
        "/mc:AlternateContent/mc:Fallback/p:oleObj[@progId='Equation.3'][p:embed]"
        "/p:pic/p:nvPicPr/p:cNvPr[@id='0']",
        {"p": P[1:-1], "a": A[1:-1], "mc": MC[1:-1]},
    )
    return (
        len(previews) >= 2
        and ids.count("0") == len(previews)
        and len(set(ids)) == len(ids) - len(previews) + 1
    )


def _groups(slide):
    tree = slide.find(P + "cSld/" + P + "spTree")
    timeline = slide.find(P + "timing")
    if tree is None or timeline is None:
        return []
    if any(e.tag not in TIMING_TAGS for e in timeline.iter()):
        return []
    if any(e.get("build", "allAtOnce") != "allAtOnce" for e in timeline.iter(P + "bldP")):
        return []
    if any(
        e.tag.rsplit("}", 1)[-1]
        in {
            "video",
            "audio",
            "media",
            "audioFile",
            "videoFile",
            "transition",
            "cmd",
            "animMotion",
            "animRot",
            "animScale",
            "animClr",
            "anim",
            "txEl",
            "hlinkClick",
            "hlinkHover",
        }
        for e in slide.iter()
    ):
        return []
    if not _unambiguous_ids(tree):
        return []
    # Reject even indirect references to the zero placeholder, including build lists.
    if any(
        not re.fullmatch(r"[1-9][0-9]*", node.get("spid", ""))
        for node in timeline.iter()
        if node.tag in {P + "spTgt", P + "bldP"}
    ):
        return []
    shapes = {}
    for shape in tree:
        if shape.tag not in {P + "sp", P + "pic", P + "grpSp", P + "cxnSp"}:
            continue
        identity = _shape_id(shape)
        if identity is None or identity.get("id") in shapes:
            return []
        if identity.get("hidden", "0") not in ("0", "false"):
            continue
        shapes[identity.get("id")] = shape
    nodes = list(timeline.iter(P + "cTn"))
    sequences = [e for e in nodes if e.get("nodeType") == "mainSeq"]
    if len(sequences) != 1 or any(
        e.get("nodeType")
        not in {None, "tmRoot", "mainSeq", "clickPar", "withGroup", "clickEffect", "withEffect"}
        or e.get("repeatCount")
        or e.get("repeatDur")
        or e.get("autoRev", "0") != "0"
        for e in nodes
    ):
        return []
    result, seen = [], set()
    sequence = sequences[0]
    blocks = sequence.findall("./" + P + "childTnLst/" + P + "par/" + P + "cTn")
    for index, block in enumerate(blocks):
        if block.get("nodeType") not in {"clickPar", None}:
            return []
        effects = [e for e in block.iter(P + "cTn") if e.get("presetClass")]
        if not effects:
            return []
        conditions = block.findall("./" + P + "stCondLst/" + P + "cond")
        automatic = index == 0 and any(
            c.get("evt") == "onBegin"
            and c.get("delay") == "0"
            and c.find(P + "tn") is not None
            and c.find(P + "tn").get("val") == sequence.get("id")
            for c in conditions
        )
        if any(
            c not in conditions and (c.get("evt") or c.get("delay", "0") != "0")
            for c in block.iter(P + "cond")
        ):
            return []
        if len(conditions) != 1 + int(automatic) or not any(
            c.get("delay") == "indefinite" and not c.get("evt") and not len(c) for c in conditions
        ):
            return []
        step = []
        for j, effect in enumerate(effects):
            if effect.get("nodeType") != ("withEffect" if j or automatic else "clickEffect"):
                return []
            target = _target(effect)
            if target is None or target not in shapes or target in seen:
                return []
            seen.add(target)
            step.append(target)
        if not automatic:
            result.append(step)
    if any(el.get("spid") not in seen for el in timeline.iter(P + "bldP")):
        return []
    if any(
        el.get("id") in seen or not re.fullmatch(r"[1-9][0-9]*", el.get("id", ""))
        for el in tree.iter()
        if el.tag.endswith(("}stCxn", "}endCxn"))
    ):
        return []
    if len(result) > MAX_STEPS or len(seen) != sum(bool(e.get("presetClass")) for e in nodes):
        return []
    return result


def _xml(z, path):
    if z.getinfo(path).file_size > LIMIT:
        raise ValueError("演示文件结构过大")
    return fromstring(z.read(path), forbid_dtd=True)


def _encode(element):
    if element.tag in {CT + "Types", PKG + "Relationships"}:
        ET.register_namespace("", element.tag[1:].split("}")[0])
    return ET.tostring(element, encoding="utf-8", xml_declaration=True)


def _frames(slide, groups):
    """Work backwards from a control slide. Keep object coordinates and z-order."""
    slide.remove(slide.find(P + "timing"))
    tree = slide.find(P + "cSld/" + P + "spTree")
    frames = [_encode(slide)]
    for targets in reversed(groups):
        for shape in list(tree):
            node = _shape_id(shape)
            if node is not None and node.get("id") in targets:
                tree.remove(shape)
        frames.append(_encode(slide))
    return frames[::-1]


def _prepare(source, output, pages, animated=None):
    """Build one temporary deck with only the selected pages and their click states."""
    for ns, namespace in [
        ("p", P),
        ("r", R),
        ("a", A),
    ]:
        ET.register_namespace(ns, namespace[1:-1])
    with ZipFile(source) as z:
        if (
            pages > 250
            or len(set(z.namelist())) != len(z.infolist())
            or sum(f.file_size for f in z.infolist()) > 96 * LIMIT
        ):
            return {}
        manifest = _xml(z, "[Content_Types].xml")
        if any(
            "macroenabled" in e.get("ContentType", "").lower()
            or "vba" in e.get("ContentType", "").lower()
            for e in manifest
        ):
            return {}
        deck = _xml(z, "ppt/presentation.xml")
        refs = _xml(z, "ppt/_rels/presentation.xml.rels")
        slides = deck.find(P + "sldIdLst")
        rels = {e.get("Id"): e.get("Target") for e in refs if e.get("Type") == SLIDE}
        if slides is None or len(slides) != pages or len(rels) != pages:
            return {}
        paths = [rels[node.get(R + "id")] for node in slides]
        if len(set(paths)) != pages:
            return {}
        # Reject externally linked media and embedded scripts. Hyperlinks are never played.
        if any(
            r.get("TargetMode") == "External" and not r.get("Type", "").endswith("/hyperlink")
            for path in z.namelist()
            if path.endswith(".rels")
            for r in _xml(z, path)
        ):
            return {}
        for r in list(refs):
            if r.get("Type") == SLIDE:
                refs.remove(r)
        slides.clear()
        counts, changes = {}, {}
        for page, rel in enumerate(paths, 1):
            if not re.fullmatch(r"slides/slide[1-9]\d*\.xml", rel):
                return {}
            slide = _xml(z, "ppt/" + rel)
            if slide.get("show", "1") in ("0", "false"):
                return {}
            if animated is not None and any(
                element.tag.rsplit("}", 1)[-1].startswith("anim")
                or element.tag in {P + "audio", P + "video", P + "transition", P + "set"}
                for element in slide.iter()
            ):
                animated.append(str(page))
            groups = _groups(slide)
            if not groups or len(slides) + len(groups) + 1 > MAX_FRAMES:
                continue
            counts[str(page)] = len(groups)
            original_rels = "ppt/slides/_rels/" + rel.split("/")[-1] + ".rels"
            for data in _frames(slide, groups):
                index = len(slides) + 1
                rid = f"mlBuild{index}"
                name = f"mlBuild{index}.xml"
                if "ppt/slides/" + name in z.namelist() or any(e.get("Id") == rid for e in refs):
                    return {}
                ET.SubElement(slides, P + "sldId", {"id": str(255 + index), R + "id": rid})
                ET.SubElement(refs, PKG + "Relationship", Id=rid, Type=SLIDE, Target="slides/" + name)
                ET.SubElement(
                    manifest, CT + "Override", PartName="/ppt/slides/" + name, ContentType=MIME
                )
                changes["ppt/slides/" + name] = data
                if original_rels in z.namelist():
                    changes["ppt/slides/_rels/" + name + ".rels"] = z.read(original_rels)
        if not counts or sum(map(len, changes.values())) > 32 * LIMIT:
            return {}
        changes.update(
            {
                "[Content_Types].xml": _encode(manifest),
                "ppt/presentation.xml": _encode(deck),
                "ppt/_rels/presentation.xml.rels": _encode(refs),
            }
        )
        with ZipFile(output, "w", ZIP_DEFLATED, compresslevel=2) as result:
            for item in z.infolist():
                if item.filename not in changes:
                    with z.open(item) as a, result.open(item.filename, "w") as b:
                        shutil.copyfileobj(a, b)
            for name, content in changes.items():
                result.writestr(name, content)
        return counts


def _pixels(path):
    with Image.open(path) as image:
        if image.format != "PNG" or max(image.size) > 1600:
            raise ValueError("分步预览尺寸异常")
        return image.size, hashlib.sha256(image.convert("RGB").tobytes()).digest()


def render_steps(tmp, pages, run):
    """Never let a failed optional conversion block the ordinary PDF."""
    result = tmp / "plan.json"
    run(tmp, "分步解析", 25, sys.executable, "-I", "-B", Path(__file__).resolve(), tmp, str(pages))
    counts, animated = json.loads(result.read_text(encoding="utf-8"))
    if not counts:
        return {}, animated
    run(
        tmp,
        "分步渲染",
        100,
        shutil.which("soffice") or "libreoffice",
        "-env:UserInstallation=" + (tmp / "profile").as_uri(),
        "--headless",
        "--norestore",
        "--convert-to",
        "pdf",
        "--outdir",
        tmp,
        tmp / "builds.pptx",
    )
    args = ["pdftoppm", "-scale-to", "1600", "-png"]
    run(tmp, "生成分步图", 90, *args, tmp / "builds.pdf", tmp / "frame")
    frames = sorted(tmp.glob("frame-*.png"), key=lambda f: int(f.stem.split("-")[1]))
    if len(frames) != sum(counts.values()) + len(counts):
        return {}, animated
    offset, passed = 0, {}
    for page, count in counts.items():
        block = frames[offset : offset + count + 1]
        offset += len(block)
        # A control page rendered through the same path must match the unmodified final slide.
        run(
            tmp,
            "校验分步图",
            10,
            *args,
            "-f",
            page,
            "-l",
            page,
            "-singlefile",
            tmp / "preview.pdf",
            tmp / "check",
        )
        full = _pixels(tmp / "check.png")
        states = [_pixels(path) for path in block]
        if (
            full != states[-1]
            or any(size != full[0] for size, _ in states)
            or len(set(states)) != len(states)
        ):
            continue
        for i, path in enumerate(block[:-1]):
            path.replace(tmp / f"step-{page}-{i}.png")
        passed[page] = count
    return passed, [page for page in animated if page not in passed]


if __name__ == "__main__":
    if sys.platform.startswith("linux"):
        import resource

        for name, cap in [(resource.RLIMIT_AS, 768 * LIMIT), (resource.RLIMIT_CPU, 20)]:
            soft, hard = resource.getrlimit(name)
            if soft == resource.RLIM_INFINITY or soft > cap:
                resource.setrlimit(name, (cap, hard))
    folder = Path(sys.argv[1])
    animated = []
    plan = _prepare(folder / "preview.pptx", folder / "builds.pptx", int(sys.argv[2]), animated)
    (folder / "plan.json").write_text(json.dumps([plan, animated]), encoding="utf8")
