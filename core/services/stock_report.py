"""
Stock report: opening, bought, sold and closing quantity per product and pack
size for a period, valued at landed cost. Used by the Stock page, its PDF /
Excel downloads and the API (`GET /api/v1/reports/stock/`).

One row = one product in one pack size, because the same product moves in
different packs (rice in 25 kg and 50 kg bags) and a bag of one is not a bag
of the other.

Quantities are in packs (PurchaseItem.bag_count / SaleItem.bag_count):

    opening   = bought before `from` - sold before `from`
    purchased = bought from `from` to `to`   (by purchase date)
    sold      = sold from `from` to `to`     (by sale date)
    closing   = opening + purchased - sold   (the balance on `to`)

Value at cost (closing balance only):

    The lots still holding stock on `to` are worked out FIFO from the lot
    breakup of each sale (SaleLot) dated up to `to`. Their landed cost per
    rate unit (bill rate + share of freight / labour / own expenses, no GST,
    from sale_service.lot_cost_per_kg) is averaged, weighted by quantity, per
    product and pack size, and

        value = closing packs x pack size x that average cost.

    For `to` = today this is exactly what the dashboard's "Stock value at
    cost" does (dashboard.stock_overview), so the two agree. When no lot is
    left on `to` but the balance is still positive (old sales saved before
    lots existed), the weighted average landed cost of every lot of that
    product and pack size bought up to `to` is used instead. A negative or
    zero balance is worth nothing.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import Product, PurchaseItem, SaleItem, SaleLot
from core.services.sale_service import lot_cost_per_kg, money
from core.utils import qty_str

ZERO = Decimal("0")


def financial_year_start(today=None):
    """1 April of the current Indian financial year."""
    today = today or timezone.localdate()
    year = today.year if today.month >= 4 else today.year - 1
    return date(year, 4, 1)


def _key(product_id, pack_size):
    # Decimal("50") == Decimal("50.000") and they hash alike, so one key per
    # real pack size whatever the stored precision.
    return (product_id, Decimal(pack_size or 0))


def pack_label(product, pack_size):
    """'Sona Masoori (50 kg bag)', 'Marie 200g (24 pcs ctn)', 'Cement' (pack size 1, same unit)."""
    size = Decimal(pack_size or 0)
    if product.rate_unit_id and product.rate_unit_id != product.unit_id:
        detail = _("%(size)s %(rate_unit)s %(unit)s") % {
            "size": qty_str(size), "rate_unit": product.rate_unit_label, "unit": product.unit_label,
        }
    elif size != 1:
        detail = _("%(size)s per %(unit)s") % {"size": qty_str(size), "unit": product.unit_label}
    else:
        return product.name
    return f"{product.name} ({detail})"


def _lot_costs(company, date_to, product_ids):
    """
    {key: (rate units, value)} of the lots still holding stock on `date_to`,
    and the same over every lot bought up to `date_to` (the fallback).
    """
    sold = {
        row["purchase_item"]: Decimal(row["bags"] or 0)
        for row in SaleLot.objects.for_company(company)
        .filter(sale__sale_date__lte=date_to)
        .values("purchase_item").annotate(bags=Sum("bag_count"))
    }
    lots = (
        PurchaseItem.objects.for_company(company)
        .filter(purchase__purchase_date__lte=date_to, product_id__in=product_ids)
        .select_related("purchase")
        .order_by("purchase__purchase_date", "purchase__id", "id")
    )

    cache = {}
    remaining = defaultdict(lambda: [ZERO, ZERO])
    every = defaultdict(lambda: [ZERO, ZERO])
    for lot in lots:
        lot.purchase.company = company          # saves a query per purchase
        cost = Decimal(lot_cost_per_kg(lot, cache) or 0)
        size = Decimal(lot.bag_weight or 0)
        key = _key(lot.product_id, size)

        bought = Decimal(lot.bag_count or 0)
        every[key][0] += bought * size
        every[key][1] += bought * size * cost

        left = bought - sold.get(lot.id, ZERO)
        if left > 0:
            remaining[key][0] += left * size
            remaining[key][1] += left * size * cost
    return remaining, every


def _avg(pair):
    units, value = pair
    return (value / units) if units else ZERO


def _qty_totals(rows):
    """Quantity totals only make sense when every row counts in the same unit."""
    units = {row["unit"] for row in rows}
    if len(units) != 1:
        return {"unit": None, "opening": None, "purchased": None, "sold": None, "closing": None}
    return {
        "unit": units.pop(),
        "opening": sum((r["opening"] for r in rows), ZERO),
        "purchased": sum((r["purchased"] for r in rows), ZERO),
        "sold": sum((r["sold"] for r in rows), ZERO),
        "closing": sum((r["closing"] for r in rows), ZERO),
    }


def stock_report(company, date_from, date_to, category=None, search=None, hide_zero=False):
    """
    The stock report for one company.

    `category` is a ProductCategory, its id, or None for all. `search`
    matches product name / SKU. `hide_zero` drops rows whose closing balance
    is zero. Returns {"rows", "groups", "totals", "date_from", "date_to"}.
    """
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    products = Product.objects.for_company(company).select_related("category", "unit", "rate_unit")
    if category:
        products = products.filter(category_id=getattr(category, "pk", category))
    search = (search or "").strip()
    if search:
        products = products.filter(Q(name__icontains=search) | Q(sku__icontains=search))
    products = {p.id: p for p in products}
    ids = list(products)

    figures = defaultdict(lambda: {"opening": ZERO, "purchased": ZERO, "sold": ZERO})

    before, within = Q(purchase__purchase_date__lt=date_from), Q(purchase__purchase_date__range=(date_from, date_to))
    for row in (
        PurchaseItem.objects.for_company(company)
        .filter(product_id__in=ids, purchase__purchase_date__lte=date_to)
        .values("product", "bag_weight")
        .annotate(before=Sum("bag_count", filter=before), within=Sum("bag_count", filter=within))
    ):
        entry = figures[_key(row["product"], row["bag_weight"])]
        entry["opening"] += Decimal(row["before"] or 0)
        entry["purchased"] += Decimal(row["within"] or 0)

    before, within = Q(sale__sale_date__lt=date_from), Q(sale__sale_date__range=(date_from, date_to))
    for row in (
        SaleItem.objects.for_company(company)
        .filter(product_id__in=ids, sale__sale_date__lte=date_to)
        .values("product", "bag_weight")
        .annotate(before=Sum("bag_count", filter=before), within=Sum("bag_count", filter=within))
    ):
        entry = figures[_key(row["product"], row["bag_weight"])]
        entry["opening"] -= Decimal(row["before"] or 0)
        entry["sold"] += Decimal(row["within"] or 0)

    # Active products never bought or sold up to `to` still get a (zero) row,
    # so the list shows the whole catalogue.
    traded = {product_id for product_id, _size in figures}
    for product in products.values():
        if product.id not in traded and product.is_active:
            figures[_key(product.id, product.default_pack_size or 1)]

    remaining, every = _lot_costs(company, date_to, ids) if figures else ({}, {})

    rows = []
    for key, entry in figures.items():
        product = products[key[0]]
        size = key[1]
        closing = entry["opening"] + entry["purchased"] - entry["sold"]
        if hide_zero and closing == 0:
            continue

        avg_cost = _avg(remaining[key]) if key in remaining else ZERO
        if not avg_cost and key in every:
            avg_cost = _avg(every[key])
        value = money(max(closing, ZERO) * size * avg_cost)

        rows.append({
            "product": product,
            "product_id": product.id,
            "name": product.name,
            "label": pack_label(product, size),
            "category": product.category.name if product.category_id else "",
            "category_id": product.category_id,
            "unit": product.unit_label,
            "rate_unit": product.rate_unit_label,
            "pack_size": size,
            "opening": entry["opening"],
            "purchased": entry["purchased"],
            "sold": entry["sold"],
            "closing": closing,
            "closing_units": closing * size,
            "avg_cost": money(avg_cost),
            "value": value,
        })

    # Category by category (uncategorised last), then product, then pack size.
    rows.sort(key=lambda r: (r["category"] == "", r["category"].lower(), r["name"].lower(), r["pack_size"]))

    groups = []
    for row in rows:
        if not groups or groups[-1]["category_id"] != row["category_id"]:
            groups.append({
                "category": row["category"] or _("No category"),
                "category_id": row["category_id"],
                "rows": [],
            })
        groups[-1]["rows"].append(row)
    for group in groups:
        group["value"] = money(sum((r["value"] for r in group["rows"]), ZERO))
        group.update(_qty_totals(group["rows"]))

    totals = {"value": money(sum((r["value"] for r in rows), ZERO)), "count": len(rows)}
    totals.update(_qty_totals(rows))

    return {
        "rows": rows,
        "groups": groups,
        "totals": totals,
        "date_from": date_from,
        "date_to": date_to,
    }


def row_as_dict(row):
    """A row with plain strings, for the API and CSV."""
    return {
        "product": row["product_id"],
        "product_name": row["name"],
        "label": row["label"],
        "category": row["category_id"],
        "category_name": row["category"],
        "unit": row["unit"],
        "rate_unit": row["rate_unit"],
        "pack_size": qty_str(row["pack_size"]),
        "opening": qty_str(row["opening"]),
        "purchased": qty_str(row["purchased"]),
        "sold": qty_str(row["sold"]),
        "closing": qty_str(row["closing"]),
        "closing_units": qty_str(row["closing_units"]),
        "avg_cost": str(row["avg_cost"]),
        "value": str(row["value"]),
    }
