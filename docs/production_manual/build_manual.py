"""
Build Production_Module_User_Manual.pdf from Production_Module_User_Manual.md.

    venv/bin/python docs/production_manual/build_manual.py

Only reportlab is needed. The Markdown is a small, fixed subset:

    ---front matter (title, subtitle, version, date)---
    # Chapter            (new page, in the table of contents and PDF outline)
    ## Section
    paragraphs with **bold**, *italic* and `code`
    - bullets / 1. numbered lists
    | pipe | tables |   (first row is the header; a row whose first cell is
                         **bold** is drawn as a total row)
    > **Tip:** / **Note:** / **Warning:** ...   (callout boxes)
    <!-- diagram:NAME -->                      (a drawing, see DIAGRAMS)

Fonts: the rupee sign needs a Unicode font. The script looks for DejaVu Sans
(Linux, matplotlib) and then Helvetica Neue (macOS). If none is found it falls
back to Helvetica and prints "Rs." for the rupee sign.
"""

import glob
import os
import re
import sys
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, CondPageBreak, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
    Spacer, Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "Production_Module_User_Manual.md")
TARGET = os.path.join(HERE, "Production_Module_User_Manual.pdf")

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
BODY_W = PAGE_W - 2 * MARGIN

INK = colors.HexColor("#1f2937")
MUTED = colors.HexColor("#6b7280")
BRAND = colors.HexColor("#3730a3")      # indigo, as in the app
BRAND_LIGHT = colors.HexColor("#eef2ff")
LINE = colors.HexColor("#d1d5db")
ZEBRA = colors.HexColor("#f9fafb")
TOTAL_FILL = colors.HexColor("#e0e7ff")

CALLOUTS = {
    "tip": ("Tip", colors.HexColor("#ecfdf5"), colors.HexColor("#059669")),
    "note": ("Note", colors.HexColor("#eff6ff"), colors.HexColor("#2563eb")),
    "warning": ("Warning", colors.HexColor("#fff7ed"), colors.HexColor("#ea580c")),
}


# --------------------------------------------------------------------------
# Fonts
# --------------------------------------------------------------------------

FONT = {"regular": "Helvetica", "bold": "Helvetica-Bold", "italic": "Helvetica-Oblique",
        "bolditalic": "Helvetica-BoldOblique", "mono": "Courier"}
GLYPHS = None          # set of code points the body font can draw, None = Helvetica (Latin-1)


def _has_rupee(path, index=0):
    try:
        face = TTFont("probe", path, subfontIndex=index).face
    except Exception:
        return None
    return face if 0x20B9 in face.charToGlyph else None


def register_fonts():
    """Use DejaVu Sans or Helvetica Neue when available (both have the rupee sign)."""
    global GLYPHS
    roots = ["/usr/share/fonts", "/usr/local/share/fonts", "/Library/Fonts", "/System/Library/Fonts",
             os.path.expanduser("~/Library/Fonts"), os.path.expanduser("~/.fonts"), sys.prefix]
    for root in roots:
        hits = glob.glob(os.path.join(root, "**", "DejaVuSans.ttf"), recursive=True)
        if not hits:
            continue
        folder = os.path.dirname(hits[0])
        files = {"regular": "DejaVuSans.ttf", "bold": "DejaVuSans-Bold.ttf",
                 "italic": "DejaVuSans-Oblique.ttf", "bolditalic": "DejaVuSans-BoldOblique.ttf"}
        if all(os.path.exists(os.path.join(folder, f)) for f in files.values()):
            face = _has_rupee(hits[0])
            if face is not None:
                for style, name in files.items():
                    pdfmetrics.registerFont(TTFont(f"Lekha-{style}", os.path.join(folder, name)))
                _family(face)
                return "DejaVu Sans"
    ttc = "/System/Library/Fonts/HelveticaNeue.ttc"
    if os.path.exists(ttc):
        face = _has_rupee(ttc, 0)
        if face is not None:
            for style, index in (("regular", 0), ("bold", 1), ("italic", 2), ("bolditalic", 3)):
                pdfmetrics.registerFont(TTFont(f"Lekha-{style}", ttc, subfontIndex=index))
            _family(face)
            return "Helvetica Neue"
    GLYPHS = None
    return "Helvetica (no rupee sign: Rs. is used)"


def _family(face):
    global GLYPHS
    from reportlab.lib.fonts import addMapping

    for style in ("regular", "bold", "italic", "bolditalic"):
        FONT[style] = f"Lekha-{style}"
    addMapping("Lekha-regular", 0, 0, "Lekha-regular")
    addMapping("Lekha-regular", 1, 0, "Lekha-bold")
    addMapping("Lekha-regular", 0, 1, "Lekha-italic")
    addMapping("Lekha-regular", 1, 1, "Lekha-bolditalic")
    GLYPHS = set(face.charToGlyph)


# Characters the chosen font may not have, and what to print instead.
FALLBACK = {"→": "\u203a", "\u203a": "->", "←": "<-", "✓": "yes", "✕": "x", "✖": "x", "🗑": "[bin]", "✏️": "", "▶️": "", "✅": "",
            "📦": "", "🏭": "", "₹": "Rs.", "−": "-", "–": "-", "—": "-", "×": "x", "÷": "/", "…": "...",
            "“": '"', "”": '"', "‘": "'", "’": "'", "·": "-", "•": "-", "️": ""}


def clean(text):
    """Replace every character the body font cannot draw."""
    out = []
    for ch in text:
        code = ord(ch)
        ok = (code < 256) if GLYPHS is None else (code in GLYPHS or code < 32)
        if ok:
            out.append(ch)
        elif ch in FALLBACK:
            out.append(clean(FALLBACK[ch]) if FALLBACK[ch] != ch else "?")
        elif code > 0xFFFF or 0x2600 <= code <= 0x27BF:
            continue                                  # emoji and symbols: drop
        else:
            out.append("?")
    return "".join(out)


# --------------------------------------------------------------------------
# Styles
# --------------------------------------------------------------------------

def styles():
    base = dict(fontName=FONT["regular"], textColor=INK)
    return {
        "body": ParagraphStyle("body", fontSize=10, leading=14, spaceAfter=6, **base),
        "bullet": ParagraphStyle("bullet", fontSize=10, leading=14, spaceAfter=2, leftIndent=14, bulletIndent=4,
                                 **base),
        "h1": ParagraphStyle("h1", fontName=FONT["bold"], fontSize=20, leading=25, textColor=BRAND, spaceAfter=10),
        "h2": ParagraphStyle("h2", fontName=FONT["bold"], fontSize=13.5, leading=18, textColor=BRAND, spaceBefore=12,
                             spaceAfter=6),
        "cell": ParagraphStyle("cell", fontSize=8.5, leading=11, **base),
        "cell_small": ParagraphStyle("cell_small", fontSize=7.3, leading=9.2, **base),
        "head": ParagraphStyle("head", fontName=FONT["bold"], fontSize=8.5, leading=11, textColor=colors.white),
        "head_small": ParagraphStyle("head_small", fontName=FONT["bold"], fontSize=7.3, leading=9.2,
                                     textColor=colors.white),
        "callout": ParagraphStyle("callout", fontSize=9.5, leading=13.5, **base),
        "toc0": ParagraphStyle("toc0", fontName=FONT["bold"], fontSize=11, leading=16, spaceBefore=6, textColor=INK),
        "toc1": ParagraphStyle("toc1", fontName=FONT["regular"], fontSize=9.5, leading=13, leftIndent=16,
                               textColor=INK),
        "caption": ParagraphStyle("caption", fontSize=8.5, leading=11, textColor=MUTED, alignment=TA_CENTER,
                                  spaceAfter=8, fontName=FONT["italic"]),
    }


# --------------------------------------------------------------------------
# Inline markdown
# --------------------------------------------------------------------------

def inline(text):
    text = escape(clean(text))
    text = re.sub(r"`([^`]+)`", lambda m: f'<font name="{FONT["mono"]}">{m.group(1)}</font>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", text)
    return text


# --------------------------------------------------------------------------
# Diagrams
# --------------------------------------------------------------------------

def _box(d, x, y, w, h, text, fill, stroke=None, color=INK, size=8):
    d.add(Rect(x, y, w, h, rx=4, ry=4, fillColor=fill, strokeColor=stroke or fill, strokeWidth=0.8))
    lines = text.split("\n")
    top = y + h / 2 + (len(lines) - 1) * (size + 1) / 2 - size / 3
    for i, line in enumerate(lines):
        d.add(String(x + w / 2, top - i * (size + 1), clean(line), fontName=FONT["bold"], fontSize=size,
                     fillColor=color, textAnchor="middle"))


def _arrow(d, x1, y1, x2, y2, color=MUTED):
    d.add(Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=1.2))
    import math

    angle = math.atan2(y2 - y1, x2 - x1)
    size = 5
    left = (x2 - size * math.cos(angle - 0.45), y2 - size * math.sin(angle - 0.45))
    right = (x2 - size * math.cos(angle + 0.45), y2 - size * math.sin(angle + 0.45))
    d.add(Polygon([x2, y2, left[0], left[1], right[0], right[1]], fillColor=color, strokeColor=color))


def diagram_flow():
    steps = ["Purchase\n(paddy, raw dal,\nempty bags)", "Raw material\nstock lots", "Production\nbatch",
             "Outputs:\nmain products +\nby-products", "Packing\nbatch\n(optional)", "Sale\n(profit at\nproduction cost)"]
    n = len(steps)
    gap = 9
    w = (BODY_W - gap * (n - 1)) / n
    h = 46
    d = Drawing(BODY_W, h + 20)
    fills = [colors.HexColor(c) for c in ("#e0e7ff", "#dbeafe", "#3730a3", "#dcfce7", "#fef3c7", "#fce7f3")]
    for i, step in enumerate(steps):
        x = i * (w + gap)
        _box(d, x, 12, w, h, step, fills[i], color=colors.white if i == 2 else INK, size=7.4)
        if i < n - 1:
            _arrow(d, x + w + 1, 12 + h / 2, x + w + gap - 1, 12 + h / 2)
    d.add(String(BODY_W / 2, 0, clean("Stock goes out at landed cost; outputs come in carrying their share of the cost."),
                 fontName=FONT["italic"], fontSize=7.5, fillColor=MUTED, textAnchor="middle"))
    return d


def diagram_status():
    d = Drawing(BODY_W, 124)
    w, h = 104, 30
    y_top = 72
    xs = [0, (BODY_W - w) / 2, BODY_W - w]
    labels = [("Draft", "#fed7aa"), ("In progress", "#bfdbfe"), ("Completed", "#bbf7d0")]
    for x, (label, fill) in zip(xs, labels):
        _box(d, x, y_top, w, h, label, colors.HexColor(fill), size=9.5)
    _arrow(d, xs[0] + w + 2, y_top + h / 2, xs[1] - 2, y_top + h / 2)
    d.add(String((xs[0] + w + xs[1]) / 2, y_top + h / 2 + 5, "Start", fontName=FONT["regular"], fontSize=7.5,
                 fillColor=MUTED, textAnchor="middle"))
    _arrow(d, xs[1] + w + 2, y_top + h / 2, xs[2] - 2, y_top + h / 2)
    d.add(String((xs[1] + w + xs[2]) / 2, y_top + h / 2 + 5, "Complete batch", fontName=FONT["regular"],
                 fontSize=7.5, fillColor=MUTED, textAnchor="middle"))
    # Draft -> Completed directly (curve drawn as three segments over the top)
    top = y_top + h + 9
    d.add(Line(xs[0] + w / 2, y_top + h, xs[0] + w / 2, top, strokeColor=MUTED, strokeWidth=0.8,
               strokeDashArray=[2, 2]))
    d.add(Line(xs[0] + w / 2, top, xs[2] + w / 2, top, strokeColor=MUTED, strokeWidth=0.8, strokeDashArray=[2, 2]))
    _arrow(d, xs[2] + w / 2, top, xs[2] + w / 2, y_top + h + 1)
    d.add(String(BODY_W / 2, top + 4, "Complete batch straight from Draft (Start is optional)",
                 fontName=FONT["regular"], fontSize=7, fillColor=MUTED, textAnchor="middle"))
    cx = (BODY_W - w) / 2
    _box(d, cx, 4, w, h, "Cancelled", colors.HexColor("#e5e7eb"), size=9.5)
    for x in xs:
        _arrow(d, x + w / 2, y_top - 2, cx + w / 2 + (x - xs[1]) * 0.25, 4 + h + 2)
    d.add(String(BODY_W - 2, 18, clean("Cancel of a completed batch puts the stock back,"), fontName=FONT["italic"],
                 fontSize=7, fillColor=MUTED, textAnchor="end"))
    d.add(String(BODY_W - 2, 9, clean("refused once any output is sold or used."), fontName=FONT["italic"],
                 fontSize=7, fillColor=MUTED, textAnchor="end"))
    return d


def diagram_split(parts, total_label):
    d = Drawing(BODY_W, 70)
    total = sum(q for _n, q, _c in parts)
    x = 0
    bar_y, bar_h = 30, 22
    for name, qty, color in parts:
        w = BODY_W * qty / total
        d.add(Rect(x, bar_y, w, bar_h, fillColor=colors.HexColor(color), strokeColor=colors.white, strokeWidth=1))
        if w > 38:
            d.add(String(x + w / 2, bar_y + 8, f"{qty / total * 100:.0f}%", fontName=FONT["bold"], fontSize=8,
                         fillColor=colors.white if color in ("#3730a3", "#6366f1") else INK, textAnchor="middle"))
        x += w
    lx = 0
    for name, qty, color in parts:
        d.add(Rect(lx, 10, 8, 8, fillColor=colors.HexColor(color), strokeColor=None))
        label = clean(f"{name} {qty:,} kg")
        d.add(String(lx + 11, 11, label, fontName=FONT["regular"], fontSize=7.5, fillColor=INK))
        lx += 16 + pdfmetrics.stringWidth(label, FONT["regular"], 7.5)
    d.add(String(0, 58, clean(total_label), fontName=FONT["bold"], fontSize=8.5, fillColor=INK))
    return d


DIAGRAMS = {
    "flow": (diagram_flow, "Figure 1 - How stock and cost move through production"),
    "status": (diagram_status, "Figure 2 - Batch status flow"),
    "rice_split": (lambda: diagram_split([("Rice", 6700, "#3730a3"), ("Broken", 1000, "#6366f1"),
                                          ("Bran", 800, "#a5b4fc"), ("Husk", 1300, "#fcd34d"),
                                          ("Loss", 200, "#f87171")],
                                         "Where 10,000 kg of paddy went (batch PRD-2026-0001)"),
                   "Figure 3 - Output split of the rice batch"),
}


# --------------------------------------------------------------------------
# Tables and callouts
# --------------------------------------------------------------------------

def split_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def plain(text):
    return re.sub(r"[*`]", "", text)


def build_table(rows, st):
    header, body = rows[0], rows[1:]
    ncol = len(header)
    small = ncol >= 7
    cell, head = (st["cell_small"], st["head_small"]) if small else (st["cell"], st["head"])
    size = cell.fontSize

    # Column widths from content length, within limits, scaled to the page.
    natural = []
    for c in range(ncol):
        texts = [plain(r[c]) if c < len(r) else "" for r in rows]
        longest = max(pdfmetrics.stringWidth(clean(t), FONT["regular"], size) for t in texts) + 10
        words = max((pdfmetrics.stringWidth(clean(w), FONT["bold"], size)
                     for t in texts for w in t.split()), default=10) + 10
        natural.append((min(max(longest, words, 28), 230), words))
    want = [n for n, _w in natural]
    total = sum(want)
    if total > BODY_W:
        floor = [max(w, 26) for _n, w in natural]
        spare = BODY_W - sum(floor)
        extra = [max(n - f, 0) for (n, _w), f in zip(natural, floor)]
        if spare > 0 and sum(extra) > 0:
            widths = [f + spare * e / sum(extra) for f, e in zip(floor, extra)]
        else:
            widths = [BODY_W * n / total for n in want]
    else:
        widths = [w * BODY_W / total for w in want] if total > BODY_W * 0.75 else want

    data = [[Paragraph(inline(h), head) for h in header]]
    totals = []
    for i, row in enumerate(body, start=1):
        row = row + [""] * (ncol - len(row))
        data.append([Paragraph(inline(c), cell) for c in row[:ncol]])
        if plain(row[0]).lower().startswith("total"):
            totals.append(i)

    style = [
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for i in range(1, len(data)):
        if i in totals:
            style.append(("BACKGROUND", (0, i), (-1, i), TOTAL_FILL))
        elif i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle(style))
    return table


def build_callout(text, st):
    match = re.match(r"\*\*(\w+):\*\*\s*(.*)", text, re.S)
    kind, body = ("note", text)
    if match and match.group(1).lower() in CALLOUTS:
        kind, body = match.group(1).lower(), match.group(2)
    label, fill, edge = CALLOUTS[kind]
    para = Paragraph(f'<font color="{edge.hexval().replace("0x", "#")}"><b>{label}.</b></font> {inline(body)}',
                     st["callout"])
    box = Table([[para]], colWidths=[BODY_W])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), fill),
        ("LINEBEFORE", (0, 0), (0, -1), 3, edge),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return box


# --------------------------------------------------------------------------
# Markdown -> flowables
# --------------------------------------------------------------------------

class Heading(Paragraph):
    """A heading that goes into the table of contents and the PDF outline."""

    def __init__(self, text, style, level):
        self.toc_level = level
        self.toc_text = clean(plain(text))
        self.key = "h%d-%s" % (id(self), re.sub(r"\W+", "-", self.toc_text)[:30])
        super().__init__(f'<a name="{self.key}"/>{inline(text)}', style)


def parse(markdown):
    meta = {}
    lines = markdown.splitlines()
    if lines and lines[0].strip() == "---":
        end = lines.index("---", 1)
        for line in lines[1:end]:
            key, _sep, value = line.partition(":")
            meta[key.strip()] = value.strip()
        lines = lines[end + 1:]
    st = styles()
    story = []
    i = 0
    first_chapter = True

    def paragraph_block(start):
        j, parts = start, []
        while j < len(lines) and lines[j].strip() and not re.match(r"(#|\||- |\d+\. |> |<!--)", lines[j].strip()):
            parts.append(lines[j].strip())
            j += 1
        return " ".join(parts), j

    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("# "):
            if not first_chapter:
                story.append(PageBreak())
            first_chapter = False
            story.append(Heading(stripped[2:], st["h1"], 0))
            i += 1
        elif stripped.startswith("## "):
            story.append(CondPageBreak(60 * mm))
            story.append(Heading(stripped[3:], st["h2"], 1))
            i += 1
        elif stripped.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = split_row(lines[i])
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            story.append(build_table(rows, st))
            story.append(Spacer(1, 8))
        elif stripped.startswith("> "):
            parts = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                parts.append(lines[i].strip()[1:].strip())
                i += 1
            story.append(KeepTogether([Spacer(1, 2), build_callout(" ".join(parts), st), Spacer(1, 8)]))
        elif stripped.startswith("<!--"):
            match = re.match(r"<!--\s*diagram:(\w+)\s*-->", stripped)
            if match and match.group(1) in DIAGRAMS:
                make, caption = DIAGRAMS[match.group(1)]
                story.append(KeepTogether([Spacer(1, 4), make(), Spacer(1, 4),
                                           Paragraph(inline(caption), st["caption"])]))
            i += 1
        elif re.match(r"(- |\d+\. )", stripped):
            items = []
            while i < len(lines) and re.match(r"(- |\d+\. )", lines[i].strip()):
                item = lines[i].strip()
                number = re.match(r"(\d+)\. ", item)
                text = item[number.end():] if number else item[2:]
                i += 1
                while i < len(lines) and lines[i].startswith("  ") and lines[i].strip():
                    text += " " + lines[i].strip()
                    i += 1
                bullet = f"{number.group(1)}." if number else "•" if GLYPHS and 0x2022 in GLYPHS else "-"
                items.append(Paragraph(inline(text), st["bullet"], bulletText=bullet))
            story.extend(items)
            story.append(Spacer(1, 5))
        else:
            text, i = paragraph_block(i)
            story.append(Paragraph(inline(text), st["body"]))
    return meta, story


# --------------------------------------------------------------------------
# Document
# --------------------------------------------------------------------------

class ManualDoc(BaseDocTemplate):

    def __init__(self, filename, meta, **kw):
        super().__init__(filename, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=20 * mm,
                         bottomMargin=20 * mm, title=meta.get("title", ""), author="Lekha Management System",
                         subject="Production module user manual", **kw)
        self.meta = meta
        frame = Frame(MARGIN, 20 * mm, BODY_W, PAGE_H - 40 * mm, id="body")
        self.addPageTemplates([
            PageTemplate(id="cover", frames=[frame], onPage=self.cover),
            PageTemplate(id="body", frames=[frame], onPage=self.decorate),
        ])

    def afterFlowable(self, flowable):
        if isinstance(flowable, Heading):
            self.notify("TOCEntry", (flowable.toc_level, flowable.toc_text, self.page, flowable.key))
            self.canv.bookmarkPage(flowable.key)
            self.canv.addOutlineEntry(flowable.toc_text, flowable.key, level=flowable.toc_level,
                                      closed=flowable.toc_level > 0)

    def cover(self, canv, doc):
        meta = self.meta
        canv.saveState()
        canv.setFillColor(BRAND)
        canv.rect(0, PAGE_H - 120 * mm, PAGE_W, 120 * mm, stroke=0, fill=1)
        canv.setFillColor(colors.HexColor("#6366f1"))
        canv.rect(0, PAGE_H - 124 * mm, PAGE_W, 4 * mm, stroke=0, fill=1)
        title = meta.get("title", "")
        head, _sep, tail = title.partition("—")
        canv.setFillColor(colors.white)
        canv.setFont(FONT["bold"], 30)
        canv.drawString(MARGIN, PAGE_H - 62 * mm, clean(head.strip()))
        canv.setFont(FONT["bold"], 22)
        canv.drawString(MARGIN, PAGE_H - 76 * mm, clean(tail.strip()))
        canv.setFont(FONT["regular"], 12)
        canv.drawString(MARGIN, PAGE_H - 90 * mm, clean(meta.get("subtitle", "")))
        canv.setFillColor(INK)
        canv.setFont(FONT["bold"], 12)
        canv.drawString(MARGIN, PAGE_H - 150 * mm, clean(f"Version {meta.get('version', '')}"))
        canv.setFont(FONT["regular"], 12)
        canv.drawString(MARGIN, PAGE_H - 158 * mm, clean(meta.get("date", "")))
        canv.setFillColor(MUTED)
        canv.setFont(FONT["regular"], 10)
        lines = ["Rice milling - dal milling - packing - costing - reports",
                 "Worked examples use figures produced by the app's own production engine."]
        for n, text in enumerate(lines):
            canv.drawString(MARGIN, PAGE_H - 176 * mm - n * 14, clean(text))
        canv.setStrokeColor(LINE)
        canv.line(MARGIN, 30 * mm, PAGE_W - MARGIN, 30 * mm)
        canv.setFont(FONT["regular"], 9)
        canv.drawString(MARGIN, 24 * mm, "Lekha Management System")
        canv.restoreState()

    def decorate(self, canv, doc):
        canv.saveState()
        canv.setStrokeColor(LINE)
        canv.setLineWidth(0.5)
        canv.line(MARGIN, PAGE_H - 14 * mm, PAGE_W - MARGIN, PAGE_H - 14 * mm)
        canv.setFont(FONT["regular"], 8)
        canv.setFillColor(MUTED)
        canv.drawString(MARGIN, PAGE_H - 12 * mm, "Lekha Management System")
        canv.drawRightString(PAGE_W - MARGIN, PAGE_H - 12 * mm, "Production Module User Manual")
        canv.line(MARGIN, 14 * mm, PAGE_W - MARGIN, 14 * mm)
        canv.drawString(MARGIN, 9 * mm, clean(f"Version {self.meta.get('version', '')} · {self.meta.get('date', '')}"))
        canv.drawRightString(PAGE_W - MARGIN, 9 * mm, f"Page {doc.page}")
        canv.restoreState()


def build(source=SOURCE, target=TARGET):
    font = register_fonts()
    with open(source, encoding="utf-8") as handle:
        meta, body = parse(handle.read())
    st = styles()
    toc = TableOfContents(dotsMinLevel=0)
    toc.levelStyles = [st["toc0"], st["toc1"]]
    story = [NextPageTemplate("body"), PageBreak(),
             Paragraph("Contents", st["h1"]), toc, PageBreak()] + body
    doc = ManualDoc(target, meta)
    doc.multiBuild(story)
    print(f"Wrote {target} ({doc.page} pages, font: {font})")
    return target


if __name__ == "__main__":
    build()
