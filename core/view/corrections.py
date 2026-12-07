"""
Correcting entries: edit / delete a payment, correct the money received with
an invoice, cancel a sale or a purchase, and the "Payment corrections" log.

Owner and manager only (staff get the usual "no permission" message); every
lookup is scoped to the logged-in company. The rules live in
core/services/payment_corrections.py and core/services/cancellation.py.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _

from core.models import Broker, Customer, Mill, Payment, PaymentAudit, Purchase, Sale
from core.permissions import manager_required
from core.services import cancellation, payment_corrections as pc
from core.services.periods import date_range
from core.tenancy import company_of, tenant_object_or_404

MODES = ["Cash", "UPI", "Bank", "Bank transfer", "Cheque"]


def _mode_choices(current=""):
    modes = list(MODES)
    if current and current not in modes:
        modes.append(current)
    return modes


def back_url(payment):
    """The page the payment is listed on."""
    if payment.related_type == "purchase":
        if payment.purchase_id:
            return reverse("purchase_detail", args=[payment.purchase_id])
        if payment.mill_id:
            return reverse("mill_report_detail", args=[payment.mill_id])
        return reverse("purchase_list")
    if payment.sale_id:
        return reverse("sale_detail", args=[payment.sale_id])
    if payment.broker_id:
        return reverse("broker_report_detail", args=[payment.broker_id])
    if payment.customer_id:
        return reverse("customer_ledger", args=[payment.customer_id])
    return reverse("sale_list")


def _next(request, default):
    target = request.POST.get("next") or request.GET.get("next") or ""
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                                  require_https=request.is_secure()):
        return target
    return default


# --------------------------------------------------------------------------
# Payments
# --------------------------------------------------------------------------

@login_required
@manager_required
def edit_payment(request, payment_id):
    company = company_of(request)
    payment = tenant_object_or_404(
        Payment.objects.select_related("sale", "purchase", "customer", "mill", "broker"), request, payment_id
    )
    back = _next(request, back_url(payment))
    choices = pc.invoice_choices(company, payment)
    values = {
        "amount": payment.amount,
        "payment_mode": payment.payment_mode,
        "payment_date": payment.payment_date.isoformat(),
        "notes": payment.notes or "",
        "invoice": str(payment.sale_id if payment.related_type == "sale" else payment.purchase_id or ""),
        "reason": "",
    }
    errors = {}

    if request.method == "POST":
        values = {key: request.POST.get(key, "") for key in values}
        try:
            pc.edit_payment(
                company, payment.id, request.user,
                amount=pc.parse_amount(values["amount"]),
                payment_mode=values["payment_mode"],
                payment_date=pc.parse_date(values["payment_date"]),
                notes=values["notes"],
                reason=values["reason"],
                invoice=values["invoice"] if choices is not None else pc.UNSET,
            )
        except pc.CorrectionError as error:
            errors = error.errors
        else:
            messages.success(request, _("Payment corrected. Every balance has been worked out again."))
            return redirect(back)

    return render(request, "core/corrections/payment_edit.html", {
        "payment": payment,
        "party": pc.party_name(payment),
        "values": values,
        "errors": errors,
        "modes": _mode_choices(payment.payment_mode),
        "invoices": choices,
        "history": payment.audits.select_related("user"),
        "back": back,
        "today": timezone.localdate(),
    })


@login_required
@manager_required
def delete_payment(request, payment_id):
    """Confirmation screen with a reason; the payment is then removed (a copy stays in the log)."""
    company = company_of(request)
    payment = tenant_object_or_404(
        Payment.objects.select_related("sale", "purchase", "customer", "mill", "broker"), request, payment_id
    )
    back = _next(request, back_url(payment))
    errors = {}
    reason = ""

    if request.method == "POST":
        reason = request.POST.get("reason", "")
        try:
            pc.delete_payment(company, payment.id, request.user, reason)
        except pc.CorrectionError as error:
            errors = error.errors
        else:
            messages.success(request, _("Payment of ₹ %(amount)s deleted.") % {"amount": payment.amount})
            return redirect(back)

    return render(request, "core/corrections/payment_delete.html", {
        "payment": payment,
        "party": pc.party_name(payment),
        "reason": reason,
        "errors": errors,
        "back": back,
    })


@login_required
@manager_required
def edit_sale_advance(request, sale_id):
    """Correct or remove the money received with an invoice."""
    company = company_of(request)
    sale = tenant_object_or_404(Sale, request, sale_id)
    back = reverse("sale_detail", args=[sale.id])
    if sale.is_cancelled or not sale.advance_received:
        messages.error(request, _("There is nothing to correct on this invoice."))
        return redirect(back)

    remove = request.GET.get("remove") == "1" or request.POST.get("remove") == "1"
    values = {"amount": "0" if remove else sale.advance_received, "payment_mode": sale.advance_mode, "reason": ""}
    errors = {}
    if request.method == "POST":
        values = {key: request.POST.get(key, "") for key in values}
        try:
            pc.correct_sale_advance(
                company, sale.id, request.user,
                amount=pc.parse_amount("0" if remove else values["amount"]),
                payment_mode=values["payment_mode"],
                reason=values["reason"],
            )
        except pc.CorrectionError as error:
            errors = error.errors
        else:
            messages.success(request, _("Money received with invoice %(no)s corrected.") % {"no": sale.invoice_no})
            return redirect(back)

    return render(request, "core/corrections/advance_edit.html", {
        "sale": sale,
        "values": values,
        "errors": errors,
        "remove": remove,
        "modes": _mode_choices(sale.advance_mode),
        "back": back,
    })


@login_required
@manager_required
def payment_corrections_log(request):
    """Every edited / deleted payment, filterable by party and date."""
    company = company_of(request)
    rows = PaymentAudit.objects.for_company(company).select_related("user", "sale", "purchase")

    party = request.GET.get("party", "")          # "customer:3", "mill:5", "broker:2"
    action = request.GET.get("action", "")
    payment_ref = request.GET.get("payment", "")
    q = request.GET.get("q", "").strip()
    date_from, date_to = date_range(request.GET)

    kind, _sep, ident = party.partition(":")
    if ident.isdigit() and kind in ("customer", "mill", "broker"):
        rows = rows.filter(**{f"{kind}_id": int(ident)})
    if action in (PaymentAudit.ACTION_EDIT, PaymentAudit.ACTION_DELETE):
        rows = rows.filter(action=action)
    if payment_ref.isdigit():
        rows = rows.filter(payment_ref=int(payment_ref))
    if q:
        rows = rows.filter(Q(party_name__icontains=q) | Q(reason__icontains=q)
                           | Q(sale__invoice_no__icontains=q) | Q(purchase__invoice_no__icontains=q))
    if date_from:
        rows = rows.filter(created_at__date__gte=date_from)
    if date_to:
        rows = rows.filter(created_at__date__lte=date_to)

    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "core/corrections/payment_log.html", {
        "page_obj": page,
        "rows": page.object_list,
        "party": party,
        "action": action,
        "q": q,
        "date_from": date_from,
        "date_to": date_to,
        "party_options": [
            (_("Customers"), [(f"customer:{c.id}", c.customer_name)
                              for c in Customer.objects.for_company(company).order_by("customer_name")]),
            (_("Suppliers"), [(f"mill:{m.id}", m.mill_name)
                              for m in Mill.objects.for_company(company).order_by("mill_name")]),
            (_("Brokers"), [(f"broker:{b.id}", b.broker_name)
                            for b in Broker.objects.for_company(company).order_by("broker_name")]),
        ],
        "querystring": params.urlencode(),
        "filtered": bool(party or action or payment_ref or q or date_from or date_to),
    })


# --------------------------------------------------------------------------
# Cancelling a sale / purchase
# --------------------------------------------------------------------------

@login_required
@manager_required
def cancel_sale(request, sale_id):
    company = company_of(request)
    sale = tenant_object_or_404(Sale.objects.select_related("customer", "broker"), request, sale_id)
    back = reverse("sale_detail", args=[sale.id])
    if sale.is_cancelled:
        messages.info(request, _("This invoice is already cancelled."))
        return redirect(back)

    reason = ""
    error = ""
    if request.method == "POST":
        reason = request.POST.get("reason", "")
        try:
            cancellation.cancel_sale(company, sale.id, request.user, reason)
        except cancellation.CancelError as exc:
            error = exc.message
        else:
            messages.success(request, _("Invoice %(no)s cancelled. Its goods are back in stock.") % {"no": sale.invoice_no})
            return redirect(back)

    return render(request, "core/corrections/cancel_document.html", {
        "kind": "sale",
        "document": sale,
        "preview": cancellation.sale_cancel_preview(company, sale),
        "reason": reason,
        "error": error,
        "back": back,
        "min_reason": cancellation.MIN_REASON,
    })


@login_required
@manager_required
def cancel_purchase(request, purchase_id):
    company = company_of(request)
    purchase = tenant_object_or_404(Purchase.objects.select_related("mill"), request, purchase_id)
    back = reverse("purchase_detail", args=[purchase.id])
    if purchase.is_cancelled:
        messages.info(request, _("This bill is already cancelled."))
        return redirect(back)

    reason = ""
    error = ""
    if request.method == "POST":
        reason = request.POST.get("reason", "")
        try:
            cancellation.cancel_purchase(company, purchase.id, request.user, reason)
        except cancellation.CancelError as exc:
            error = exc.message
        else:
            messages.success(request, _("Bill %(no)s cancelled. Its goods are out of stock.") % {"no": purchase.invoice_no})
            return redirect(back)

    return render(request, "core/corrections/cancel_document.html", {
        "kind": "purchase",
        "document": purchase,
        "preview": cancellation.purchase_cancel_preview(company, purchase),
        "reason": reason,
        "error": error,
        "back": back,
        "min_reason": cancellation.MIN_REASON,
    })
