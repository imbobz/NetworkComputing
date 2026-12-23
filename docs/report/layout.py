"""Page layout, typography and flowable helpers of the report (ReportLab Platypus)."""

import os
from pathlib import Path

import matplotlib
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    Image,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

# Noto (serif body, sans headings) when installed; otherwise the DejaVu fonts that matplotlib
# bundles, so the report builds on any machine where its requirements are installed.
FONTS = {
    "Serif": ("NotoSerif-Regular.ttf", "DejaVuSerif.ttf"),
    "Serif-Bold": ("NotoSerif-Bold.ttf", "DejaVuSerif-Bold.ttf"),
    "Serif-Italic": ("NotoSerif-Italic.ttf", "DejaVuSerif-Italic.ttf"),
    "Serif-BoldItalic": ("NotoSerif-BoldItalic.ttf", "DejaVuSerif-BoldItalic.ttf"),
    "Sans": ("NotoSans-Regular.ttf", "DejaVuSans.ttf"),
    "Sans-Bold": ("NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf"),
    "Sans-Italic": ("NotoSans-Italic.ttf", "DejaVuSans-Oblique.ttf"),
    "Sans-Medium": ("NotoSans-Medium.ttf", "DejaVuSans.ttf"),
    "Mono": ("DejaVuSansMono.ttf", "DejaVuSansMono.ttf"),
    "Mono-Bold": ("DejaVuSansMono-Bold.ttf", "DejaVuSansMono-Bold.ttf"),
}
FONT_DIRS = [
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path.home() / ".local/share/fonts",
    Path.home() / ".fonts",
    Path("/Library/Fonts"),
    Path.home() / "Library/Fonts",
    Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
    Path(os.environ.get("LOCALAPPDATA", "~")) / "Microsoft/Windows/Fonts",
]
BUNDLED = Path(matplotlib.get_data_path()) / "fonts/ttf"


def find_font(filename: str) -> Path | None:
    for folder in FONT_DIRS:
        if folder.is_dir():
            match = next(folder.rglob(filename), None)
            if match:
                return match
    return None


for name, (preferred, fallback) in FONTS.items():
    path = find_font(preferred) or BUNDLED / fallback
    pdfmetrics.registerFont(TTFont(name, str(path)))
pdfmetrics.registerFontFamily("Serif", normal="Serif", bold="Serif-Bold", italic="Serif-Italic",
                              boldItalic="Serif-BoldItalic")  # fmt: skip
pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans-Italic",
                              boldItalic="Sans-Bold")  # fmt: skip
pdfmetrics.registerFontFamily("Mono", normal="Mono", bold="Mono-Bold", italic="Mono",
                              boldItalic="Mono-Bold")  # fmt: skip

INK = colors.HexColor("#1d2733")
MUTED = colors.HexColor("#5b6773")
ACCENT = colors.HexColor("#1f5fa8")
RULE = colors.HexColor("#c9d1d9")
SHADE = colors.HexColor("#f3f5f7")

PAGE_W, PAGE_H = A4
MARGIN_X = 22 * mm
TEXT_W = PAGE_W - 2 * MARGIN_X

S = {
    "body": ParagraphStyle("body", fontName="Serif", fontSize=10, leading=14.2, textColor=INK,
                           alignment=TA_JUSTIFY, spaceAfter=6),
    "h1": ParagraphStyle("h1", fontName="Sans-Bold", fontSize=15, leading=19, textColor=INK,
                         spaceBefore=6, spaceAfter=8),
    "h2": ParagraphStyle("h2", fontName="Sans-Bold", fontSize=11.5, leading=15, textColor=INK,
                         spaceBefore=10, spaceAfter=4),
    "h3": ParagraphStyle("h3", fontName="Sans-Bold", fontSize=10, leading=13, textColor=ACCENT,
                         spaceBefore=6, spaceAfter=2),
    "bullet": ParagraphStyle("bullet", fontName="Serif", fontSize=10, leading=14, textColor=INK,
                             leftIndent=14, bulletIndent=3, spaceAfter=2.5, alignment=TA_LEFT),
    "caption": ParagraphStyle("caption", fontName="Sans", fontSize=8, leading=10.5,
                              textColor=MUTED, alignment=TA_LEFT, spaceBefore=3, spaceAfter=10),
    "cell": ParagraphStyle("cell", fontName="Sans", fontSize=8, leading=10.4, textColor=INK),
    "cell_bold": ParagraphStyle("cell_bold", fontName="Sans-Bold", fontSize=8, leading=10.4,
                                textColor=INK),
    "head": ParagraphStyle("head", fontName="Sans-Bold", fontSize=8, leading=10.4,
                           textColor=colors.white),
    "code": ParagraphStyle("code", fontName="Mono", fontSize=7.6, leading=10, textColor=INK,
                           backColor=SHADE, borderPadding=(5, 6, 5, 6), leftIndent=6,
                           rightIndent=6, spaceBefore=4, spaceAfter=10),
    "abstract": ParagraphStyle("abstract", fontName="Serif", fontSize=9.6, leading=13.6,
                               textColor=INK, alignment=TA_JUSTIFY),
    "toc1": ParagraphStyle("toc1", fontName="Sans-Bold", fontSize=9.5, leading=14, leftIndent=0,
                           spaceBefore=3),
    "toc2": ParagraphStyle("toc2", fontName="Sans", fontSize=8.8, leading=11.5, leftIndent=18,
                           textColor=MUTED),
    "callout": ParagraphStyle("callout", fontName="Sans", fontSize=8.8, leading=12.4,
                              textColor=INK),
    "center": ParagraphStyle("center", fontName="Sans", fontSize=9, leading=12,
                             alignment=TA_CENTER, textColor=MUTED),
}  # fmt: skip


class Report(BaseDocTemplate):
    """A4 document with running header/footer and a two-level table of contents."""

    def __init__(self, path, title, short_title, **kwargs):
        super().__init__(path, pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X,
                         topMargin=24 * mm, bottomMargin=22 * mm, title=title, **kwargs)  # fmt: skip
        self.short_title = short_title
        frame = Frame(MARGIN_X, 22 * mm, TEXT_W, PAGE_H - 46 * mm, id="body",
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)  # fmt: skip
        self.addPageTemplates([
            PageTemplate("cover", [frame], onPage=lambda c, d: None),
            PageTemplate("main", [frame], onPage=self._decorate),
        ])  # fmt: skip

    def _decorate(self, canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.5)
        canvas.line(MARGIN_X, PAGE_H - 16 * mm, PAGE_W - MARGIN_X, PAGE_H - 16 * mm)
        canvas.setFont("Sans", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(MARGIN_X, PAGE_H - 14 * mm, self.short_title)
        canvas.drawRightString(
            PAGE_W - MARGIN_X, PAGE_H - 14 * mm, "Network Computing — Project report"
        )
        canvas.line(MARGIN_X, 15 * mm, PAGE_W - MARGIN_X, 15 * mm)
        canvas.drawRightString(PAGE_W - MARGIN_X, 10.5 * mm, str(canvas.getPageNumber()))
        canvas.restoreState()

    def afterFlowable(self, flowable):
        level = getattr(flowable, "toc_level", None)
        if level is not None:
            key = f"h{id(flowable)}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(flowable.toc_text, key, level=level, closed=level > 0)
            self.notify("TOCEntry", (level, flowable.toc_text, self.page, key))


class Builder:
    """Collects flowables; numbers sections, figures and tables automatically."""

    def __init__(self):
        self.story = []
        self.section = [0, 0]
        self.figures = 0
        self.tables = 0

    # --- structure -----------------------------------------------------------------------
    def h1(self, text, numbered=True):
        if numbered:
            self.section = [self.section[0] + 1, 0]
            text = f"{self.section[0]}&nbsp;&nbsp;{text}"
        p = Paragraph(text, S["h1"])
        p.toc_level, p.toc_text = 0, text.replace("&nbsp;", " ")
        self.story += [CondPageBreak(60 * mm), p]

    def h2(self, text):
        self.section[1] += 1
        label = f"{self.section[0]}.{self.section[1]}&nbsp;&nbsp;{text}"
        p = Paragraph(label, S["h2"])
        p.toc_level, p.toc_text = 1, label.replace("&nbsp;", " ")
        self.story += [CondPageBreak(35 * mm), p]

    def h3(self, text):
        self.story += [CondPageBreak(30 * mm), Paragraph(text, S["h3"])]

    def p(self, text, style="body"):
        self.story.append(Paragraph(text, S[style]))

    def bullets(self, items, numbered=False):
        for i, item in enumerate(items, 1):
            bullet = f"{i}." if numbered else "•"
            self.story.append(Paragraph(item, S["bullet"], bulletText=bullet))
        self.story.append(Spacer(1, 4))

    def code(self, text):
        self.story.append(Preformatted(text.strip("\n"), S["code"]))

    def space(self, height=6):
        self.story.append(Spacer(1, height))

    # --- floats ----------------------------------------------------------------------------
    def figure(self, flowable, caption):
        self.figures += 1
        cap = Paragraph(f"<b>Figure {self.figures}.</b> {caption}", S["caption"])
        self.story.append(KeepTogether([Spacer(1, 4), flowable, cap]))
        return self.figures

    def image(self, path, caption, width=TEXT_W):
        from reportlab.lib.utils import ImageReader

        w, h = ImageReader(str(path)).getSize()
        return self.figure(Image(str(path), width=width, height=width * h / w), caption)

    def drawing(self, drawing, caption):
        scale = min(1.0, TEXT_W / drawing.width)
        drawing.scale(scale, scale)
        drawing.width *= scale
        drawing.height *= scale
        drawing.hAlign = "CENTER"
        return self.figure(drawing, caption)

    def table(self, header, rows, widths, caption, align_right=(), bold_first=False, zebra=True):
        self.tables += 1
        fractions = [w / sum(widths) for w in widths]
        cols = [f * TEXT_W for f in fractions]

        def cell(value, column, row_index):
            style = S["cell_bold"] if bold_first and column == 0 else S["cell"]
            if column in align_right:
                style = ParagraphStyle("r", parent=style, alignment=2)
            return Paragraph(str(value), style)

        data = [[Paragraph(h, S["head"] if i not in align_right else
                           ParagraphStyle("hr", parent=S["head"], alignment=2))
                 for i, h in enumerate(header)]]  # fmt: skip
        data += [[cell(v, c, r) for c, v in enumerate(row)] for r, row in enumerate(rows)]
        table = Table(data, colWidths=cols, repeatRows=1)
        commands = [
            ("BACKGROUND", (0, 0), (-1, 0), INK),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3.2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
            ("LEFTPADDING", (0, 0), (-1, -1), 4.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4.5),
            ("LINEBELOW", (0, -1), (-1, -1), 0.6, RULE),
        ]
        if zebra:
            for r in range(1, len(data)):
                if r % 2 == 0:
                    commands.append(("BACKGROUND", (0, r), (-1, r), SHADE))
        table.setStyle(TableStyle(commands))
        cap = Paragraph(f"<b>Table {self.tables}.</b> {caption}", S["caption"])
        self.story.append(Spacer(1, 4))
        if len(rows) <= 7:
            self.story.append(KeepTogether([table, cap]))
        else:
            self.story += [table, cap]
        return self.tables

    def callout(self, title, text, color=ACCENT):
        content = Paragraph(f"<font name='Sans-Bold' color='{color.hexval().replace('0x', '#')}'>"
                            f"{title}</font><br/>{text}", S["callout"])  # fmt: skip
        box = Table([[content]], colWidths=[TEXT_W])
        box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), SHADE),
            ("LINEBEFORE", (0, 0), (0, -1), 2.2, color),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))  # fmt: skip
        self.story += [Spacer(1, 3), box, Spacer(1, 8)]

    def toc(self):
        toc = TableOfContents()
        toc.levelStyles = [S["toc1"], S["toc2"]]
        toc.dotsMinLevel = 0
        self.story.append(toc)
