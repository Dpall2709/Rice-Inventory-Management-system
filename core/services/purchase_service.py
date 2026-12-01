"""
Purchase money maths, in one place.

    goods value (all item lines, free quantity not charged)
      - discount
      = taxable amount        (or the figure typed from the supplier's bill)
      + CGST + SGST, or IGST, or no tax at all   (or typed from the bill)
      + freight + labour
      - scheme discount / cashback
      + round off             (only when round-off is switched on)
      = total you owe the supplier

GST is charged on the value AFTER discount, which is how a GST bill works.
Freight and labour are added after tax here: on most trade bills they are
reimbursements rather than taxable supply. If a supplier charges GST on freight
too, enter it as an item line instead.

A taxable amount typed in by hand is spread over the lines in proportion to
their value, and each line's GST is worked out again on its new value - so
the lines, the costing and the stock value all agree with the bill.
"""

from decimal import Decimal, ROUND_HALF_UP

TWO_PLACES = Decimal("0.01")


def _money(value):
    return Decimal(value or 0).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _spread_taxable(items, target):
    """Rescale the lines' taxable values so they add up to `target` exactly."""
    current = sum((Decimal(item.taxable_amount or 0) for item in items), Decimal("0"))
    if not items or current == target:
        return
    if current <= 0:
        shares = [Decimal("0")] * len(items)
        shares[0] = target
    else:
        shares = [_money(Decimal(item.taxable_amount or 0) * target / current) for item in items]
        # Put the leftover paisa on the biggest line.
        biggest = max(range(len(items)), key=lambda i: shares[i])
        shares[biggest] += target - sum(shares, Decimal("0"))

    for item, taxable in zip(items, shares):
        item.taxable_amount = taxable
        item.gst_amount = _money(taxable * Decimal(item.gst_percent or 0) / Decimal("100"))
        item.line_total = item.taxable_amount + item.gst_amount


def compute_totals(items, tax_type, discount=0, freight=0, labour=0, manual=(None, None, None),
                   taxable_override=None, scheme_discount=0, round_off=True):
    """
    Work out every total for one purchase.

    `items` is a list of PurchaseItem objects (saved or not). Each one gets its
    computed fields filled in as a side effect, so the caller can just save them.

    `manual` is the hand-typed (cgst, sgst, igst) from the supplier's bill,
    None where the calculated figure should be used. `taxable_override` is the
    hand-typed taxable amount, or None.

    Returns a dictionary of the bill-level figures.
    """
    from core.services.gst import apply_manual, split_gst

    discount = Decimal(discount or 0)
    freight = Decimal(freight or 0)
    labour = Decimal(labour or 0)
    scheme_discount = Decimal(scheme_discount or 0)

    # 1. Goods value, before any discount. Free packs are not charged.
    def line_value(item):
        paid = max(Decimal(item.bag_count or 0) - Decimal(getattr(item, "free_bags", 0) or 0), Decimal("0"))
        return paid * Decimal(item.bag_weight or 0) * Decimal(item.purchase_price or 0)

    goods = sum((line_value(item) for item in items), Decimal("0"))

    if discount > goods:
        discount = goods

    # 2. Spread the bill-level discount across the lines in proportion to their
    #    value, so each line's GST is charged on its discounted value.
    for item in items:
        share = (line_value(item) / goods * discount) if goods else Decimal("0")

        if tax_type == "none":
            item.gst_percent = Decimal("0")

        item.compute(discount_share=share)

    # 2b. The supplier's own taxable figure, when typed in.
    if taxable_override is not None:
        _spread_taxable(items, _money(taxable_override))

    taxable_total = sum((Decimal(item.taxable_amount or 0) for item in items), Decimal("0"))
    gst_total = sum((Decimal(item.gst_amount or 0) for item in items), Decimal("0"))

    # 3. Split the tax the way this bill says - or as typed from the bill.
    cgst, sgst, igst = apply_manual(split_gst(gst_total, tax_type), manual, tax_type)

    # 4. Add the charges, take off the scheme, and round to whole rupees
    #    when round-off is on.
    before_round = taxable_total + cgst + sgst + igst + freight + labour - scheme_discount
    rounded = before_round.quantize(Decimal("1"), rounding=ROUND_HALF_UP) if round_off else _money(before_round)
    round_off_amount = rounded - before_round

    return {
        "goods_amount": _money(goods),
        "discount_amount": _money(discount),
        "taxable_amount": _money(taxable_total),
        "cgst_amount": _money(cgst),
        "sgst_amount": _money(sgst),
        "igst_amount": _money(igst),
        "freight_charge": _money(freight),
        "labour_charge": _money(labour),
        "scheme_discount": _money(scheme_discount),
        "round_off": _money(round_off_amount),
        "total_amount": _money(rounded),
    }


def calculated_gst(items, tax_type, discount=0, taxable_override=None):
    """
    The (cgst, sgst, igst) the app works out for a bill, ignoring manual GST
    figures (a typed taxable amount still counts, as GST follows it).
    """
    totals = compute_totals(items, tax_type, discount, taxable_override=taxable_override)
    return totals["cgst_amount"], totals["sgst_amount"], totals["igst_amount"]


def calculated_taxable(items, tax_type, discount=0):
    """The taxable amount from the lines alone (no typed figure)."""
    return compute_totals(items, tax_type, discount)["taxable_amount"]


def apply_totals(purchase, items, tax_type, discount=0, freight=0, labour=0):
    """
    Compute the totals (honouring manual taxable / GST, scheme discount and
    the round-off switch) and write them onto the purchase.
    """
    from core.services.gst import clear_unused_manual, manual_values

    purchase.tax_type = tax_type
    clear_unused_manual(purchase)
    totals = compute_totals(
        items, tax_type, discount, freight, labour,
        manual=manual_values(purchase),
        taxable_override=purchase.manual_taxable,
        scheme_discount=purchase.scheme_discount,
        round_off=purchase.round_off_enabled,
    )

    purchase.tax_type = tax_type
    for field, value in totals.items():
        setattr(purchase, field, value)

    return totals


def suggested_tax_type(company, mill):
    """
    A sensible default for the tax dropdown.

    Same state as your company -> CGST + SGST. Different state -> IGST. When
    either state is blank we cannot tell, so we suggest CGST + SGST.
    """
    company_state = (getattr(company, "state", "") or "").strip().lower()
    mill_state = (getattr(mill, "state", "") or "").strip().lower()

    if company_state and mill_state and company_state != mill_state:
        return "igst"

    return "cgst_sgst"
