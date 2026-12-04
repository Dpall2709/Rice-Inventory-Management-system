"""
Any production report (services/reports.py) as a landscape PDF or an Excel
workbook, in the look of the stock report and supplier statement.
"""

from datetime import datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.services.mill_report import BAND, BOX, INDIGO, INK, LINE, MUTED, RUPEES, TOTAL_FILL, _fit_columns, _write_header
from core.utils import qty_str

GROUP_BAND = colors.HexColor("#eef2ff")


def cell_text(value, kind):
    if value is None or value == "":
        return "-" if kind != "text" else ""
    if kind == "money":
        return f"{Decimal(value):,.2f}"
    if kind == "qty":
        return qty_str(value)
    if kind == "percent":
        return f"{Decimal(value):.2f}%"
    return str(value)


def _filename(report, ext):
    return f"production-{report['key']}-{report['date_from']:%Y%m%d}-{report['date_to']:%Y%m%d}.{ext}"


def build_pdf(company, report):
    buffer = BytesIO()
    page = landscape(A4)
    doc = SimpleDocTemplate(buffer, pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=12 * mm, bottomMargin=16 * mm, title=report["title"],
                            author=company.company_name)
    width = page[0] - 28 * mm
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=15, textColor=INK, spaceAfter=2)
    small = ParagraphStyle("small", parent=styles["Normal"], fontSize=8.5, textColor=MUTED)
    tight = ParagraphStyle("tight", parent=styles["Normal"], fontSize=7.5, textColor=INK, leading=9.5)

    period = f"{report['date_from']:%d %b %Y} to {report['date_to']:%d %b %Y}"
    story = [
        Paragraph(f"<b>{escape(company.company_name)}</b>", tight),
        Paragraph(escape(report["title"]).upper(), h1),
        Paragraph(f"Period: <b>{period}</b> · Generated {datetime.now():%d %b %Y, %H:%M}", small),
        Spacer(1, 8),
    ]
    columns = report["columns"]
    data = [[label for _f, label, _k in columns]]
    for row in report["rows"]:
        data.append([Paragraph(escape(cell_text(row.get(f), k)), tight) if k == "text"
                     else cell_text(row.get(f), k) for f, _l, k in columns])
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), INDIGO), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.4, LINE),
    ]
    for index, (_f, _l, kind) in enumerate(columns):
        if kind != "text":
            style.append(("ALIGN", (index, 0), (index, -1), "RIGHT"))
    for number in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, number), (-1, number), BAND))
    if report.get("totals"):
        totals = report["totals"]
        data.append([cell_text(totals.get(f), k) if f in totals else "" for f, _l, k in columns])
        style += [("BACKGROUND", (0, len(data) - 1), (-1, len(data) - 1), GROUP_BAND),
                  ("FONTNAME", (0, len(data) - 1), (-1, len(data) - 1), "Helvetica-Bold"),
                  ("LINEABOVE", (0, len(data) - 1), (-1, len(data) - 1), 0.8, INK)]
    if len(data) == 1:
        data.append(["No data for this period."] + [""] * (len(columns) - 1))
    table = Table(data, colWidths=[width / len(columns)] * len(columns), repeatRows=1)
    table.setStyle(TableStyle(style))
    story.append(table)
    if report.get("note"):
        story += [Spacer(1, 6), Paragraph(escape(str(report["note"])), small)]

    def footer(canvas_obj, document):
        canvas_obj.saveState()
        canvas_obj.setFont("Helvetica", 7.5)
        canvas_obj.setFillColor(MUTED)
        canvas_obj.drawString(14 * mm, 10 * mm, f"{company.company_name} · {report['title']} · {period}")
        canvas_obj.drawRightString(page[0] - 14 * mm, 10 * mm, f"Page {document.page}")
        canvas_obj.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{_filename(report, "pdf")}"'
    return response


def build_excel(company, report):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = report["key"][:30]
    sheet.sheet_view.showGridLines = False
    sheet["A1"] = company.company_name
    sheet["A1"].font = Font(bold=True, size=14, color="0F172A")
    sheet["A2"] = f"{report['title']} · {report['date_from']:%d-%m-%Y} to {report['date_to']:%d-%m-%Y}"
    sheet["A2"].font = Font(size=11, color="64748B")
    columns = report["columns"]
    _write_header(sheet, [str(label) for _f, label, _k in columns], row=4)
    line = 5

    def put(values, bold=False, fill=None):
        nonlocal line
        for index, ((_f, _l, kind), value) in enumerate(zip(columns, values), start=1):
            if isinstance(value, Decimal) or isinstance(value, int):
                value = float(value) if kind in ("money", "percent") else value
            c = sheet.cell(row=line, column=index, value=value if value is not None else "")
            c.border = BOX
            if kind == "money":
                c.number_format = RUPEES
            elif kind == "percent":
                c.number_format = "0.00"
            elif kind == "qty":
                c.number_format = "0.###"
            if kind != "text":
                c.alignment = Alignment(horizontal="right")
            if bold:
                c.font = Font(bold=True)
            if fill:
                c.fill = fill
        line += 1

    for row in report["rows"]:
        put([row.get(f) for f, _l, _k in columns])
    if report.get("totals"):
        put([report["totals"].get(f) for f, _l, _k in columns], bold=True, fill=TOTAL_FILL)
    if report.get("note"):
        sheet.cell(row=line + 1, column=1, value=str(report["note"])).font = Font(size=9, color="64748B")
    _fit_columns(sheet, [24] + [15] * (len(columns) - 1))
    sheet.freeze_panes = "A5"
    buffer = BytesIO()
    workbook.save(buffer)
    response = HttpResponse(buffer.getvalue(),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="{_filename(report, "xlsx")}"'
    return response
