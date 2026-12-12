"""Build synthetic fixtures. No production data is read."""

from pathlib import Path

from docx import Document
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from reportlab.pdfgen.canvas import Canvas

from workers.run import ffmpeg, run


def generate(folder):
    folder.mkdir(exist_ok=True, parents=True)
    deck = Presentation()
    for text in ["MotorLearn | Nameplate", "Voltage and frequency"]:
        slide = deck.slides.add_slide(deck.slide_layouts[0])
        slide.shapes.title.text = text
    deck.save(folder / "motor.pptx")
    doc = Document()
    doc.add_heading("MotorLearn test")
    doc.add_paragraph("Document preview")
    doc.save(folder / "motor.docx")
    book = Workbook()
    book.active.append(["Training", "Sample"])
    book.save(folder / "motor.xlsx")
    for extension in ("ppt", "doc", "xls"):
        run(
            "soffice",
            "--headless",
            "--convert-to",
            extension,
            "--outdir",
            folder,
            folder / ("motor." + extension + "x"),
        )
    pdf = Canvas(str(folder / "motor.pdf"))
    pdf.drawString(50, 650, "Synthetic Training Document")
    pdf.save()
    Image.new("RGB", (160, 100), "navy").save(folder / "motor.png")
    (folder / "motor.txt").write_text("样例课件：阅读铭牌时同时核对额定电压及频率。", encoding="utf8")
    for ext in ["mp4", "mov", "mkv"]:
        run(
            ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=duration=3:size=320x180:rate=15",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=3",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            folder / f"motor.{ext}",
        )
    run(ffmpeg(), "-y", "-f", "lavfi", "-i", "sine=duration=2", folder / "motor.wav")


if __name__ == "__main__":
    generate(Path(".local/samples"))
