"""
Correcting money already entered: edit or delete a Payment, or the amount
"received while entering the invoice" (Sale.advance_received).

Every correction runs in one transaction with the payment row locked
(select_for_update) and writes a PaymentAudit row with the values before and
after, the fields that changed, the reason and the user.

No balance is stored on a payment, so nothing has to be recomputed after an
edit or a delete: every ledger (customer, supplier, broker), the trade
register, the dashboard and the API add the payments up afresh. A deleted
payment is removed outright, so the balances are exactly what they would be
had it never been entered; the audit row keeps a copy of it.

The one stored figure is Sale.balance_amount (invoice net - money received
with it); it is worked out again when the advance on a sale is corrected.

Rules, the same as the "add" screens:
    amount above zero; a mode; a date that is not in the future;
    an invoice must belong to the same party and must not be cancelled.
Paying more than is due is allowed (the extra works as an advance), exactly
as when adding.
"""

from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import Payment, PaymentAudit, Purchase, Sale

MIN_REASON = 5

FIELDS = ("amount", "payment_mode", "payment_date", "notes", "sale", "purchase")


class CorrectionError(Exception):
    """A correction that is not allowed. `errors` maps field -> message."""

    def __init__(self, errors):
        if isinstance(errors, str):
            errors = {"general": errors}
        self.errors = errors
        super().__init__("; ".join(str(v) for v in errors.values()))


# --------------------------------------------------------------------------
# Reading what was typed
# --------------------------------------------------------------------------

def parse_amount(raw):
    try:
        return Decimal(str(raw if raw is not None else "").replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def parse_date(raw):
    if isinstance(raw, date):
        return raw
    try:
        return date.fromisoformat(str(raw or "").strip())
    except ValueError:
        return None


def check_reason(reason):
    reason = (reason or "").strip()
    if len(reason) < MIN_REASON:
        raise CorrectionError({"reason": _("Give a reason (at least %(n)s characters).") % {"n": MIN_REASON}})
    return reason[:300]


def check_values(amount, payment_mode, payment_date):
    """The add screens' rules. Returns errors {field: message}."""
    errors = {}
    if amount is None:
        errors["amount"] = _("Enter the amount, in rupees.")
    elif amount <= 0:
        errors["amount"] = _("The amount must be more than zero.")
    elif amount != amount.quantize(Decimal("0.01")):
        errors["amount"] = _("Use at most 2 decimals (paise).")
    if not (payment_mode or "").strip():
        errors["payment_mode"] = _("Choose the mode.")
    if payment_date is None:
        errors["payment_date"] = _("Enter a valid date.")
    elif payment_date > timezone.localdate():
        errors["payment_date"] = _("A payment cannot be dated in the future.")
    return errors


# --------------------------------------------------------------------------
# Who the money belongs to
# --------------------------------------------------------------------------

def party_of(payment):
    """(customer, mill, broker) the payment is booked to."""
    customer = payment.customer
    if customer is None and payment.related_type == "sale" and payment.broker_id is None and payment.sale_id:
        customer = payment.sale.customer     # old receipts were linked to the sale only
    return customer, payment.mill, payment.broker


def party_name(payment):
    customer, mill, broker = party_of(payment)
    if payment.related_type == "purchase" and mill:
        return mill.mill_name
    if broker is not None:
        return broker.broker_name
    if customer is not None:
        return customer.customer_name
    if payment.sale_id:
        return payment.sale.customer_name
    return ""


def invoice_choices(company, payment):
    """
    The invoices this payment may be moved to (same party, not cancelled),
    or None when its kind has no invoice (broker commission).
    """
    from core.services.customer_ledger import collected_by_broker

    customer, mill, broker = party_of(payment)
    if payment.related_type == "purchase":
        if mill is None:
            return Purchase.objects.none()
        return Purchase.objects.for_company(company).active().filter(mill=mill).order_by("-purchase_date", "-id")
    if payment.related_type == "sale":
        sales = Sale.objects.for_company(company).active().order_by("-sale_date", "-id")
        if broker is not None:
            return sales.filter(broker=broker, collect_from=Sale.COLLECT_FROM_BROKER)
        if customer is not None:
            return [s for s in sales.filter(customer=customer).select_related("broker") if not collected_by_broker(s)]
        return sales.filter(id=payment.sale_id) if payment.sale_id else sales.none()
    return None


def snapshot(payment):
    """The payment as plain JSON values."""
    return {
        "related_type": payment.related_type,
        "amount": str(Decimal(payment.amount or 0).quantize(Decimal("0.01"))),
        "payment_mode": payment.payment_mode or "",
        "payment_date": payment.payment_date.isoformat() if payment.payment_date else None,
        "notes": payment.notes or "",
        "sale": payment.sale_id,
        "sale_invoice_no": payment.sale.invoice_no if payment.sale_id else None,
        "purchase": payment.purchase_id,
        "purchase_invoice_no": payment.purchase.invoice_no if payment.purchase_id else None,
        "customer": payment.customer_id,
        "mill": payment.mill_id,
        "broker": payment.broker_id,
    }


def _audit(company, payment, action, before, after, reason, user, *, changed=None, kind=PaymentAudit.KIND_PAYMENT):
    customer, mill, broker = party_of(payment)
    if changed is None:
        changed = [key for key in FIELDS if before.get(key) != after.get(key)]
    return PaymentAudit.objects.create(
        company=company,
        payment=payment if action != PaymentAudit.ACTION_DELETE and payment.pk else None,
        payment_ref=payment.pk if kind == PaymentAudit.KIND_PAYMENT else None,
        kind=kind,
        related_type=payment.related_type,
        action=action,
        customer=customer,
        mill=mill,
        broker=broker,
        # The invoice it is (or was, when moved to on account) against, so the
        # correction shows on that invoice's page too.
        sale_id=payment.sale_id or before.get("sale"),
        purchase_id=payment.purchase_id or before.get("purchase"),
        party_name=party_name(payment)[:150],
        before=before,
        after=after,
        changed_fields=changed,
        reason=reason,
        user=user if getattr(user, "pk", None) else None,
    )


def _locked(company, payment_id):
    try:
        return (
            Payment.objects.select_for_update()
            .select_related("sale", "sale__customer", "purchase", "customer", "mill", "broker")
            .get(company=company, pk=payment_id)
        )
    except Payment.DoesNotExist:
        raise CorrectionError(_("This payment no longer exists."))


# --------------------------------------------------------------------------
# Edit / delete a payment
# --------------------------------------------------------------------------

UNSET = object()


def edit_payment(company, payment_id, user, *, amount, payment_mode, payment_date, notes="",
                 reason, invoice=UNSET):
    """
    Change amount, mode, date, notes and (customer receipts and supplier
    payments) the invoice it is against - never the party. `invoice` is a
    Sale / Purchase id, None for "on account", or UNSET to leave it.
    Returns the PaymentAudit row.
    """
    errors = check_values(amount, payment_mode, payment_date)
    try:
        reason = check_reason(reason)
    except CorrectionError as error:
        errors.update(error.errors)
    if errors:
        raise CorrectionError(errors)

    with transaction.atomic():
        payment = _locked(company, payment_id)
        before = snapshot(payment)

        if invoice is not UNSET:
            _move_invoice(company, payment, invoice)

        payment.amount = amount
        payment.payment_mode = payment_mode.strip()[:50]
        payment.payment_date = payment_date
        payment.notes = (notes or "").strip()[:500]

        after = snapshot(payment)
        changed = [key for key in FIELDS if before.get(key) != after.get(key)]
        if not changed:
            raise CorrectionError(_("Nothing was changed."))

        payment.save()
        return _audit(company, payment, PaymentAudit.ACTION_EDIT, before, after, reason, user, changed=changed)


def _move_invoice(company, payment, invoice_id):
    """Point the payment at another invoice of the same party (or on account)."""
    if invoice_id in ("", None):
        invoice_id = None
    else:
        try:
            invoice_id = int(invoice_id)
        except (TypeError, ValueError):
            raise CorrectionError({"invoice": _("Choose an invoice from the list.")})

    current = payment.sale_id if payment.related_type == "sale" else payment.purchase_id
    if invoice_id == current:
        return

    choices = invoice_choices(company, payment)
    if choices is None:
        raise CorrectionError({"invoice": _("This kind of payment is not against an invoice.")})
    allowed = {obj.id: obj for obj in choices}
    if invoice_id is not None and invoice_id not in allowed:
        raise CorrectionError({"invoice": _("Choose an invoice of the same party that is not cancelled.")})

    customer, mill, broker = party_of(payment)
    if payment.related_type == "sale":
        if invoice_id is None and customer is None and broker is None:
            raise CorrectionError({"invoice": _("This receipt has no customer, so it must stay against its invoice.")})
        # Keep the party on the row itself, so "on account" still belongs to it.
        if broker is None and payment.customer_id is None and customer is not None:
            payment.customer = customer
        payment.sale = allowed.get(invoice_id)
    else:
        payment.purchase = allowed.get(invoice_id)


def delete_payment(company, payment_id, user, reason):
    """Remove a payment; the audit keeps a full copy. Returns the PaymentAudit row."""
    reason = check_reason(reason)
    with transaction.atomic():
        payment = _locked(company, payment_id)
        before = snapshot(payment)
        audit = _audit(company, payment, PaymentAudit.ACTION_DELETE, before, {}, reason, user,
                       changed=list(FIELDS[:4]))
        payment.delete()
        return audit


# --------------------------------------------------------------------------
# Money received with the invoice (Sale.advance_received)
# --------------------------------------------------------------------------

def _advance_snapshot(sale):
    return {
        "related_type": "sale",
        "amount": str(Decimal(sale.advance_received or 0).quantize(Decimal("0.01"))),
        "payment_mode": sale.advance_mode or "",
        "payment_date": sale.sale_date.isoformat() if sale.sale_date else None,
        "sale": sale.id,
        "sale_invoice_no": sale.invoice_no,
    }


def _refresh_balance(sale):
    """Sale.balance_amount = what the party owes on the invoice - money received with it."""
    from core.services.customer_ledger import receivable

    sale.balance_amount = receivable(sale) - Decimal(sale.advance_received or 0)


def correct_sale_advance(company, sale_id, user, *, amount, payment_mode, reason):
    """
    Edit (amount > 0) or remove (amount 0) the money received with an invoice.
    The date stays the invoice date. Returns the PaymentAudit row.
    """
    errors = {}
    if amount is None or amount < 0:
        errors["amount"] = _("Enter the amount, in rupees (0 removes it).")
    elif amount != amount.quantize(Decimal("0.01")):
        errors["amount"] = _("Use at most 2 decimals (paise).")
    elif amount > 0 and not (payment_mode or "").strip():
        errors["payment_mode"] = _("Choose the mode.")
    try:
        reason = check_reason(reason)
    except CorrectionError as error:
        errors.update(error.errors)
    if errors:
        raise CorrectionError(errors)

    with transaction.atomic():
        try:
            sale = Sale.objects.select_for_update().get(company=company, pk=sale_id)
        except Sale.DoesNotExist:
            raise CorrectionError(_("This invoice no longer exists."))
        if sale.is_cancelled:
            raise CorrectionError(_("This invoice is cancelled; it cannot be changed."))
        if not sale.advance_received:
            raise CorrectionError(_("Nothing was received with this invoice."))

        before = _advance_snapshot(sale)
        sale.advance_received = amount
        sale.advance_mode = (payment_mode or "").strip()[:50] if amount > 0 else ""
        _refresh_balance(sale)
        after = _advance_snapshot(sale) if amount > 0 else {}
        changed = [key for key in ("amount", "payment_mode") if before.get(key) != (after or {}).get(key)]
        if amount > 0 and not changed:
            raise CorrectionError(_("Nothing was changed."))
        sale.save(update_fields=["advance_received", "advance_mode", "balance_amount", "updated_at"])

        action = PaymentAudit.ACTION_EDIT if amount > 0 else PaymentAudit.ACTION_DELETE
        return PaymentAudit.objects.create(
            company=company,
            kind=PaymentAudit.KIND_SALE_ADVANCE,
            related_type="sale",
            action=action,
            customer=sale.customer,
            broker=sale.broker if sale.collect_from == Sale.COLLECT_FROM_BROKER else None,
            sale=sale,
            party_name=(sale.customer_name or "")[:150],
            before=before,
            after=after,
            changed_fields=changed,
            reason=reason,
            user=user if getattr(user, "pk", None) else None,
        )


def history_for(company, payment_ids=(), sale=None, purchase=None):
    """{payment id: [audit rows]} plus "advance": [...] for a sale's advance."""
    from django.db.models import Q

    query = Q(payment_ref__in=list(payment_ids))
    if sale is not None:
        query |= Q(sale=sale)
    if purchase is not None:
        query |= Q(purchase=purchase)
    result = {}
    for row in PaymentAudit.objects.for_company(company).filter(query).select_related("user"):
        key = "advance" if row.kind == PaymentAudit.KIND_SALE_ADVANCE else row.payment_ref
        result.setdefault(key, []).append(row)
    return result
