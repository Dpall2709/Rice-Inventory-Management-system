"""
Automatic hamali (loading / unloading labour).

One rule for purchases and sales, and the only place the amount is worked
out on the server (static/core/hamali.js mirrors it for the live total):

    amount = measure x rate x times

    measure  per kg / unit  -> total quantity in rate units
             per bag/packet -> packs handled (free packs too - they are
                               carried all the same)
             per quintal    -> quantity / 100
             per ton        -> quantity / 1000
    times    1 = handled once, 2 = handled twice (unload + stack, load + unload)

A rate of 0 means "typed by hand": the stored amount is left alone, so old
bills and one-off amounts keep working.

Where the amount goes:
    purchase -> the labour amount (on the mill's bill or your own expense);
                either way it is part of the landed cost per kg
    sale     -> loading_charge (your cost in the profit); when billed to the
                buyer it is also added to the invoice after GST
                (hamali_on_invoice) and is part of what they owe
"""

from decimal import Decimal, ROUND_HALF_UP

from core.models import (
    HAMALI_PER_PACK,
    HAMALI_PER_QTY,
    HAMALI_PER_QUINTAL,
    HAMALI_PER_TON,
)

DIVISOR = {
    HAMALI_PER_QTY: Decimal("1"),
    HAMALI_PER_QUINTAL: Decimal("100"),
    HAMALI_PER_TON: Decimal("1000"),
}


def _d(value):
    return Decimal(str(value or 0))


def hamali_amount(basis, rate, times, quantity, packs):
    """Rupees for `quantity` rate units in `packs` packs, to the paisa."""
    rate = _d(rate)
    times = int(times or 1)
    if rate <= 0 or times <= 0:
        return Decimal("0.00")
    if basis == HAMALI_PER_PACK:
        measure = _d(packs)
    else:
        measure = _d(quantity) / DIVISOR.get(basis, Decimal("1"))
    return (measure * rate * times).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def purchase_measure(items):
    """(quantity, packs) received on a purchase - free packs included."""
    quantity = packs = Decimal("0")
    for item in items:
        bags = _d(item.bag_count)
        quantity += bags * _d(item.bag_weight)
        packs += bags
    return quantity, packs


def sale_measure(items, weighbridge_kg=None):
    """(quantity, packs) loaded on a sale; the weighbridge weight wins."""
    quantity = packs = Decimal("0")
    for item in items:
        bags = _d(item.bag_count)
        quantity += bags * _d(item.bag_weight)
        packs += bags
    if weighbridge_kg:
        quantity = _d(weighbridge_kg)
    return quantity, packs


def apply_purchase_hamali(purchase, items):
    """The purchase's labour amount from its hamali rule, or None when typed by hand."""
    if _d(purchase.hamali_rate) <= 0:
        return None
    quantity, packs = purchase_measure(items)
    return hamali_amount(purchase.hamali_basis, purchase.hamali_rate, purchase.hamali_times, quantity, packs)


def apply_sale_hamali(sale, items):
    """
    Fill sale.loading_charge from the hamali rule (when a rate is set) and
    sale.hamali_on_invoice from it when it is billed to the buyer.
    """
    if _d(sale.hamali_rate) > 0:
        quantity, packs = sale_measure(items, sale.loading_weight_kg)
        sale.loading_charge = hamali_amount(sale.hamali_basis, sale.hamali_rate, sale.hamali_times, quantity, packs)
    sale.hamali_on_invoice = (
        _d(sale.loading_charge).quantize(Decimal("0.01")) if sale.hamali_billed else Decimal("0.00")
    )
    return sale.loading_charge


def company_defaults(company, side):
    """{'basis', 'rate', 'times'[, 'billed']} for 'purchase' or 'sale'."""
    if company is None:
        return {"basis": HAMALI_PER_QTY, "rate": Decimal("0"), "times": 1, "billed": False}
    data = {
        "basis": getattr(company, f"{side}_hamali_basis"),
        "rate": getattr(company, f"{side}_hamali_rate"),
        "times": getattr(company, f"{side}_hamali_times"),
    }
    if side == "sale":
        data["billed"] = company.sale_hamali_billed
    return data
