"""从同一 Markdown 正文生成带目录书签的中文 PDF 手册。"""

from html import escape
from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image,
    KeepTogether,
)

ROOT = Path(__file__).resolve().parents[1]
pdfmetrics.registerFont(
    TTFont("ManualCN", "C:/Windows/Fonts/simsun.ttc", subfontIndex=0)
)
pdfmetrics.registerFont(TTFont("ManualHead", "C:/Windows/Fonts/simhei.ttf"))
WIDTH = 170 * mm
styles = getSampleStyleSheet()
styles.add(
    ParagraphStyle(
        "CN",
        fontName="ManualCN",
        fontSize=10.2,
        leading=16.5,
        spaceAfter=7,
        wordWrap="CJK",
    )
)
styles.add(
    ParagraphStyle(
        "CNTitle",
        fontName="ManualHead",
        fontSize=23,
        leading=31,
        spaceAfter=17,
        textColor=colors.black,
    )
)
styles.add(
    ParagraphStyle(
        "CNH2",
        fontName="ManualHead",
        fontSize=15,
        leading=22,
        spaceBefore=19,
        spaceAfter=9,
        keepWithNext=True,
        textColor=colors.black,
    )
)
styles.add(
    ParagraphStyle(
        "CNH3",
        fontName="ManualHead",
        fontSize=11.5,
        leading=18,
        spaceBefore=10,
        spaceAfter=5,
        keepWithNext=True,
        textColor=colors.black,
    )
)
styles.add(
    ParagraphStyle(
        "CNCell", fontName="ManualCN", fontSize=9, leading=14, wordWrap="CJK"
    )
)
styles.add(
    ParagraphStyle(
        "CNHead",
        fontName="ManualHead",
        fontSize=9.2,
        leading=14,
        textColor=colors.white,
        wordWrap="CJK",
    )
)
styles.add(
    ParagraphStyle(
        "CNCaption",
        fontName="ManualCN",
        fontSize=9,
        leading=14,
        textColor=colors.HexColor("#53697d"),
        alignment=TA_CENTER,
        spaceAfter=12,
    )
)


class ManualDoc(SimpleDocTemplate):
    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and flowable.style.name == "CNH2":
            key = "section-" + str(self.seq.nextf("section"))
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(flowable.getPlainText(), key, 0, False)


def formatted(text):
    """用等价标记保留中文字体没有的数学负号与上下标。"""
    text = escape(text).replace("−", "-")
    for char, digit in [("₀", "0"), ("₁", "1"), ("₂", "2")]:
        text = text.replace(char, "<sub>" + digit + "</sub>")
    return text.replace("⁻³", "<super>-3</super>").replace("⁻", "<super>-</super>")


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("ManualCN", 9)
    canvas.setFillColor(colors.HexColor("#52687b"))
    canvas.drawRightString(190 * mm, 13 * mm, str(doc.page))
    canvas.restoreState()


def build():
    source = (ROOT / "docs/使用手册.md").read_text(encoding="utf-8")
    lines = source.splitlines()
    story = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if line.startswith("| "):
            rows = []
            while index < len(lines) and lines[index].strip().startswith("| "):
                rows.append(
                    [v.strip() for v in lines[index].strip().strip("|").split("|")]
                )
                index += 1
            count = len(rows[0])
            if count == 2:
                weights = [0.25, 0.75]
            elif count == 3:
                weights = [0.19, 0.43, 0.38]
            else:
                weights = [0.23, 0.35, 0.17, 0.25]
            contents = [[Paragraph(formatted(v), styles["CNHead"]) for v in rows[0]]]
            contents += [
                [Paragraph(formatted(v), styles["CNCell"]) for v in row]
                for row in rows[2:]
            ]
            table = Table(
                contents,
                colWidths=[WIDTH * w for w in weights],
                repeatRows=1,
                hAlign="LEFT",
            )
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#243d50")),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d9d9d9")),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                        ("TOPPADDING", (0, 0), (-1, -1), 7),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                        (
                            "ROWBACKGROUNDS",
                            (0, 1),
                            (-1, -1),
                            [colors.white, colors.HexColor("#f5f7f9")],
                        ),
                    ]
                )
            )
            story += [table, Spacer(1, 9)]
            continue
        if line.startswith("#"):
            match = re.match(r"(#+) (.*)", line)
            style = {1: "CNTitle", 2: "CNH2", 3: "CNH3"}[len(match[1])]
            story.append(Paragraph(formatted(match[2]), styles[style]))
        elif line.startswith("!["):
            match = re.match(r"!\[(.*?)\]\((.*?)\)", line)
            image = Image(str(ROOT / "docs" / match[2]))
            image.drawHeight = image.imageHeight * WIDTH / image.imageWidth
            image.drawWidth = WIDTH
            story.append(
                KeepTogether(
                    [
                        Spacer(1, 5),
                        image,
                        Spacer(1, 4),
                        Paragraph(escape(match[1]), styles["CNCaption"]),
                    ]
                )
            )
        elif line:
            story.append(Paragraph(formatted(line), styles["CN"]))
        index += 1
    output = ROOT / "docs/数字调制通信仿真平台使用手册.pdf"
    doc = ManualDoc(
        str(output),
        pagesize=(210 * mm, 297 * mm),
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=19 * mm,
        bottomMargin=20 * mm,
        title="数字调制通信仿真平台使用手册",
        author="",
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    print("PDF_BUILT", output)


if __name__ == "__main__":
    build()
