"""
The GST sale invoice as a PDF.

Built with ReportLab's flowing layout (platypus) instead of drawing text at
fixed x/y positions. The old version placed every block at a hard-coded
height, so on an A4 page the bottom section was squeezed into ~30 mm: the
terms were cut off, the bank details ran into the signature, and the QR box
was drawn below the page edge. Here every box takes the height its text
needs, long names and addresses wrap inside their cell, and an invoice with
many lines continues on a second page with the table header repeated.

Layout (A4, 12 mm margins all round):

    Original for recipient | TAX INVOICE / BILL OF SUPPLY | invoice no.
    seller: name, address, contact, GSTIN / PAN
    invoice details        | dispatch details (vehicle, broker, quantity)
    bill to                | ship to
    item lines: product, HSN, quantity, rate, amount, GST, total
    amount in words, bank, QR | taxable, CGST/SGST or IGST, freight*, round off, total
    terms                  | for <company> / authorised signatory

The customer's copy is kept clean on purpose: cash discount, brokerage and
the freight settlement (advance, what the buyer pays the driver, balances)
are never printed. They are worked out in the app for settlement and profit
(sale page, settlement statement). The broker's NAME is printed when there
is one.

* Freight appears only when it is part of this invoice's total (buyer pays
  freight on the invoice, or the buyer's share of shared freight) - without
  it the total would not add up.
"""

from decimal import Decimal
from io import BytesIO

import qrcode
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from xml.sax.saxutils import escape

from ..models import Sale
from ..services.customer_ledger import sale_payment_status
from ..services.sale_service import amount_in_words
from ..tenancy import company_of, tenant_object_or_404
from ..utils import qty_str

MARGIN = 12 * mm
PAGE_W, PAGE_H = A4
WIDTH = PAGE_W - 2 * MARGIN          # 186 mm of usable width

BORDER = colors.HexColor("#111827")
GRID = colors.HexColor("#9ca3af")
SHADE = colors.HexColor("#f3f4f6")

DEFAULT_TERMS = [
    "Goods once sold will not be taken back.",
    "Interest @ 18% p.a. will be charged if payment is delayed.",
    "Subject to local jurisdiction only.",
]


def _styles():
    base = ParagraphStyle("base", fontName="Helvetica", fontSize=8.5, leading=11)
    return {
        "base": base,
        "small": ParagraphStyle("small", parent=base, fontSize=7.5, leading=9.5),
        "label": ParagraphStyle("label", parent=base, fontName="Helvetica-Bold", fontSize=7.5,
                                leading=9.5, textColor=colors.HexColor("#4b5563")),
        "bold": ParagraphStyle("bold", parent=base, fontName="Helvetica-Bold"),
        "center": ParagraphStyle("center", parent=base, alignment=TA_CENTER),
        "title": ParagraphStyle("title", parent=base, fontName="Helvetica-Bold", fontSize=10.5,
                                alignment=TA_CENTER, leading=13),
        "company": ParagraphStyle("company", parent=base, fontName="Helvetica-Bold", fontSize=15,
                                  leading=19, alignment=TA_CENTER),
        "right": ParagraphStyle("right", parent=base, alignment=TA_RIGHT),
        "right_bold": ParagraphStyle("right_bold", parent=base, fontName="Helvetica-Bold", alignment=TA_RIGHT),
        "th": ParagraphStyle("th", parent=base, fontName="Helvetica-Bold", fontSize=7.5, leading=9.5),
        "th_right": ParagraphStyle("th_right", parent=base, fontName="Helvetica-Bold", fontSize=7.5,
                                   leading=9.5, alignment=TA_RIGHT),
    }


def _p(text, style):
    """A wrapping paragraph. Text is escaped; <br/> is added for new lines."""
    safe = escape(str(text or "")).replace("\n", "<br/>")
    return Paragraph(safe, style)


def _rich(html, style):
    """A paragraph whose markup (<b>, <br/>) was built here, not typed by users."""
    return Paragraph(html, style)


def _rs(value):
    """Indian digit grouping: 12,34,567.89 (Helvetica has no ₹ sign, so 'Rs.')."""
    value = Decimal(value or 0).quantize(Decimal("0.01"))
    sign = "-" if value < 0 else ""
    whole, frac = f"{abs(value):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}{whole}.{frac}"


def _qr_image(company, sale, due):
    """
    A UPI payment QR when the company has a UPI id (scan to pay the balance),
    otherwise a QR with the invoice summary.
    """
    upi = (company.upi_id or "").strip()
    if upi:
        from urllib.parse import quote

        data = (
            f"upi://pay?pa={quote(upi)}&pn={quote(company.company_name)}"
            f"&am={Decimal(due):.2f}&cu=INR&tn={quote('Invoice ' + sale.invoice_no)}"
        )
        caption = "Scan to pay (UPI)"
    else:
        data = (
            f"Invoice: {sale.invoice_no}\nDate: {sale.sale_date:%d-%m-%Y}\n"
            f"Customer: {sale.customer_name}\nTotal: Rs. {sale.total_amount}\nDue: Rs. {due}"
        )
        caption = "Invoice details"

    try:
        qr = qrcode.QRCode(box_size=6, border=1)
        qr.add_data(data)
        qr.make(fit=True)
        buffer = BytesIO()
        qr.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
        buffer.seek(0)
        return Image(buffer, width=24 * mm, height=24 * mm), caption
    except Exception:
        return None, ""


def _box(rows, col_widths, extra=()):
    """A bordered table with a vertical rule between its columns."""
    table = Table(rows, colWidths=col_widths)
    style = [
        ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if len(col_widths) > 1:
        style.append(("LINEAFTER", (0, 0), (-2, -1), 0.8, BORDER))
    style.extend(extra)
    table.setStyle(TableStyle(style))
    return table


FREIGHT_FILL = colors.HexColor("#FEF3C7")      # soft amber - stands out, prints well
FREIGHT_BORDER = colors.HexColor("#B45309")


def _transport_box(sale, st):
    """
    Freight, in its own highlighted box: what the trip costs, who pays it,
    and what the buyer has to do - worded for this sale's freight
    arrangement (see Sale.FREIGHT_CHOICES). Nothing is shown when the freight
    is included in the rate (E).
    """
    from ..services.sale_service import settlement

    if sale.freight_borne_by == sale.FREIGHT_INCLUDED:
        return None

    figures = settlement(sale)
    total = figures["freight_total"]
    we_paid = figures["freight_paid_by_us"]
    share = figures["freight_customer_share"]
    if not total and not we_paid and not sale.vehicle_number:
        return None

    you_pay = max(total - we_paid, Decimal("0"))
    rate = Decimal(sale.transport_rate_per_ton or 0)

    head = ParagraphStyle("fh", parent=st["bold"], textColor=FREIGHT_BORDER, fontSize=9.5)
    big = ParagraphStyle("fb", parent=st["right_bold"], fontSize=10)

    details = []
    if sale.vehicle_number:
        details.append(f"Vehicle: {sale.vehicle_number}")
    if sale.driver_name or sale.driver_mobile:
        details.append("Driver: " + " ".join(x for x in [sale.driver_name, sale.driver_mobile] if x))
    if sale.transporter_name:
        details.append(f"Transporter: {sale.transporter_name}")
    if rate:
        from ..services.sale_service import freight_rate_text

        details.append("Freight: " + freight_rate_text(sale, figures["freight_kg"], figures["freight_bags"]))

    mode = sale.freight_borne_by
    lines = [("Total freight for this trip", total)]
    title = "TRANSPORT / FREIGHT  (not included in the invoice total)"
    if mode == sale.FREIGHT_US:
        lines += [
            ("WE HAVE PAID - to the transporter", we_paid),
            ("YOU PAY THE TRANSPORTER - balance on delivery", you_pay),
        ]
        note = (
            f"Freight is paid by us (FOR delivery). If you pay the transporter the balance "
            f"Rs. {_rs(you_pay)} on delivery, deduct that amount from your payment to us."
        )
    elif mode in (sale.FREIGHT_CUSTOMER, sale.FREIGHT_SHARED):
        title = "TRANSPORT / FREIGHT  (your share is added to this invoice)"
        lines += [
            ("YOUR SHARE - added to this invoice", share),
            ("WE HAVE PAID - to the transporter", we_paid),
            ("YOU PAY THE TRANSPORTER - balance on delivery", you_pay),
        ]
        note = (
            f"Your share of the freight, Rs. {_rs(share)}, is included in this invoice. Anything you pay "
            f"the transporter directly (balance Rs. {_rs(you_pay)}) may be deducted from your payment to us."
        )
    elif mode == sale.FREIGHT_BILL:
        title = "TRANSPORT / FREIGHT  (billed on a separate transport invoice)"
        lines += [("Transport invoice amount", share)]
        note = (
            f"Freight is billed separately on transport invoice {sale.transport_invoice_no or '-'}. "
            f"It is not part of this goods invoice."
        )
    else:
        note = "The freight is to be settled directly between you and the transporter."

    money_rows = [[_p(label, st["bold"] if label.isupper() or "PAY" in label or "SHARE" in label else st["base"]),
                   _p(f"Rs. {_rs(value)}", big)]
                  for label, value in lines]
    money_table = Table(money_rows, colWidths=[WIDTH * 0.42, WIDTH * 0.18])
    money_table.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -2), 0.25, FREIGHT_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))

    left = [_p(title, head), Spacer(1, 3)]
    left += [_p(line, st["small"]) for line in details]
    right = [money_table, Spacer(1, 4), _p(note, st["small"])]

    box = Table([[left, right]], colWidths=[WIDTH * 0.36, WIDTH * 0.64])
    box.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1.2, FREIGHT_BORDER),
        ("BACKGROUND", (0, 0), (-1, -1), FREIGHT_FILL),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return KeepTogether([box])


def _quantity_text(sale):
    """"12.5 ton (12500 kg)" when everything is priced per kg, else the plain quantities."""
    units = {item.product.rate_unit_label for item in sale.items.select_related("product__rate_unit")}
    if units == {"kg"}:
        return f"{sale.total_ton:.3f} ton ({qty_str(sale.total_quantity_kg)} kg)"
    return f"{qty_str(sale.total_bags)} qty"


def _logo(company):
    """The company's uploaded logo, scaled to fit 24 mm, or None."""
    if not getattr(company, "logo", None):
        return None
    try:
        from reportlab.lib.utils import ImageReader

        with company.logo.open("rb") as handle:
            data = BytesIO(handle.read())
        width, height = ImageReader(data).getSize()
        data.seek(0)
        scale = min(24 * mm / width, 20 * mm / height)
        return Image(data, width=width * scale, height=height * scale)
    except Exception:
        return None


def _scaled_image(field, max_w, max_h):
    """An uploaded image (signature, stamp) scaled to fit max_w x max_h, or None."""
    if not field:
        return None
    try:
        from reportlab.lib.utils import ImageReader

        with field.open("rb") as handle:
            data = BytesIO(handle.read())
        width, height = ImageReader(data).getSize()
        data.seek(0)
        scale = min(max_w / width, max_h / height)
        return Image(data, width=width * scale, height=height * scale)
    except Exception:
        return None


def _signature_area(company, show_signature=None, show_stamp=None):
    """
    What goes between "For <company>" and "Authorised Signatory": the
    uploaded stamp and signature when switched on (company setting, or the
    choice made when printing), else empty space to sign by hand.
    """
    if show_signature is None:
        show_signature = getattr(company, "show_signature_on_invoice", True)
    if show_stamp is None:
        show_stamp = getattr(company, "show_stamp_on_invoice", True)
    stamp = _scaled_image(getattr(company, "stamp_image", None), 22 * mm, 22 * mm) if show_stamp else None
    sign = _scaled_image(getattr(company, "signature_image", None), 36 * mm, 15 * mm) if show_signature else None
    if stamp is None and sign is None:
        return Spacer(1, 16 * mm)
    cells = [stamp or "", sign or ""]
    area = Table([cells], colWidths=[25 * mm, 38 * mm], hAlign="RIGHT")
    area.setStyle(TableStyle([
        ("ALIGN", (0, 0), (0, 0), "CENTER"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return area


def _with_state_code(state, gstin):
    """'Bihar (10)' - GST invoices name the state code with the place of supply."""
    code = (gstin or "")[:2]
    if state and code.isdigit():
        return f"{state} ({code})"
    return state or "-"


def build_invoice_pdf(company, sale, show_signature=None, show_stamp=None):
    """
    Return the invoice PDF as bytes. show_signature / show_stamp: None uses
    the company's setting; True / False is the choice made when printing.
    """
    st = _styles()
    # Lines of the same product from different mills print as one line.
    from ..services.sale_service import invoice_lines

    items = invoice_lines(sale)
    status = sale_payment_status(company, sale)
    half = WIDTH / 2

    story = []

    # ---- title strip -------------------------------------------------------
    title = "TAX INVOICE" if sale.is_tax_invoice else "BILL OF SUPPLY"
    story.append(_box(
        [[_p("Original for recipient", st["small"]), _p(title, st["title"]),
          _p(sale.invoice_no, ParagraphStyle("r", parent=st["small"], alignment=TA_RIGHT))]],
        [WIDTH * 0.3, WIDTH * 0.4, WIDTH * 0.3],
        extra=[("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEAFTER", (0, 0), (-2, -1), 0, colors.white)],
    ))

    # ---- seller ------------------------------------------------------------
    address = ", ".join(
        part.strip() for part in [company.address, company.city, company.state, company.pincode]
        if part and part.strip()
    )
    contact = " | ".join(x for x in [
        f"Mobile: {company.mobile}" if company.mobile else "",
        f"Email: {company.email}" if company.email else "",
    ] if x)
    tax_ids = " | ".join(x for x in [
        f"GSTIN: {company.gst_number}" if company.gst_number else "",
        f"PAN: {company.pan_number}" if company.pan_number else "",
    ] if x)

    seller = [_p(company.company_name, st["company"])]
    for line in (address, contact, tax_ids):
        if line:
            seller.append(_p(line, st["center"]))
    logo = _logo(company)
    if logo is not None:
        # Logo on the left, name and details centred in the rest.
        header = Table([[logo, seller]], colWidths=[28 * mm, WIDTH - 28 * mm - 12])
        header.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ]))
        seller_cell = [header]
    else:
        seller_cell = seller
    story.append(_box([[seller_cell]], [WIDTH], extra=[("TOPPADDING", (0, 0), (-1, -1), 7),
                                                        ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))

    # ---- invoice + transport ----------------------------------------------
    def kv_table(pairs, width):
        rows = [[_p(k, st["label"]), _p(v, st["base"])] for k, v in pairs]
        table = Table(rows, colWidths=[width * 0.38, width * 0.62])
        table.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return table

    inner = half - 10
    invoice_pairs = [
        ("Invoice No.", sale.invoice_no),
        ("Invoice Date", f"{sale.sale_date:%d-%m-%Y}"),
    ]
    if (sale.order_id or "").strip():
        invoice_pairs.append(("Order ID", sale.order_id.strip()))
    if sale.due_date:
        invoice_pairs.append(("Due Date", f"{sale.due_date:%d-%m-%Y}"))
    invoice_pairs.append(("Place of Supply", _with_state_code(sale.place_of_supply, sale.customer_gst)))
    invoice_pairs.append(("Reverse Charge", "No"))

    dispatch_pairs = [("Vehicle No.", sale.vehicle_number or "-")]
    if sale.broker_id:
        dispatch_pairs.append(("Broker", sale.broker.broker_name))
    dispatch_pairs.append(("Quantity", _quantity_text(sale)))

    story.append(_box(
        [[[_p("Invoice Details", st["bold"]), Spacer(1, 3), kv_table(invoice_pairs, inner)],
          [_p("Dispatch Details", st["bold"]), Spacer(1, 3), kv_table(dispatch_pairs, inner)]]],
        [half, half],
    ))

    # ---- buyer -------------------------------------------------------------
    def party(heading, address_text):
        block = [_p(heading, st["label"]), _p(sale.customer_name, st["bold"])]
        if address_text:
            block.append(_p(address_text, st["base"]))
        if sale.customer_gst:
            block.append(_rich(f"GSTIN: <b>{escape(sale.customer_gst)}</b>", st["base"]))
        if sale.place_of_supply:
            block.append(_p(f"State: {sale.place_of_supply}", st["base"]))
        mobile = getattr(sale.customer, "mobile", "") if sale.customer_id else ""
        if mobile:
            block.append(_p(f"Mobile: {mobile}", st["base"]))
        return block

    story.append(_box(
        [[party("BILL TO", sale.billing_address),
          party("SHIP TO", sale.shipping_address or sale.billing_address)]],
        [half, half],
    ))

    # ---- item lines --------------------------------------------------------
    # Product, quantity, rate, amount and GST - nothing else.
    widths_mm = [8, 52, 15, 24, 20, 22, 11, 17, 17]       # = 186 mm
    widths = [w * mm for w in widths_mm]
    head = ["#", "Product", "HSN", "Quantity", "Rate", "Amount", "GST%", "GST", "Total"]
    rows = [[_p(h, st["th"] if i < 3 else st["th_right"]) for i, h in enumerate(head)]]

    for index, item in enumerate(items, start=1):
        product = item.product
        # "10 bag" with "500 kg" under it when the rate is per kg.
        quantity = [_p(f"{qty_str(item.bag_count)} {product.unit_label}", st["right"])]
        if Decimal(item.bag_weight or 1) != 1 or product.unit_label != product.rate_unit_label:
            quantity.append(_p(f"{qty_str(item.total_weight)} {product.rate_unit_label}",
                               ParagraphStyle("qs", parent=st["small"], alignment=TA_RIGHT)))
        rows.append([
            _p(index, st["base"]),
            _p(product.name, st["bold"]),
            _p(product.hsn_code or "-", st["base"]),
            quantity,
            _p(f"{qty_str(item.rate_per_kg)}/{product.rate_unit_label}", st["right"]),
            _p(_rs(item.amount), st["right"]),
            _p(f"{item.gst_percent:g}" if item.gst_percent else "-", st["right"]),
            _p(_rs(item.gst_amount) if item.gst_amount else "-", st["right"]),
            _p(_rs(item.line_total), st["right_bold"]),
        ])

    if not items:
        rows.append(["", _p("No lines", st["base"])] + [""] * 7)

    rows.append([
        "", _p("Total", st["bold"]), "",
        _p(qty_str(sale.total_bags), st["right_bold"]),
        "",
        _p(_rs(sale.taxable_amount), st["right_bold"]),
        "",
        _p(_rs(sale.gst_amount), st["right_bold"]),
        _p(_rs(sale.taxable_amount + sale.gst_amount), st["right_bold"]),
    ])

    item_table = Table(rows, colWidths=widths, repeatRows=1)
    item_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, BORDER),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, GRID),
        ("BACKGROUND", (0, 0), (-1, 0), SHADE),
        ("BACKGROUND", (0, -1), (-1, -1), SHADE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(item_table)

    # ---- words, bank, QR | totals -----------------------------------------
    left_w = WIDTH * 0.56
    right_w = WIDTH - left_w

    bank_lines = [f"A/C Name: {company.bank_account_name or company.company_name}"]
    if company.bank_account_no:
        bank_lines.append(f"A/C No: {company.bank_account_no}")
    if company.bank_name:
        bank_lines.append(f"Bank: {company.bank_name}" + (f", {company.bank_branch}" if company.bank_branch else ""))
    if company.bank_ifsc:
        bank_lines.append(f"IFSC: {company.bank_ifsc}")
    if company.upi_id:
        bank_lines.append(f"UPI: {company.upi_id}")

    qr, caption = _qr_image(company, sale, status["due"])
    bank_block = [_p("Bank / Payment Details", st["label"])] + [_p(line, st["base"]) for line in bank_lines]
    if qr is not None:
        qr_cell = [qr, _p(caption, ParagraphStyle("c", parent=st["small"], alignment=TA_CENTER))]
        bank_and_qr = Table([[bank_block, qr_cell]], colWidths=[left_w - 10 - 28 * mm, 28 * mm])
        bank_and_qr.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
    else:
        bank_and_qr = bank_block

    left = [
        _p("Amount in Words", st["label"]),
        _p(amount_in_words(sale.total_amount), st["bold"]),
        Spacer(1, 6),
        bank_and_qr,
    ]

    total_rows = [("Taxable Amount", _rs(sale.taxable_amount))]
    if sale.cgst_amount:
        total_rows.append(("CGST", _rs(sale.cgst_amount)))
        total_rows.append(("SGST", _rs(sale.sgst_amount)))
    if sale.igst_amount:
        total_rows.append(("IGST", _rs(sale.igst_amount)))
    # Freight only when it is part of this invoice's total (B, C).
    if sale.freight_on_invoice:
        total_rows.append(("Freight", _rs(sale.freight_on_invoice)))
    # Loading hamali the buyer pays (billed on this invoice).
    if getattr(sale, "hamali_on_invoice", 0):
        total_rows.append(("Hamali / Loading", _rs(sale.hamali_on_invoice)))
    if sale.round_off:
        total_rows.append(("Round Off", f"{sale.round_off:+.2f}"))
    grand_index = len(total_rows)
    total_rows.append(("Invoice Total (Rs.)", _rs(sale.total_amount)))
    # No CD, brokerage, freight settlement, received or balance lines: those
    # are settled inside the app and shown on the settlement statement -
    # unless this sale asks for CD / brokerage to be printed: then they come
    # below the total, for information ("Less: ...", "Net payable"). The
    # taxable value, GST and the invoice total are the same either way.
    from ..services.sale_service import invoice_deduction_lines

    less_lines, net_payable = invoice_deduction_lines(sale)
    for line in less_lines:
        total_rows.append((line["label"], "- " + _rs(line["amount"])))
    if less_lines:
        total_rows.append(("Net Payable (Rs.)", _rs(net_payable)))

    totals = Table(
        [[_p(k, st["bold"] if i == grand_index else st["base"]),
          _p(v, st["right_bold"] if i == grand_index else st["right"])]
         for i, (k, v) in enumerate(total_rows)],
        colWidths=[right_w * 0.55, right_w * 0.45],
    )
    totals.setStyle(TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LINEABOVE", (0, grand_index), (-1, grand_index), 0.8, BORDER),
        ("LINEBELOW", (0, grand_index), (-1, grand_index), 0.8, BORDER),
        ("BACKGROUND", (0, grand_index), (-1, grand_index), SHADE),
    ]))

    summary = _box([[left, totals]], [left_w, right_w],
                   extra=[("RIGHTPADDING", (1, 0), (1, 0), 0), ("LEFTPADDING", (1, 0), (1, 0), 0),
                          ("TOPPADDING", (1, 0), (1, 0), 0)])

    bottom = [summary]

    # ---- terms | signature -------------------------------------------------
    if (company.invoice_terms or "").strip():
        terms = [line.strip() for line in company.invoice_terms.splitlines() if line.strip()]
    else:
        terms = [f"{i}. {t}" for i, t in enumerate(DEFAULT_TERMS, start=1)]

    terms_block = [_p("Terms and Conditions", st["label"]), _p("E. & O.E.", st["small"])]
    terms_block += [_p(t, st["small"]) for t in terms]
    if sale.notes:
        # The sale's note stands out on the invoice: bold, normal size.
        terms_block += [Spacer(1, 4), _p("Note: " + sale.notes, st["bold"])]

    sign_block = [
        _p(f"For {company.company_name}", st["right_bold"]),
        _signature_area(company, show_signature, show_stamp),
        _p("Authorised Signatory", st["right"]),
    ]
    bottom.append(_box([[terms_block, sign_block]], [WIDTH * 0.62, WIDTH * 0.38]))

    # Totals, bank, terms and signature always stay together on one page.
    story.append(KeepTogether(bottom))

    # ---- page furniture ----------------------------------------------------
    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#6b7280"))
        canvas.drawString(MARGIN, MARGIN / 2, f"{company.company_name} · {sale.invoice_no}")
        canvas.drawRightString(PAGE_W - MARGIN, MARGIN / 2, f"Page {doc.page}")
        canvas.drawCentredString(PAGE_W / 2, MARGIN / 2, "This is a computer generated invoice.")
        # ---- cancelled invoice: red "CANCELLED" watermark + reason (core/services/cancellation.py)
        if getattr(sale, "is_cancelled", False):
            canvas.setFillColor(colors.HexColor("#dc2626"))
            canvas.drawString(MARGIN, PAGE_H - MARGIN / 2,
                              f"CANCELLED on {sale.cancelled_at:%d %b %Y} - {sale.cancel_reason}"[:150]
                              if sale.cancelled_at else "CANCELLED")
            canvas.setFillAlpha(0.18)
            canvas.setFont("Helvetica-Bold", 90)
            canvas.translate(PAGE_W / 2, PAGE_H / 2)
            canvas.rotate(35)
            canvas.drawCentredString(0, 0, "CANCELLED")
        canvas.restoreState()

    out = BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title=f"Invoice {sale.invoice_no}",
        author=company.company_name,
        subject=f"Invoice to {sale.customer_name}",
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


def build_transport_invoice_pdf(company, sale):
    """
    The freight for one trip on its own page. Returns the PDF as bytes.

    D (separate transport invoice): a TRANSPORT INVOICE billing the freight
    to the buyer. Every other arrangement: a TRANSPORT SLIP - printed only if
    the user wants it - with the trip, the total freight and who pays what
    (FOR: all by us; advance: our advance and the balance the buyer pays the
    driver). The figures are in the app either way.
    """
    from ..services.sale_service import settlement

    st = _styles()
    figures = settlement(sale)
    is_invoice = sale.freight_borne_by == sale.FREIGHT_BILL
    if not is_invoice:
        return _transport_slip(company, sale, figures, st)
    amount = figures["freight_customer_share"]
    paid_direct = figures["freight_paid_by_party"]
    half = WIDTH / 2
    story = []

    story.append(_box(
        [[_p("Original for recipient", st["small"]), _p("TRANSPORT INVOICE", st["title"]),
          _p(sale.transport_invoice_no, ParagraphStyle("r", parent=st["small"], alignment=TA_RIGHT))]],
        [WIDTH * 0.3, WIDTH * 0.4, WIDTH * 0.3],
        extra=[("VALIGN", (0, 0), (-1, -1), "MIDDLE")],
    ))

    address = ", ".join(p.strip() for p in [company.address, company.city, company.state, company.pincode] if p and p.strip())
    seller = [_p(company.company_name, st["company"])]
    for line in (address, f"GSTIN: {company.gst_number}" if company.gst_number else ""):
        if line:
            seller.append(_p(line, st["center"]))
    story.append(_box([[seller]], [WIDTH]))

    left = [_p("BILL TO", st["label"]), _p(sale.customer_name, st["bold"])]
    if sale.billing_address:
        left.append(_p(sale.billing_address, st["base"]))
    if sale.customer_gst:
        left.append(_p(f"GSTIN: {sale.customer_gst}", st["base"]))
    right = [
        _p(f"Transport Invoice No.: {sale.transport_invoice_no}", st["bold"]),
        _p(f"Date: {sale.sale_date:%d-%m-%Y}", st["base"]),
        _p(f"Against goods invoice: {sale.invoice_no}", st["base"]),
        _p(f"Vehicle: {sale.vehicle_number or '-'}", st["base"]),
        _p(f"Transporter: {sale.transporter_name or '-'}", st["base"]),
    ]
    story.append(_box([[left, right]], [half, half]))

    rows = [[_p("Description", st["th"]), _p("Amount (Rs.)", st["th_right"])]]
    description = f"Freight charges for goods invoice {sale.invoice_no} dated {sale.sale_date:%d-%m-%Y}"
    if sale.transport_rate_per_ton:
        from ..services.sale_service import freight_rate_text

        description += f" ({freight_rate_text(sale, figures['freight_kg'], figures['freight_bags'])})"
    rows.append([_p(description, st["base"]), _p(_rs(amount), st["right"])])
    rows.append([_p("Invoice Total", st["bold"]), _p(_rs(amount), st["right_bold"])])
    if paid_direct:
        rows.append([_p("Less: paid by you to the transporter", st["base"]), _p("- " + _rs(paid_direct), st["right"])])
        rows.append([_p("Balance payable to us", st["bold"]), _p(_rs(max(amount - paid_direct, Decimal("0"))), st["right_bold"])])
    table = Table(rows, colWidths=[WIDTH * 0.75, WIDTH * 0.25])
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, GRID),
        ("BACKGROUND", (0, 0), (-1, 0), SHADE),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(table)

    story.append(_box(
        [[[_p("Amount in Words", st["label"]), _p(amount_in_words(amount), st["bold"])],
          [_p(f"For {company.company_name}", st["right_bold"]), Spacer(1, 14 * mm),
           _p("Authorised Signatory", st["right"])]]],
        [WIDTH * 0.6, WIDTH * 0.4],
    ))

    out = BytesIO()
    doc = SimpleDocTemplate(
        out, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN,
        title=f"Transport invoice {sale.transport_invoice_no}", author=company.company_name,
    )
    doc.build(story)
    return out.getvalue()


def _transport_slip(company, sale, figures, st):
    """A record of the trip's freight for arrangements other than D."""
    half = WIDTH / 2
    story = []
    number = sale.transport_invoice_no or "-"
    story.append(_box(
        [[_p("Transport record", st["small"]), _p("TRANSPORT SLIP", st["title"]),
          _p(number, ParagraphStyle("r", parent=st["small"], alignment=TA_RIGHT))]],
        [WIDTH * 0.3, WIDTH * 0.4, WIDTH * 0.3],
        extra=[("VALIGN", (0, 0), (-1, -1), "MIDDLE")],
    ))
    seller = [_p(company.company_name, st["company"])]
    if company.gst_number:
        seller.append(_p(f"GSTIN: {company.gst_number}", st["center"]))
    story.append(_box([[seller]], [WIDTH]))

    left = [_p("CONSIGNEE", st["label"]), _p(sale.customer_name, st["bold"])]
    if sale.shipping_address or sale.billing_address:
        left.append(_p(sale.shipping_address or sale.billing_address, st["base"]))
    right = [
        _p(f"Slip No.: {number}", st["bold"]),
        _p(f"Date: {sale.sale_date:%d-%m-%Y}", st["base"]),
        _p(f"Goods invoice: {sale.invoice_no}", st["base"]),
        _p(f"Vehicle: {sale.vehicle_number or '-'}", st["base"]),
        _p("Driver: " + (" / ".join(x for x in [sale.driver_name, sale.driver_mobile] if x) or "-"), st["base"]),
        _p(f"Transporter: {sale.transporter_name or '-'}", st["base"]),
        _p(f"Quantity: {_quantity_text(sale)}", st["base"]),
    ]
    story.append(_box([[left, right]], [half, half]))

    total = figures["freight_total"]
    rows = [[_p("Freight", st["th"]), _p("Amount (Rs.)", st["th_right"])]]
    description = f"Total freight for this trip ({sale.get_freight_borne_by_display()})"
    if sale.transport_rate_per_ton:
        from ..services.sale_service import freight_rate_text

        description += " - " + freight_rate_text(sale, figures["freight_kg"], figures["freight_bags"])
    rows.append([_p(description, st["base"]), _p(_rs(total), st["right_bold"])])
    if sale.freight_borne_by == sale.FREIGHT_ADVANCE:
        rows.append([_p("Advance paid by consignor to the driver", st["base"]), _p(_rs(figures["freight_paid_by_us"]), st["right"])])
        rows.append([_p("Balance payable by consignee to the driver on delivery", st["bold"]),
                     _p(_rs(figures["freight_payable_by_buyer"]), st["right_bold"])])
    elif sale.freight_borne_by in (sale.FREIGHT_US, sale.FREIGHT_INCLUDED):
        rows.append([_p("Freight is paid by the consignor. Nothing is payable by the consignee.", st["base"]), _p("-", st["right"])])
    elif sale.freight_borne_by == sale.FREIGHT_SUPPLIER:
        rows.append([_p("Freight is paid by the supplier. Nothing is payable by the consignee.", st["base"]), _p("-", st["right"])])
    else:
        if figures["freight_paid_by_us"]:
            rows.append([_p("Paid by consignor to the driver", st["base"]), _p(_rs(figures["freight_paid_by_us"]), st["right"])])
        balance = max(total - figures["freight_paid_by_us"], Decimal("0"))
        rows.append([_p("Balance payable to the driver", st["bold"]), _p(_rs(balance), st["right_bold"])])
    table = Table(rows, colWidths=[WIDTH * 0.75, WIDTH * 0.25])
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, GRID),
        ("BACKGROUND", (0, 0), (-1, 0), SHADE),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(table)
    story.append(_box(
        [[[_p("Driver's signature", st["label"]), Spacer(1, 14 * mm)],
          [_p(f"For {company.company_name}", st["right_bold"]), Spacer(1, 14 * mm),
           _p("Authorised Signatory", st["right"])]]],
        [WIDTH * 0.5, WIDTH * 0.5],
    ))

    out = BytesIO()
    doc = SimpleDocTemplate(
        out, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN,
        title=f"Transport slip {number}", author=company.company_name,
    )
    doc.build(story)
    return out.getvalue()


@login_required
def sale_transport_invoice_pdf(request, sale_id):
    """
    The transport invoice (D) or, for any other trip with freight, an
    optional transport slip. The TRN number is given the first time it is
    printed.
    """
    from django.http import Http404

    from ..services.invoice_number import next_number

    company = company_of(request)
    sale = tenant_object_or_404(Sale.objects.select_related("customer"), request, sale_id)
    if not sale.can_print_transport_slip:
        raise Http404("This sale has no freight in your books.")
    if not sale.transport_invoice_no:
        sale.transport_invoice_no = next_number(company, "TRN", sale.sale_date)
        sale.save(update_fields=["transport_invoice_no"])

    response = HttpResponse(build_transport_invoice_pdf(company, sale), content_type="application/pdf")
    disposition = "attachment" if request.GET.get("download") else "inline"
    response["Content-Disposition"] = f'{disposition}; filename="Transport_{sale.transport_invoice_no}.pdf"'
    return response


@login_required
def sale_invoice_pdf(request, sale_id):
    company = company_of(request)
    sale = tenant_object_or_404(Sale.objects.select_related("customer"), request, sale_id)

    def choice(name):
        # ?signature=0 / ?stamp=0 prints without it, =1 with it; absent = company setting.
        value = request.GET.get(name)
        return None if value not in ("0", "1") else value == "1"

    pdf = build_invoice_pdf(company, sale, show_signature=choice("signature"), show_stamp=choice("stamp"))

    response = HttpResponse(pdf, content_type="application/pdf")
    # inline: opens in the browser's PDF viewer; ?download=1 saves the file.
    disposition = "attachment" if request.GET.get("download") else "inline"
    response["Content-Disposition"] = f'{disposition}; filename="Invoice_{sale.invoice_no}.pdf"'
    return response


def build_statement_pdf(company, sale):
    """
    The settlement statement for the party after unloading: weight sent and
    received, value on the received weight, cash discount, brokerage and
    freight cuts, what is due, and what has been received so far.
    """
    from ..services.sale_service import settlement

    st = _styles()
    figures = settlement(sale)
    status = sale_payment_status(company, sale)
    story = []

    story.append(_box(
        [[_p("SETTLEMENT STATEMENT", st["title"])]], [WIDTH],
        extra=[("VALIGN", (0, 0), (-1, -1), "MIDDLE")],
    ))

    address = ", ".join(p.strip() for p in [company.address, company.city, company.state, company.pincode] if p and p.strip())
    seller = [_p(company.company_name, st["company"])]
    if address:
        seller.append(_p(address, st["center"]))
    if company.gst_number:
        seller.append(_p(f"GSTIN: {company.gst_number}", st["center"]))
    story.append(_box([[seller]], [WIDTH]))

    half = WIDTH / 2
    left = [
        _p("PARTY", st["label"]), _p(sale.customer_name, st["bold"]),
        _p(sale.billing_address or "", st["base"]),
    ]
    if sale.customer_gst:
        left.append(_p(f"GSTIN: {sale.customer_gst}", st["base"]))
    right = [
        _p("TRUCK", st["label"]),
        _p(f"Invoice {sale.invoice_no} dated {sale.sale_date:%d-%m-%Y}", st["base"]),
        _p(f"Vehicle: {sale.vehicle_number or '-'}", st["base"]),
        _p(f"Unloaded: {sale.unload_date:%d-%m-%Y}" if sale.unload_date else "Unloaded: not yet", st["base"]),
    ]
    if sale.broker_id:
        right.append(_p(f"Broker: {sale.broker.broker_name}", st["base"]))
    story.append(_box([[left, right]], [half, half]))

    lines = [
        ("Weight sent", f"{figures['dispatched_kg']} kg"),
        ("Weight received", f"{figures['received_kg']} kg" + ("" if figures["unloaded"] else " (expected)")),
        ("Short in transit", f"{figures['weight_loss_kg']} kg"),
        ("Invoice total (Rs.)", _rs(sale.total_amount)),
        ("Value on received weight (Rs.)", _rs(figures["party_value"])),
    ]
    if figures["cash_discount"]:
        if sale.cash_discount_type == sale.CD_PERCENT:
            cd_label = f"Less: cash discount {qty_str(sale.cash_discount_percent)}%"
        elif sale.cash_discount_type == sale.CD_PER_TON:
            cd_label = f"Less: cash discount Rs. {qty_str(sale.cash_discount_percent)}/ton"
        else:
            cd_label = "Less: cash discount"
        lines.append((cd_label, "- " + _rs(figures["cash_discount"])))
    if figures["brokerage_cut"]:
        lines.append(("Less: brokerage (paid by party to broker)", "- " + _rs(figures["brokerage_cut"])))
    if figures["other_deductions"]:
        note = f" ({sale.other_deductions_note})" if sale.other_deductions_note else ""
        lines.append((f"Less: other deductions{note}", "- " + _rs(figures["other_deductions"])))
    lines.append(("Goods payable (Rs.)", _rs(figures["goods_payable"])))
    if sale.freight_borne_by == sale.FREIGHT_ADVANCE:
        if sale.freight_advance_recover and figures["freight_paid_by_us"]:
            lines.append(("Add: freight advance paid by us to the driver", "+ " + _rs(figures["freight_paid_by_us"])))
        if figures["freight_outstanding"]:
            lines.append(("Add: freight balance not paid to the driver", "+ " + _rs(figures["freight_outstanding"])))
    elif figures["freight_adjustment"] < 0:
        lines.append(("Less: freight paid by party to the driver", "- " + _rs(figures["freight_paid_by_party"])))
    elif figures["freight_adjustment"] > 0:
        lines.append(("Add: freight advance paid by us", "+ " + _rs(figures["freight_adjustment"])))
    total_index = len(lines)
    lines.append(("NET AMOUNT PAYABLE (Rs.)", _rs(figures["net_receivable"])))
    lines.append(("Received so far", _rs(status["paid"])))
    lines.append(("BALANCE DUE (Rs.)", _rs(status["due"])))

    table = Table(
        [[_p(k, st["bold"] if i in (total_index, len(lines) - 1) else st["base"]),
          _p(v, st["right_bold"] if i in (total_index, len(lines) - 1) else st["right"])]
         for i, (k, v) in enumerate(lines)],
        colWidths=[WIDTH * 0.68, WIDTH * 0.32],
    )
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, GRID),
        ("BACKGROUND", (0, total_index), (-1, total_index), SHADE),
        ("BACKGROUND", (0, -1), (-1, -1), SHADE),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    story.append(Spacer(1, 6))
    story.append(_p("Amount in words: " + amount_in_words(figures["net_receivable"]), st["bold"]))

    bank = [f"A/C Name: {company.bank_account_name or company.company_name}"]
    if company.bank_account_no:
        bank.append(f"A/C No: {company.bank_account_no}")
    if company.bank_name:
        bank.append(f"Bank: {company.bank_name}" + (f", {company.bank_branch}" if company.bank_branch else ""))
    if company.bank_ifsc:
        bank.append(f"IFSC: {company.bank_ifsc}")
    if company.upi_id:
        bank.append(f"UPI: {company.upi_id}")
    story.append(Spacer(1, 8))
    story.append(_box(
        [[[_p("Pay to", st["label"])] + [_p(line, st["base"]) for line in bank],
          [_p(f"For {company.company_name}", st["right_bold"]), Spacer(1, 14 * mm),
           _p("Authorised Signatory", st["right"])]]],
        [WIDTH * 0.6, WIDTH * 0.4],
    ))

    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=MARGIN, bottomMargin=MARGIN,
                            title=f"Settlement {sale.invoice_no}", author=company.company_name)
    doc.build(story)
    return out.getvalue()


@login_required
def sale_statement_pdf(request, sale_id):
    company = company_of(request)
    sale = tenant_object_or_404(Sale.objects.select_related("customer", "broker"), request, sale_id)
    response = HttpResponse(build_statement_pdf(company, sale), content_type="application/pdf")
    disposition = "attachment" if request.GET.get("download") else "inline"
    response["Content-Disposition"] = f'{disposition}; filename="Settlement_{sale.invoice_no}.pdf"'
    return response
