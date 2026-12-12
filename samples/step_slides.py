"""Two synthetic training slides with explicit PowerPoint click groups."""

from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def _timing(groups):
    root = Element(P + "timing")
    ids = iter(range(1, 1000))

    def child(el, name, **attrs):
        return SubElement(el, P + name, attrs)

    def time(el, **attrs):
        return child(el, "cTn", id=str(next(ids)), **attrs)

    def group(el, kind, delay="0"):
        node = time(child(el, "par"), nodeType=kind, fill="hold")
        child(child(node, "stCondLst"), "cond", delay=delay)
        return child(node, "childTnLst")

    start = time(
        child(child(root, "tnLst"), "par"), nodeType="tmRoot", dur="indefinite", restart="never"
    )
    sequence = child(child(start, "childTnLst"), "seq", concurrent="1", nextAc="seek")
    main = child(time(sequence, nodeType="mainSeq", dur="indefinite"), "childTnLst")
    for shapes in groups:
        current = group(group(main, "clickPar", "indefinite"), "withGroup")
        for i, shape in enumerate(shapes):
            effect = time(
                child(current, "par"),
                nodeType="clickEffect" if not i else "withEffect",
                presetID="1",
                presetClass="entr",
                presetSubtype="0",
                fill="hold",
            )
            child(child(effect, "stCondLst"), "cond", delay="0")
            action = child(child(effect, "childTnLst"), "set")
            behavior = child(action, "cBhvr")
            child(child(time(behavior, dur="1", fill="hold"), "stCondLst"), "cond", delay="0")
            child(child(behavior, "tgtEl"), "spTgt", spid=str(shape.shape_id))
            child(child(behavior, "attrNameLst"), "attrName").text = "style.visibility"
            child(child(action, "to"), "strVal", val="visible")
    for tag, event in [("prevCondLst", "onPrev"), ("nextCondLst", "onNext")]:
        cond = child(child(sequence, tag), "cond", evt=event, delay="0")
        child(child(cond, "tgtEl"), "sldTgt")
    return etree.fromstring(tostring(root))


def make_deck():
    deck = Presentation()
    deck.slide_width = Inches(12)
    deck.slide_height = Inches(6.75)

    def label(slide, title, y, color, width=10.4, x=0.8, size=25):
        box = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(width), Inches(1.15)
        )
        box.fill.solid()
        box.fill.fore_color.rgb = RGBColor.from_string(color)
        box.line.fill.background()
        p = box.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        p.text = title
        p.font.size = Pt(size)
        p.font.bold = True
        p.font.color.rgb = RGBColor(255, 255, 255)
        return box

    slide = deck.slides.add_slide(deck.slide_layouts[6])
    label(slide, "电机铭牌  ·  先找出两个额定参数", 0.65, "132D50", size=29)
    voltage = label(slide, "额定电压", 2.55, "1459CA", 3.3)
    value = label(slide, "380 V", 2.55, "1459CA", 6.95, 4.25)
    frequency = label(slide, "额定频率       50 Hz", 4.4, "007B68")
    slide._element.append(_timing([[voltage, value], [frequency]]))
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    label(slide, "复习  ·  单位与参数", 0.65, "132D50", size=29)
    label(slide, "V 是电压单位，Hz 是频率单位", 2.55, "1459CA")
    label(slide, "练习  ·  回到上一页，分别读出两个数值", 4.4, "007B68", size=21)
    return deck


if __name__ == "__main__":
    folder = Path(".local/samples")
    folder.mkdir(parents=True, exist_ok=True)
    make_deck().save(folder / "step-slides.pptx")
