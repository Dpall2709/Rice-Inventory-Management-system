"""
The "Today" strip at the top of the dashboard: what happened today and what
is still pending, in one glance.

    purchase bills today      count + amount
    sales bills today         count + amount
    trucks unloaded today     purchase trucks received at the godown
                              + sale trucks unloaded at the buyer
    pending stock             sale trucks dispatched but not yet unloaded /
                              settled (cleared = every truck unloaded)
    unloading charges         hamali / labour on purchases paid today, and
                              the amount still unpaid
    outstanding balances      customers (and brokers collecting) owe us,
                              we owe suppliers - the same figures as the
                              party pages (passed in from build_dashboard)

Cancelled documents are left out everywhere.
"""

from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from core.models import Purchase, PurchaseExpense, Sale
from core.tenancy import DOCUMENT_CANCELLED
from core.services.sale_service import money

ZERO = Decimal("0")

# Expense lines that are unloading / loading labour (hamali).
UNLOADING_CATEGORIES = PurchaseExpense.HAMALI_CATEGORIES


def _d(value):
    return value if value is not None else ZERO


def today_board(company, today=None, balances=None):
    today = today or timezone.localdate()

    purchases = Purchase.objects.for_company(company).active()
    sales = Sale.objects.for_company(company).active()

    bought = purchases.filter(purchase_date=today).aggregate(count=Count("id"), total=Sum("total_amount"))
    sold = sales.filter(sale_date=today).aggregate(count=Count("id"), total=Sum("total_amount"))

    unloaded_at_buyer = sales.filter(unload_date=today).count()
    received_at_godown = int(bought["count"] or 0)

    pending = sales.filter(unload_date__isnull=True).aggregate(
        count=Count("id"), kg=Sum("total_quantity_kg"), bags=Sum("total_bags"),
    )
    pending_count = int(pending["count"] or 0)
    oldest_pending = (
        sales.filter(unload_date__isnull=True).order_by("sale_date").values_list("sale_date", flat=True).first()
    )

    labour = PurchaseExpense.objects.filter(
        purchase__company=company, category__in=UNLOADING_CATEGORIES, purchase__source=Purchase.SOURCE_SUPPLIER,
    ).exclude(purchase__status=DOCUMENT_CANCELLED)
    paid_today = labour.filter(is_paid=True).filter(
        Q(paid_date=today)
        | Q(paid_date__isnull=True, expense_date=today)
        | Q(paid_date__isnull=True, expense_date__isnull=True, purchase__purchase_date=today)
    ).aggregate(total=Sum("amount"), count=Count("id"))
    unpaid = labour.filter(is_paid=False).aggregate(total=Sum("amount"), count=Count("id"))

    balances = balances or {}
    return {
        "date": today,
        "purchase_count": int(bought["count"] or 0),
        "purchase_amount": money(_d(bought["total"])),
        "sale_count": int(sold["count"] or 0),
        "sale_amount": money(_d(sold["total"])),
        "trucks_unloaded": unloaded_at_buyer + received_at_godown,
        "trucks_at_buyer": unloaded_at_buyer,
        "trucks_at_godown": received_at_godown,
        "pending_trucks": pending_count,
        "pending_kg": _d(pending["kg"]),
        "pending_bags": _d(pending["bags"]),
        "pending_days": (today - oldest_pending).days if oldest_pending else 0,
        "stock_cleared": pending_count == 0,
        "hamali_paid_today": money(_d(paid_today["total"])),
        "hamali_paid_count": int(paid_today["count"] or 0),
        "hamali_pending": money(_d(unpaid["total"])),
        "hamali_pending_count": int(unpaid["count"] or 0),
        "customers_owe": balances.get("customers_owe", ZERO),
        "customers_with_dues": balances.get("customers_with_dues", 0),
        "you_owe_suppliers": balances.get("you_owe_mills", ZERO),
        "suppliers_with_dues": balances.get("mills_with_dues", 0),
    }
