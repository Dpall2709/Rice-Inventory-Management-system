"""
Keeping sales in step with the purchases they were sold from.

A sale stores, per lot it took bags from (SaleLot), a snapshot of the lot's
landed cost. When the purchase is edited afterwards - rate corrected,
freight or hamali added, a scheme discount received - that snapshot goes
stale and the sale's profit is wrong. This module:

  1. checks an edit is safe for what was already sold
     (check_sold_lines): a sold line cannot be removed, change product or
     pack size, or drop below the quantity already sold;
  2. after the purchase is saved, re-costs every SaleLot of its lines
     (resync_sale_costs) and writes a CostRevision per changed lot.

Only cost fields move (buy_rate_per_kg, cost_per_kg, cost_amount). The
sale's price, quantities, GST, totals and the customer's balance are the
negotiated deal and are never changed. Profit everywhere is computed from
SaleLot, so it follows automatically.

Both run inside the caller's transaction.atomic(); the lots are locked
with select_for_update while they are counted and re-costed.
"""

from decimal import Decimal

from django.db.models import Sum
from django.utils.translation import gettext as _

from core.models import CostRevision, PurchaseItem, SaleLot, StockConsumption
from core.services.sale_service import lot_cost_per_kg, money
from core.utils import qty_str


def used_per_line(purchase):
    """{purchase item id: packs already taken out (sold)} for this purchase."""
    rows = (
        SaleLot.objects.filter(purchase_item__purchase=purchase)
        .values("purchase_item_id")
        .annotate(packs=Sum("bag_count"))
    )
    used = {row["purchase_item_id"]: Decimal(row["packs"] or 0) for row in rows}

    # Raw material / packaging used by production batches counts as used too.
    consumed = (
        StockConsumption.objects.filter(purchase_item__purchase=purchase)
        .values("purchase_item_id")
        .annotate(packs=Sum("bag_count"))
    )
    for row in consumed:
        item_id = row["purchase_item_id"]
        used[item_id] = used.get(item_id, Decimal("0")) + Decimal(row["packs"] or 0)
    return used


def _sales_of(purchase_item_id):
    """Where this line's stock went: sale numbers and production batch refs."""
    numbers = list(
        SaleLot.objects.filter(purchase_item_id=purchase_item_id)
        .values_list("sale__invoice_no", flat=True).distinct()[:5]
    )
    numbers += list(
        StockConsumption.objects.filter(purchase_item_id=purchase_item_id)
        .values_list("reference", flat=True).distinct()[:5]
    )
    return ", ".join(n for n in numbers if n) or "-"


def check_sold_lines(purchase, formset):
    """
    Add form errors for edits that would break sales already made from
    this bill. Returns True when the edit is safe.
    """
    if not purchase.pk:
        return True

    # Lock the bill's lines while we compare them with what was sold.
    list(PurchaseItem.objects.filter(purchase=purchase).select_for_update().values_list("id", flat=True))
    used = used_per_line(purchase)
    ok = True

    for item_form in formset.forms:
        item = item_form.instance
        if not item.pk or not used.get(item.pk):
            continue
        sold = used[item.pk]
        original = PurchaseItem.objects.get(pk=item.pk)
        data = getattr(item_form, "cleaned_data", None) or {}
        sales = _sales_of(item.pk)

        if data.get("DELETE"):
            item_form.add_error(None, _(
                "This line cannot be removed: %(qty)s packs of it are already sold or used in production (%(sales)s). "
                "Edit or delete those first."
            ) % {"qty": qty_str(sold), "sales": sales})
            ok = False
            continue

        product = data.get("product")
        if product is not None and product.pk != original.product_id:
            item_form.add_error("product", _(
                "Already sold from this line (%(sales)s) - the product cannot be changed."
            ) % {"sales": sales})
            ok = False

        weight = data.get("bag_weight")
        if weight is not None and Decimal(weight) != Decimal(original.bag_weight):
            item_form.add_error("bag_weight", _(
                "Already sold from this line (%(sales)s) - the pack size cannot be changed."
            ) % {"sales": sales})
            ok = False

        # bag_count is set from paid + free packs by the form.
        received = Decimal(item.bag_count or 0)
        if received < sold:
            item_form.add_error(None, _(
                "%(sold)s packs of this line are already sold or used in production (%(sales)s); "
                "the quantity received cannot be less than that."
            ) % {"sold": qty_str(sold), "sales": sales})
            ok = False

    return ok


def resync_sale_costs(purchase, user=None, reason=""):
    """
    Re-cost every sale lot taken from this purchase. Returns the list of
    CostRevision rows written (one per lot whose cost changed).
    """
    lots = list(
        SaleLot.objects.select_for_update()
        .filter(purchase_item__purchase=purchase)
        .select_related("purchase_item__purchase", "sale")
    )
    if not lots:
        return []

    cache = {}
    revisions = []
    for sale_lot in lots:
        lot = sale_lot.purchase_item
        new_cost_per_kg = money(lot_cost_per_kg(lot, cache))
        kg = Decimal(sale_lot.bag_count) * Decimal(lot.bag_weight)
        new_cost_amount = money(kg * new_cost_per_kg)
        new_rate = Decimal(lot.purchase_price or 0)

        unchanged = (
            Decimal(sale_lot.cost_per_kg) == new_cost_per_kg
            and Decimal(sale_lot.cost_amount) == new_cost_amount
            and Decimal(sale_lot.buy_rate_per_kg) == new_rate
        )
        if unchanged:
            continue

        revisions.append(CostRevision(
            company=purchase.company,
            purchase=purchase,
            sale=sale_lot.sale,
            sale_lot=sale_lot,
            user=user if getattr(user, "is_authenticated", False) else None,
            total_kg=kg,
            old_buy_rate=sale_lot.buy_rate_per_kg,
            new_buy_rate=new_rate,
            old_cost_per_kg=sale_lot.cost_per_kg,
            new_cost_per_kg=new_cost_per_kg,
            old_cost_amount=sale_lot.cost_amount,
            new_cost_amount=new_cost_amount,
            reason=(reason or _("Purchase %(ref)s edited") % {"ref": purchase.purchase_ref or purchase.invoice_no})[:200],
        ))
        sale_lot.buy_rate_per_kg = new_rate
        sale_lot.cost_per_kg = new_cost_per_kg
        sale_lot.cost_amount = new_cost_amount
        sale_lot.total_kg = kg
        sale_lot.save(update_fields=["buy_rate_per_kg", "cost_per_kg", "cost_amount", "total_kg"])

    CostRevision.objects.bulk_create(revisions)
    return revisions
