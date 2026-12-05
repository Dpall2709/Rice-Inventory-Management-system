"""
The stock report as a PDF (landscape A4) and an Excel workbook.

Both take the dict built by core.services.stock_report.stock_report(), so the
downloads show exactly the numbers on the screen. The PDF follows the look of
the supplier statement (core/services/mill_report.py): company header, indigo
table head, banded rows, page numbers in the footer.
"""

from datetime import datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.services.mill_report import (
    BAND, BOX, INDIGO, INK, LINE, MUTED, RUPEES, TOTAL_FILL, _fit_columns, _write_header, money,
)
from core.utils import qty_str

GROUP_BAND = colors.HexColor("#eef2ff")
SUBTOTAL_BAND = colors.HexColor("#f1f5f9")


def _qty(value, unit):
    """'120 bag', or '' when the total mixes units."""
    if value is None:
        return ""
    return f"{qty_str(value)} {unit}" if unit else qty_str(value)


def _filename(report, ext):
    return f"stock-report-{report['date_from']:%Y%m%d}-{report['date_to']:%Y%m%d}.{ext}"


def build_pdf(company, report, filters):
    """`filters` is a list of (label, value) shown under the title."""
    buffer = BytesIO()
    page = landscape(A4)
    doc = SimpleDocTemplate(
        buffer, pagesize=page,
        leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=16 * mm,
        title="Stock report", author=company.company_name,
    )
    width = page[0] - 28 * mm

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=16, textColor=INK, spaceAfter=2, alignment=2)
    small = ParagraphStyle("small", parent=styles["Normal"], fontSize=8.5, textColor=MUTED)
    small_right = ParagraphStyle("smallr", parent=small, alignment=2)
    cell = ParagraphStyle("cell", parent=styles["Normal"], fontSize=8.5, textColor=INK)
    tight = ParagraphStyle("tight", parent=styles["Normal"], fontSize=7.5, textColor=INK, leading=9.5)

    generated = datetime.now()
    story = []

    # ---------------- header ----------------
    address = ", ".join(x for x in [company.address, company.city, company.state, company.pincode] if x)
    seller = [
        Paragraph(f"<b>{escape(company.company_name)}</b>", cell),
        Paragraph(escape(address) or "&nbsp;", small),
        Paragraph(escape(" · ".join(x for x in [company.mobile, company.email] if x)) or "&nbsp;", small),
        Paragraph(f"GSTIN: {escape(company.gst_number)}" if company.gst_number else "&nbsp;", small),
    ]
    period = f"{report['date_from']:%d %b %Y} to {report['date_to']:%d %b %Y}"
    title = [
        Paragraph("STOCK REPORT", h1),
        Paragraph(f"Period: <b>{period}</b>", small_right),
        Paragraph(escape(" · ".join(f"{k}: {v}" for k, v in filters)) or "All products", small_right),
        Paragraph(f"Generated {generated:%d %b %Y, %H:%M}", small_right),
    ]
    story.append(Table(
        [[seller, title]], colWidths=[width / 2, width / 2],
        style=TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, 0), 1, INDIGO),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ]),
    ))
    story.append(Spacer(1, 8))

    # ---------------- the table ----------------
    prod = report.get("has_production")
    moves = ["purchased", "produced", "sold", "consumed"] if prod else ["purchased", "sold"]
    labels = {"purchased": "Purchased", "produced": "Produced", "sold": "Sold", "consumed": "Used in prod."}
    head = ["Product", "Category", "Unit", "Opening"] + [labels[m] for m in moves] + ["Closing", "Avg cost", "Value (Rs)"]
    columns = len(head)
    data = [head]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), INDIGO),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("ALIGN", (3, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]

    for group in report["groups"]:
        index = len(data)
        data.append([Paragraph(f"<b>{escape(group['category'])}</b>", tight)] + [""] * (columns - 1))
        style += [("SPAN", (0, index), (-1, index)), ("BACKGROUND", (0, index), (-1, index), GROUP_BAND)]

        for number, row in enumerate(group["rows"]):
            unit = row["unit"]
            data.append([
                Paragraph(escape(row["label"]), tight),
                Paragraph(escape(row["category"] or "-"), tight),
                unit,
                qty_str(row["opening"]),
                *[qty_str(row[m]) for m in moves],
                qty_str(row["closing"]),
                f"{money(row['avg_cost'])}/{row['rate_unit']}" if row["avg_cost"] else "-",
                money(row["value"]),
            ])
            if number % 2:
                style.append(("BACKGROUND", (0, len(data) - 1), (-1, len(data) - 1), BAND))

        index = len(data)
        data.append([
            Paragraph(f"<b>Subtotal - {escape(group['category'])}</b>", tight), "", group["unit"] or "",
            _qty(group["opening"], None), *[_qty(group[m], None) for m in moves],
            _qty(group["closing"], None), "", money(group["value"]),
        ])
        style += [
            ("BACKGROUND", (0, index), (-1, index), SUBTOTAL_BAND),
            ("FONTNAME", (0, index), (-1, index), "Helvetica-Bold"),
            ("SPAN", (0, index), (1, index)),
        ]

    totals = report["totals"]
    index = len(data)
    data.append([
        Paragraph("<b>GRAND TOTAL</b>", tight), "", totals["unit"] or "",
        _qty(totals["opening"], None), *[_qty(totals[m], None) for m in moves],
        _qty(totals["closing"], None), "", money(totals["value"]),
    ])
    style += [
        ("BACKGROUND", (0, index), (-1, index), GROUP_BAND),
        ("FONTNAME", (0, index), (-1, index), "Helvetica-Bold"),
        ("LINEABOVE", (0, index), (-1, index), 0.8, INK),
        ("SPAN", (0, index), (1, index)),
    ]

    if prod:
        fractions = [0.21, 0.09, 0.05, 0.07, 0.07, 0.07, 0.07, 0.07, 0.08, 0.10, 0.12]
    else:
        fractions = [0.25, 0.11, 0.06, 0.08, 0.08, 0.08, 0.09, 0.11, 0.14]
    table = Table(data, colWidths=[width * f for f in fractions], repeatRows=1)
    table.setStyle(TableStyle(style))
    story.append(table)

    story.append(Spacer(1, 8))
    notes = [
        ("Quantities are in packs (the product's unit); Opening = in before the start date minus out "
         "before it; Closing = Opening + Purchased + Produced - Sold - Used in production.") if prod else
        ("Quantities are in packs (the product's unit); Opening = bought before the start date minus sold "
         "before it; Closing = Opening + Purchased - Sold."),
        "Value = closing quantity x pack size x average landed cost (bill rate + freight, labour and own "
        "expenses, without GST) of the lots still in stock on the end date.",
    ]
    if totals["unit"] is None and report["rows"]:
        notes.append("Quantity totals are left out because the products are counted in different units.")
    for note in notes:
        story.append(Paragraph(note, small))

    def footer(canvas_obj, document):
        canvas_obj.saveState()
        canvas_obj.setFont("Helvetica", 7.5)
        canvas_obj.setFillColor(MUTED)
        canvas_obj.drawString(14 * mm, 10 * mm, f"{company.company_name} · stock report · {period}")
        canvas_obj.drawRightString(page[0] - 14 * mm, 10 * mm, f"Page {document.page}")
        canvas_obj.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)

    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    buffer.close()
    response["Content-Disposition"] = f'inline; filename="{_filename(report, "pdf")}"'
    return response


def build_excel(company, report, filters):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Stock"
    sheet.sheet_view.showGridLines = False

    sheet["A1"] = company.company_name
    sheet["A1"].font = Font(bold=True, size=14, color="0F172A")
    sheet["A2"] = f"Stock report · {report['date_from']:%d-%m-%Y} to {report['date_to']:%d-%m-%Y}"
    sheet["A2"].font = Font(size=11, color="64748B")
    sheet["A3"] = " · ".join(f"{k}: {v}" for k, v in filters) or "All products"
    sheet["A3"].font = Font(size=9, color="64748B")

    prod = report.get("has_production")
    moves = ["purchased", "produced", "sold", "consumed"] if prod else ["purchased", "sold"]
    labels = {"purchased": "Purchased", "produced": "Produced", "sold": "Sold", "consumed": "Used in production"}
    headers = (["Product", "Category", "Unit", "Pack size", "Opening"] + [labels[m] for m in moves]
               + ["Closing", "Avg cost / rate unit", "Value (Rs)"])
    width = len(headers)
    money_columns = (width - 1, width)
    _write_header(sheet, headers, row=5)
    line = 6
    group_fill = PatternFill("solid", fgColor="EEF2FF")

    def put(values, bold=False, fill=None):
        nonlocal line
        for column, value in enumerate(values, start=1):
            c = sheet.cell(row=line, column=column, value=value)
            c.border = BOX
            if isinstance(value, Decimal):
                c.number_format = RUPEES if column in money_columns else "0.###"
            if bold:
                c.font = Font(bold=True)
            if fill:
                c.fill = fill
            if column >= 4:
                c.alignment = Alignment(horizontal="right")
        line += 1

    for group in report["groups"]:
        put([group["category"]] + [""] * (width - 1), bold=True, fill=group_fill)
        for row in group["rows"]:
            put([
                row["label"], row["category"], row["unit"], row["pack_size"], row["opening"],
                *[row[m] for m in moves], row["closing"], row["avg_cost"], row["value"],
            ])
        put([f"Subtotal - {group['category']}", "", group["unit"] or "", "", group["opening"],
             *[group[m] for m in moves], group["closing"], "", group["value"]], bold=True)

    totals = report["totals"]
    put(["GRAND TOTAL", "", totals["unit"] or "", "", totals["opening"], *[totals[m] for m in moves],
         totals["closing"], "", totals["value"]], bold=True, fill=TOTAL_FILL)

    _fit_columns(sheet, [38, 18, 8, 10] + [12] * (len(moves) + 2) + [16, 16])
    sheet.freeze_panes = "A6"

    buffer = BytesIO()
    workbook.save(buffer)
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{_filename(report, "xlsx")}"'
    return response
