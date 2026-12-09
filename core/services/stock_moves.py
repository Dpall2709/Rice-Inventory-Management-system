"""
What has gone OUT of stock - the one place every stock figure asks.

A stock lot is a PurchaseItem: a supplier purchase line, or the output of a
production batch (an internal "production" purchase, see Purchase.source).
Packs leave a lot in two ways:

    sold       SaleLot           (a sale line, tied to the lot it came from)
    consumed   StockConsumption  (raw material / packaging used by production)

    lot stock          = lot packs - sold out of it - consumed out of it
    stock per product  = packs in every lot - packs on every sale line
                         (old sales saved before lots existed count too)
                         - packs consumed

sale_service.stock_lots / product_stock / allocate, the stock report, the
dashboard and the product list all use these helpers, so production
consumption can never be forgotten by one screen and counted by another.

Cancelled documents (core/services/cancellation.py):
    * a cancelled sale's SaleLot rows are deleted when it is cancelled (a copy
      is kept in DocumentCancellation), so its packs are back in the lots;
      its SaleItem lines stay on the invoice and are left out here;
    * a cancelled purchase's lots are not stock at all: every stock query
      starts from `lots(company)`, which leaves them out.
"""

from collections import defaultdict
from decimal import Decimal

from django.db.models import Sum

from core.models import PurchaseItem, SaleItem, SaleLot, StockConsumption
from core.tenancy import DOCUMENT_CANCELLED

ZERO = Decimal("0")


def lots(company):
    """Every stock lot of the company - lots of cancelled purchases left out."""
    return PurchaseItem.objects.for_company(company).exclude(purchase__status=DOCUMENT_CANCELLED)


def consumed_per_lot(company, date_to=None):
    """{lot id: packs consumed by production}."""
    rows = StockConsumption.objects.for_company(company)
    if date_to is not None:
        rows = rows.filter(date__lte=date_to)
    return {
        row["purchase_item"]: Decimal(row["packs"] or 0)
        for row in rows.values("purchase_item").annotate(packs=Sum("bag_count"))
    }


def consumed_per_product(company, date_to=None):
    """{(product id, pack size): packs consumed by production}."""
    rows = StockConsumption.objects.for_company(company)
    if date_to is not None:
        rows = rows.filter(date__lte=date_to)
    return {
        (row["product"], Decimal(row["bag_weight"])): Decimal(row["packs"] or 0)
        for row in rows.values("product", "bag_weight").annotate(packs=Sum("bag_count"))
    }


def sold_per_lot(company, exclude_sale=None, date_to=None):
    lots = SaleLot.objects.for_company(company).exclude(sale__status=DOCUMENT_CANCELLED)
    if exclude_sale is not None and exclude_sale.pk:
        lots = lots.exclude(sale=exclude_sale)
    if date_to is not None:
        lots = lots.filter(sale__sale_date__lte=date_to)
    return {
        row["purchase_item"]: Decimal(row["bags"] or 0)
        for row in lots.values("purchase_item").annotate(bags=Sum("bag_count"))
    }


def sold_per_product(company, exclude_sale=None):
    """Packs sold per (product, pack size), counting old sales that have no lots."""
    items = SaleItem.objects.for_company(company).exclude(sale__status=DOCUMENT_CANCELLED)
    if exclude_sale is not None and exclude_sale.pk:
        items = items.exclude(sale=exclude_sale)
    return {
        (row["product"], Decimal(row["bag_weight"])): Decimal(row["bags"] or 0)
        for row in items.values("product", "bag_weight").annotate(bags=Sum("bag_count"))
    }


def _add(*maps):
    total = defaultdict(Decimal)
    for mapping in maps:
        for key, value in mapping.items():
            total[key] += Decimal(value or 0)
    return dict(total)


def taken_per_lot(company, exclude_sale=None, date_to=None):
    """{lot id: packs out of it} - sold plus consumed."""
    return _add(sold_per_lot(company, exclude_sale, date_to), consumed_per_lot(company, date_to))


def taken_per_product(company, exclude_sale=None):
    """{(product id, pack size): packs out} - sold plus consumed."""
    return _add(sold_per_product(company, exclude_sale), consumed_per_product(company))
