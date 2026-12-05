"""
PDF and Excel exports of the Suppliers, Customers and Brokers lists.

Each export takes the list exactly as the screen filtered it (the list views
expose `filtered_mills()`, `filtered_customers()`, `filtered_brokers()`), adds
the same money figures the screen shows, and writes:

* PDF  - landscape A4, company name, report title, filters applied, the date
         and time it was made, a totals row and "Page x of y" on every page.
* Excel - the same header block, then a table with a frozen, filterable
          header row, sized columns, number formats and a totals row.

Rows are built from a fixed number of queries (a subquery-annotated queryset
for suppliers, core.services.party_balances for customers and brokers), so
thousands of rows cost no extra queries.
"""

from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone
from django.utils.translation import gettext as _

from core.services.mill_report import BOX, HEADER_FILL, RUPEES, TOTAL_FILL, money
from core.services.party_balances import broker_totals, customer_totals

ZERO = Decimal("0")

# Column kinds: text, money (2 decimals, Indian grouping), rate (up to 3 decimals).
TEXT, MONEY, RATE = "text", "money", "rate"


class Column:
    def __init__(self, header, key, kind=TEXT, width=14, wrap=False):
        self.header = header
        self.key = key
        self.kind = kind
        self.width = width      # Excel character width; PDF widths are proportional
        self.wrap = wrap


class ListReport:
    """What one export needs: title, filters, columns, rows and the totals row."""

    def __init__(self, company, title, slug, filters, columns, rows):
        self.company = company
        self.title = title
        self.slug = slug
        self.filters = filters          # [(label, value), ...] - only those applied
        self.columns = columns
        self.rows = rows
        self.generated_at = timezone.localtime()
        self.totals = {
            col.key: sum((Decimal(row.get(col.key) or 0) for row in rows), ZERO)
            for col in columns if col.kind == MONEY
        }

    def filters_text(self):
        if not self.filters:
            return _("Filters: none (all records)")
        return _("Filters: %(list)s") % {
            "list": "; ".join(f"{label}: {value}" for label, value in self.filters)
        }

    def filename(self, ext):
        stamp = self.generated_at.strftime("%Y%m%d-%H%M")
        return f"{self.slug}-{stamp}.{ext}"


def _status(active):
    return _("Active") if active else _("Inactive")


def _rate(value):
    value = Decimal(value or 0)
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text or "0"


# ---------------------------------------------------------------------------
# Rows for each list
# ---------------------------------------------------------------------------

STATUS_LABELS = {"active": "Active", "inactive": "Inactive", "all": "All"}


def supplier_report(company, mills, filters):
    """mills: the filtered, annotated queryset from filtered_mills()."""
    columns = [
        Column(_("Supplier"), "name", width=28, wrap=True),
        Column(_("Owner"), "owner", width=18, wrap=True),
        Column(_("Mobile"), "mobile", width=13),
        Column(_("Address"), "address", width=30, wrap=True),
        Column(_("City"), "city", width=14),
        Column(_("State"), "state", width=14),
        Column(_("GSTIN"), "gstin", width=17),
        Column(_("Opening balance"), "opening", MONEY, width=15),
        Column(_("Total purchased"), "purchased", MONEY, width=16),
        Column(_("Total paid"), "paid", MONEY, width=15),
        Column(_("Outstanding (you owe)"), "balance", MONEY, width=17),
        Column(_("Status"), "status", width=10),
    ]
    rows = [{
        "name": m.mill_name, "owner": m.owner_name, "mobile": m.mobile, "address": m.address,
        "city": m.city, "state": m.state, "gstin": m.gst_number,
        "opening": m.opening_balance, "purchased": m.purchased, "paid": m.paid, "balance": m.balance,
        "status": _status(m.is_active),
    } for m in mills]

    applied = []
    if filters.get("q"):
        applied.append((_("Search"), filters["q"]))
    if filters.get("status", "active") != "all":
        applied.append((_("Show"), _(STATUS_LABELS.get(filters.get("status"), "Active"))))
    balance_labels = {"owe": _("You owe money"), "settled": _("Settled"), "advance": _("Advance with supplier")}
    if filters.get("balance") in balance_labels:
        applied.append((_("Balance"), balance_labels[filters["balance"]]))
    return ListReport(company, _("Suppliers list"), "suppliers", applied, columns, rows)


def customer_report(company, customers, filters):
    customers = list(customers)
    totals = customer_totals(company, customers)
    columns = [
        Column(_("Customer"), "name", width=28, wrap=True),
        Column(_("Mobile"), "mobile", width=13),
        Column(_("Address"), "address", width=30, wrap=True),
        Column(_("City"), "city", width=14),
        Column(_("State"), "state", width=14),
        Column(_("GSTIN"), "gstin", width=17),
        Column(_("Cash discount %"), "cd", RATE, width=11),
        Column(_("Opening balance"), "opening", MONEY, width=15),
        Column(_("Total billed"), "billed", MONEY, width=16),
        Column(_("Received"), "received", MONEY, width=15),
        Column(_("Outstanding"), "due", MONEY, width=16),
        Column(_("Status"), "status", width=10),
    ]
    rows = []
    for c in customers:
        figures = totals[c.id]
        rows.append({
            "name": c.customer_name, "mobile": c.mobile, "address": c.billing_address,
            "city": c.city, "state": c.state, "gstin": c.gst_number,
            "cd": c.default_cash_discount_percent, "opening": c.opening_balance,
            "billed": figures["billed"], "received": figures["received"], "due": figures["due"],
            "status": _status(c.is_active),
        })
    applied = [(_("Search"), filters["q"])] if filters.get("q") else []
    applied.append((_("Show"), _("Active")))
    return ListReport(company, _("Customers list"), "customers", applied, columns, rows)


def broker_report(company, brokers, filters):
    brokers = list(brokers)
    totals = broker_totals(company, brokers)
    columns = [
        Column(_("Broker"), "name", width=26, wrap=True),
        Column(_("Mobile"), "mobile", width=13),
        Column(_("City"), "city", width=14),
        Column(_("GSTIN"), "gstin", width=17),
        Column(_("Commission type"), "ctype", width=14),
        Column(_("Rate"), "rate", RATE, width=9),
        Column(_("CD %"), "cd", RATE, width=8),
        Column(_("Opening balance"), "opening", MONEY, width=15),
        Column(_("Commission earned"), "earned", MONEY, width=16),
        Column(_("Commission paid"), "paid", MONEY, width=15),
        Column(_("Commission you owe"), "owed", MONEY, width=16),
        Column(_("He owes you"), "owes_us", MONEY, width=15),
        Column(_("Status"), "status", width=10),
    ]
    rows = []
    for b in brokers:
        figures = totals[b.id]
        rows.append({
            "name": b.broker_name, "mobile": b.mobile, "city": b.city, "gstin": b.gst_number,
            "ctype": str(b.get_commission_type_display()), "rate": b.commission_rate,
            "cd": b.default_cash_discount_percent, "opening": b.opening_balance,
            "earned": figures["earned"], "paid": figures["paid"],
            "owed": figures["owed"] - figures["advance"],   # negative = advance paid to him
            "owes_us": figures["owes_us"],
            "status": _status(b.is_active),
        })
    applied = [(_("Search"), filters["q"])] if filters.get("q") else []
    if filters.get("show", "active") != "all":
        applied.append((_("Show"), _(STATUS_LABELS.get(filters.get("show"), "Active"))))
    return ListReport(company, _("Brokers list"), "brokers", applied, columns, rows)


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------

def excel_response(report):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    # write_only would be faster still, but it cannot freeze panes or style a
    # header after the fact; a normal workbook handles thousands of rows fine.
    wb = Workbook()
    ws = wb.active
    ws.title = report.title[:31]
    ws.sheet_view.showGridLines = False

    ws["A1"] = report.company.company_name if report.company else ""
    ws["A1"].font = Font(bold=True, size=14, color="0F172A")
    ws["A2"] = report.title
    ws["A2"].font = Font(bold=True, size=12, color="4F46E5")
    ws["A3"] = report.filters_text()
    ws["A3"].font = Font(size=10, color="64748B")
    ws["A4"] = _("Generated on %(when)s") % {"when": report.generated_at.strftime("%d-%m-%Y %H:%M")}
    ws["A4"].font = Font(size=10, color="64748B")

    header_row = 6
    for index, col in enumerate(report.columns, start=1):
        cell = ws.cell(row=header_row, column=index, value=str(col.header))
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BOX
        ws.column_dimensions[get_column_letter(index)].width = col.width
    ws.row_dimensions[header_row].height = 30

    formats = {MONEY: RUPEES, RATE: "0.###"}
    row_no = header_row
    for row in report.rows:
        row_no += 1
        for index, col in enumerate(report.columns, start=1):
            value = row.get(col.key)
            if col.kind == TEXT:
                value = "" if value is None else str(value)
            else:
                value = float(Decimal(value or 0))
            cell = ws.cell(row=row_no, column=index, value=value)
            if col.kind in formats:
                cell.number_format = formats[col.kind]

    last_data_row = row_no
    total_row = row_no + 1
    ws.cell(row=total_row, column=1, value=_("Total (%(count)s)") % {"count": len(report.rows)})
    for index, col in enumerate(report.columns, start=1):
        cell = ws.cell(row=total_row, column=index)
        if col.kind == MONEY:
            cell.value = float(report.totals[col.key])
            cell.number_format = RUPEES
        cell.font = Font(bold=True)
        cell.fill = TOTAL_FILL
        cell.border = BOX

    last_col = get_column_letter(len(report.columns))
    ws.freeze_panes = ws.cell(row=header_row + 1, column=2)
    ws.auto_filter.ref = f"A{header_row}:{last_col}{max(last_data_row, header_row)}"
    ws.print_title_rows = f"{header_row}:{header_row}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{report.filename("xlsx")}"'
    wb.save(response)
    return response


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def pdf_response(report):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as pdf_canvas
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    INK = colors.HexColor("#0f172a")
    MUTED = colors.HexColor("#64748b")
    INDIGO = colors.HexColor("#4f46e5")
    LINE = colors.HexColor("#e2e8f0")
    BAND = colors.HexColor("#f8fafc")
    TOTAL = colors.HexColor("#eef2ff")

    page = landscape(A4)
    margin = 10 * mm
    width = page[0] - 2 * margin
    footer_text = f"{report.company.company_name if report.company else ''} · {report.title}"

    class NumberedCanvas(pdf_canvas.Canvas):
        """Draws 'Page x of y' once the total number of pages is known."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self.setFont("Helvetica", 7.5)
                self.setFillColor(MUTED)
                self.drawString(margin, 6 * mm, footer_text)
                self.drawRightString(page[0] - margin, 6 * mm, f"Page {self._pageNumber} of {total}")
                super().showPage()
            super().save()

    title_style = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=13, textColor=INDIGO, leading=16)
    company_style = ParagraphStyle("c", fontName="Helvetica-Bold", fontSize=15, textColor=INK, leading=18)
    meta_style = ParagraphStyle("m", fontName="Helvetica", fontSize=8, textColor=MUTED, leading=10)
    cell_style = ParagraphStyle("cell", fontName="Helvetica", fontSize=7, textColor=INK, leading=8.5)
    head_style = ParagraphStyle("head", parent=cell_style, fontName="Helvetica-Bold", textColor=colors.white)

    story = []
    if report.company:
        story.append(Paragraph(escape(report.company.company_name), company_style))
        address = ", ".join(x for x in [report.company.address, report.company.city, report.company.state] if x)
        if address:
            story.append(Paragraph(escape(address), meta_style))
    story.append(Spacer(1, 3))
    story.append(Paragraph(escape(str(report.title)), title_style))
    story.append(Paragraph(escape(report.filters_text()), meta_style))
    story.append(Paragraph(escape(_("Generated on %(when)s") % {
        "when": report.generated_at.strftime("%d-%m-%Y %H:%M")
    }) + " · " + escape(_("%(count)s records") % {"count": len(report.rows)}), meta_style))
    story.append(Spacer(1, 6))

    total_weight = sum(col.width for col in report.columns)
    col_widths = [width * col.width / total_weight for col in report.columns]

    def fmt(col, value):
        if col.kind == MONEY:
            return money(value)
        if col.kind == RATE:
            return _rate(value)
        text = "" if value is None else str(value)
        if col.wrap:
            return Paragraph(escape(text).replace("\n", "<br/>"), cell_style)
        return text

    data = [[Paragraph(escape(str(col.header)), head_style) for col in report.columns]]
    for row in report.rows:
        data.append([fmt(col, row.get(col.key)) for col in report.columns])
    total_line = []
    for index, col in enumerate(report.columns):
        if col.kind == MONEY:
            total_line.append(money(report.totals[col.key]))
        elif index == 0:
            total_line.append(_("Total (%(count)s)") % {"count": len(report.rows)})
        else:
            total_line.append("")
    data.append(total_line)

    style = [
        ("BACKGROUND", (0, 0), (-1, 0), INDIGO),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 7),
        ("TEXTCOLOR", (0, 1), (-1, -1), INK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, LINE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, BAND]),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), TOTAL),
    ]
    for index, col in enumerate(report.columns):
        if col.kind in (MONEY, RATE):
            style.append(("ALIGN", (index, 1), (index, -1), "RIGHT"))

    table = LongTable(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle(style))
    story.append(table)

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=page,
        leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=12 * mm,
        title=str(report.title), author=report.company.company_name if report.company else "",
    )
    doc.build(story, canvasmaker=NumberedCanvas)

    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{report.filename("pdf")}"'
    return response


def export_response(report, fmt):
    return excel_response(report) if fmt == "xlsx" else pdf_response(report)

