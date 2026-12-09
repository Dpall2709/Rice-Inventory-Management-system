"""
Cancelling a sale invoice or a purchase bill.

A cancelled document is never deleted: it stays on the lists, its page and
its PDF (with a red "Cancelled" banner and the reason), and its number stays
used, so it is never handed out again. It counts nowhere - every total of
sales or purchases goes through `Sale.objects.active()` /
`Purchase.objects.active()`. Cancellation cannot be undone.

Sale
    * Stock comes back: the sale's SaleLot rows (which lot each pack came out
      of, with its cost) are copied into DocumentCancellation.snapshot and
      deleted, so core.services.stock_moves no longer counts them as taken.
      The FIFO can sell those packs again. Its SaleItem lines stay (they are
      the invoice), and stock_moves.sold_per_product leaves out lines of
      cancelled sales.
    * Money already received is kept, not lost: every payment against the
      invoice becomes an "on account" receipt of the same party (customer,
      or the broker on a broker-collected truck), and money received with
      the invoice (advance) becomes an on-account receipt dated the invoice
      date. Each move is written to PaymentAudit. The party's balance then
      shows it as credit / applies it to their other invoices. A sale with no
      customer link and money received is refused (the money would have
      nobody to belong to) - delete or correct those payments first.
    * The broker's commission on it is no longer due (the sale is no longer
      in the broker's statement).

Purchase
    * Refused while any of its lots was sold (SaleLot) or used in production
      (StockConsumption) - the blocking sales / batches are listed.
    * Otherwise its lots stop counting as stock (stock queries leave out lots
      of cancelled purchases), the supplier's balance no longer includes it
      and its own expenses no longer count.
    * Payments against the bill become on-account payments to the same
      supplier (an advance with them), as for sales.
    * Production entries (internal purchases) are cancelled from production.
"""

from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import (
    DocumentCancellation, Payment, PaymentAudit, Purchase, PurchaseItem, Sale, SaleLot, StockConsumption,
)

MIN_REASON = 5


class CancelError(Exception):
    def __init__(self, message, blockers=None):
        self.message = message
        self.blockers = blockers or []
        super().__init__(message)


def _reason(reason):
    reason = (reason or "").strip()
    if len(reason) < MIN_REASON:
        raise CancelError(_("Give the reason for cancelling (at least %(n)s characters).") % {"n": MIN_REASON})
    return reason


def _money(value):
    return str(Decimal(value or 0).quantize(Decimal("0.01")))


# --------------------------------------------------------------------------
# Sale
# --------------------------------------------------------------------------

def sale_cancel_preview(company, sale):
    """What cancelling would do: payments moved, advance moved, or why it is refused."""
    from core.services.customer_ledger import collected_by_broker

    payments = list(
        Payment.objects.filter(company=company, sale=sale).order_by("payment_date", "id")
    )
    advance = Decimal(sale.advance_received or 0)
    via_broker = collected_by_broker(sale)
    owner = sale.broker if via_broker else sale.customer
    blockers = []
    if sale.is_cancelled:
        blockers.append(_("This invoice is already cancelled."))
    elif (payments or advance) and owner is None:
        blockers.append(_("Money was received against this invoice but it has no customer, so it cannot be "
                          "kept on account. Delete or correct those payments first."))
    return {
        "payments": payments,
        "advance": advance,
        "money_total": advance + sum((Decimal(p.amount) for p in payments), Decimal("0")),
        "owner": owner,
        "via_broker": via_broker,
        "lots": list(SaleLot.objects.filter(sale=sale).select_related("purchase_item__purchase", "mill")),
        "blockers": blockers,
    }


def _move_to_account(company, payment, document, reason, user, field):
    """Detach a payment from a cancelled document, keeping it with the party."""
    from core.services.payment_corrections import party_name, snapshot

    before = snapshot(payment)
    setattr(payment, field, None)
    if field == "sale" and payment.broker_id is None and payment.customer_id is None:
        payment.customer = document.customer
    payment.save()
    after = snapshot(payment)
    PaymentAudit.objects.create(
        company=company,
        payment=payment,
        payment_ref=payment.pk,
        related_type=payment.related_type,
        action=PaymentAudit.ACTION_EDIT,
        customer=payment.customer,
        mill=payment.mill,
        broker=payment.broker,
        sale=document if field == "sale" else None,
        purchase=document if field == "purchase" else None,
        party_name=party_name(payment)[:150],
        before=before,
        after=after,
        changed_fields=[field],
        reason=(_("Invoice %(no)s cancelled - moved to on account. %(reason)s")
                % {"no": document.invoice_no, "reason": reason})[:300],
        user=user if getattr(user, "pk", None) else None,
    )


@transaction.atomic
def cancel_sale(company, sale_id, user, reason):
    """Cancel a sale (see the module notes). Returns the DocumentCancellation."""
    reason = _reason(reason)

    # Same lock as save_sale: nobody sells from these lots while they come back.
    list(PurchaseItem.objects.for_company(company).select_for_update().values_list("id", flat=True))
    try:
        sale = Sale.objects.select_for_update().select_related("customer", "broker").get(company=company, pk=sale_id)
    except Sale.DoesNotExist:
        raise CancelError(_("This invoice no longer exists."))

    preview = sale_cancel_preview(company, sale)
    if preview["blockers"]:
        raise CancelError(preview["blockers"][0], preview["blockers"])

    lots = [
        {
            "sale_lot": lot.id, "sale_item": lot.sale_item_id, "purchase_item": lot.purchase_item_id,
            "purchase": lot.purchase_item.purchase_id,
            "bill": lot.purchase_item.purchase.purchase_ref or lot.purchase_item.purchase.invoice_no,
            "mill": lot.mill_id, "bag_count": str(lot.bag_count), "total_kg": str(lot.total_kg),
            "buy_rate_per_kg": str(lot.buy_rate_per_kg), "cost_per_kg": str(lot.cost_per_kg),
            "cost_amount": _money(lot.cost_amount),
        }
        for lot in preview["lots"]
    ]

    moved = []
    for payment in Payment.objects.select_for_update().filter(company=company, sale=sale).select_related("broker"):
        _move_to_account(company, payment, sale, reason, user, "sale")
        moved.append({"payment": payment.id, "amount": _money(payment.amount)})

    advance = Decimal(sale.advance_received or 0)
    advance_payment = None
    if advance > 0:
        via_broker = preview["via_broker"]
        advance_payment = Payment.objects.create(
            company=company,
            related_type="sale",
            customer=None if via_broker else sale.customer,
            broker=sale.broker if via_broker else None,
            amount=advance,
            payment_mode=sale.advance_mode or "Cash",
            payment_date=sale.sale_date,
            notes=_("Received with invoice %(no)s (cancelled)") % {"no": sale.invoice_no},
        )
        PaymentAudit.objects.create(
            company=company,
            payment=advance_payment,
            payment_ref=None,
            kind=PaymentAudit.KIND_SALE_ADVANCE,
            related_type="sale",
            action=PaymentAudit.ACTION_EDIT,
            customer=sale.customer,
            broker=sale.broker if via_broker else None,
            sale=sale,
            party_name=(sale.customer_name or "")[:150],
            before={"amount": _money(advance), "payment_mode": sale.advance_mode or "", "sale": sale.id,
                    "sale_invoice_no": sale.invoice_no, "payment_date": sale.sale_date.isoformat()},
            after={"amount": _money(advance), "moved_to_payment": advance_payment.id, "sale": None},
            changed_fields=["sale"],
            reason=(_("Invoice %(no)s cancelled - money received with it kept on account. %(reason)s")
                    % {"no": sale.invoice_no, "reason": reason})[:300],
            user=user if getattr(user, "pk", None) else None,
        )

    snapshot = {
        "invoice_no": sale.invoice_no,
        "total_amount": _money(sale.total_amount),
        "net_receivable": _money(sale.net_receivable),
        "broker_commission": _money(sale.broker_commission),
        "advance_received": _money(advance),
        "advance_mode": sale.advance_mode or "",
        "advance_payment": advance_payment.id if advance_payment else None,
        "payments_moved": moved,
        "lots": lots,
    }

    SaleLot.objects.filter(sale=sale).delete()

    sale.advance_received = Decimal("0")
    sale.status = Sale.STATUS_CANCELLED
    sale.cancelled_at = timezone.now()
    sale.cancelled_by = user if getattr(user, "pk", None) else None
    sale.cancel_reason = reason
    sale.save(update_fields=["advance_received", "status", "cancelled_at", "cancelled_by", "cancel_reason", "updated_at"])

    return DocumentCancellation.objects.create(
        company=company, sale=sale, reason=reason, snapshot=snapshot,
        user=user if getattr(user, "pk", None) else None,
    )


# --------------------------------------------------------------------------
# Purchase
# --------------------------------------------------------------------------

def purchase_blockers(company, purchase):
    """Sales and production batches that took goods out of this bill's lots."""
    sales = list(
        SaleLot.objects.filter(purchase_item__purchase=purchase)
        .values_list("sale_id", "sale__invoice_no").distinct().order_by("sale__invoice_no")
    )
    batches = list(
        StockConsumption.objects.filter(company=company, purchase_item__purchase=purchase)
        .values_list("source_id", "reference").distinct().order_by("reference")
    )
    return {"sales": sales, "batches": batches}


def purchase_cancel_preview(company, purchase):
    found = purchase_blockers(company, purchase)
    blockers = []
    if purchase.is_cancelled:
        blockers.append(_("This bill is already cancelled."))
    if purchase.is_production:
        blockers.append(_("This is a production entry; cancel the production batch instead."))
    if found["sales"]:
        blockers.append(_("Goods from this bill are already sold: %(list)s. Delete or cancel those sales first.")
                        % {"list": ", ".join(no for _id, no in found["sales"])})
    if found["batches"]:
        blockers.append(_("Goods from this bill were used in production: %(list)s. Cancel those batches first.")
                        % {"list": ", ".join(ref or str(pk) for pk, ref in found["batches"])})
    payments = list(
        Payment.objects.filter(company=company, related_type="purchase", purchase=purchase).order_by("payment_date", "id")
    )
    return {
        "payments": payments,
        "money_total": sum((Decimal(p.amount) for p in payments), Decimal("0")),
        "blocking_sales": found["sales"],
        "blocking_batches": found["batches"],
        "blockers": blockers,
    }


@transaction.atomic
def cancel_purchase(company, purchase_id, user, reason):
    """Cancel a supplier bill (see the module notes). Returns the DocumentCancellation."""
    reason = _reason(reason)

    # Lock the company's lots (as save_sale / complete_batch do) so nothing is
    # sold or consumed from this bill while it is being cancelled.
    list(PurchaseItem.objects.for_company(company).select_for_update().values_list("id", flat=True))
    try:
        purchase = (
            Purchase.all_objects.select_for_update().select_related("mill").get(company=company, pk=purchase_id)
        )
    except Purchase.DoesNotExist:
        raise CancelError(_("This bill no longer exists."))

    preview = purchase_cancel_preview(company, purchase)
    if preview["blockers"]:
        raise CancelError(preview["blockers"][0], preview["blockers"])

    moved = []
    for payment in (Payment.objects.select_for_update()
                    .filter(company=company, related_type="purchase", purchase=purchase).select_related("mill")):
        _move_to_account(company, payment, purchase, reason, user, "purchase")
        moved.append({"payment": payment.id, "amount": _money(payment.amount)})

    snapshot = {
        "invoice_no": purchase.invoice_no,
        "purchase_ref": purchase.purchase_ref,
        "total_amount": _money(purchase.total_amount),
        "own_expenses": _money(purchase.own_expense_total),
        "payments_moved": moved,
        "lots": [
            {"purchase_item": item.id, "product": item.product_id, "bag_count": str(item.bag_count),
             "bag_weight": str(item.bag_weight), "total_kg": str(item.total_kg)}
            for item in purchase.purchaseitem_set.all()
        ],
    }

    purchase.status = Purchase.STATUS_CANCELLED
    purchase.cancelled_at = timezone.now()
    purchase.cancelled_by = user if getattr(user, "pk", None) else None
    purchase.cancel_reason = reason
    purchase.save(update_fields=["status", "cancelled_at", "cancelled_by", "cancel_reason", "updated_at"])

    return DocumentCancellation.objects.create(
        company=company, purchase=purchase, reason=reason, snapshot=snapshot,
        user=user if getattr(user, "pk", None) else None,
    )
