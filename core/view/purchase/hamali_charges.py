"""
Unloading / hamali charges: the labour you owe for purchases.

Each purchase's own labour, loading and unloading expenses
(PurchaseExpense with a hamali category) are either paid (is_paid,
paid_date) or still pending. Paid or not they are part of the landed cost;
this page is only about whether the labour has been paid yet.
"""

from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _

from core.models import Mill, Purchase, PurchaseExpense
from core.permissions import manager_required, role_of
from core.services.periods import date_range, period_chips
from core.tenancy import company_of, tenant_object_or_404


def hamali_expenses(company):
    """Every loading / unloading / labour expense of this company's supplier bills."""
    return (
        PurchaseExpense.objects.for_company(company)
        .filter(category__in=PurchaseExpense.HAMALI_CATEGORIES, purchase__source=Purchase.SOURCE_SUPPLIER)
        .exclude(purchase__status="cancelled")
        .select_related("purchase", "purchase__mill")
    )


@login_required
def hamali_charges(request):
    company = company_of(request)
    date_from, date_to = date_range(request.GET)
    mill_id = request.GET.get("mill", "")
    status = request.GET.get("status", "")

    rows = hamali_expenses(company)
    if date_from:
        rows = rows.filter(expense_date__gte=date_from)
    if date_to:
        rows = rows.filter(expense_date__lte=date_to)
    if mill_id.isdigit():
        rows = rows.filter(purchase__mill_id=int(mill_id))

    pending_total = sum((e.amount for e in rows if not e.is_paid), Decimal("0"))
    paid_total = sum((e.amount for e in rows if e.is_paid), Decimal("0"))

    if status == "pending":
        rows = rows.filter(is_paid=False)
    elif status == "paid":
        rows = rows.filter(is_paid=True)
    rows = rows.order_by("is_paid", "-expense_date", "-id")

    page = Paginator(rows, 50).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)

    return render(request, "core/hamali_charges.html", {
        "page_obj": page,
        "expenses": page.object_list,
        "mills": Mill.objects.for_company(company).order_by("mill_name"),
        "mill_id": mill_id,
        "status": status,
        "date_from": date_from,
        "date_to": date_to,
        "periods": period_chips(timezone.localdate(), date_from, date_to),
        "filtered": bool(mill_id or status or date_from or date_to),
        "querystring": params.urlencode(),
        "pending_total": pending_total,
        "paid_total": paid_total,
        "can_mark_paid": request.user.is_superuser or role_of(request) in ("owner", "manager"),
        "today": timezone.localdate(),
    })


@login_required
@manager_required
def mark_expense_paid(request, purchase_id, expense_id):
    """Record that a pending expense (usually hamali) has now been paid."""
    purchase = tenant_object_or_404(Purchase, request, purchase_id)
    expense = get_object_or_404(PurchaseExpense, id=expense_id, purchase=purchase)

    if request.method == "POST":
        try:
            paid_on = date.fromisoformat(request.POST.get("paid_date") or "")
        except ValueError:
            paid_on = timezone.localdate()
        if paid_on > timezone.localdate():
            paid_on = timezone.localdate()
        expense.is_paid = True
        expense.paid_date = paid_on
        if request.POST.get("payment_mode"):
            expense.payment_mode = request.POST["payment_mode"][:50]
        expense.save(update_fields=["is_paid", "paid_date", "payment_mode"])
        messages.success(request, _("₹ %(amount)s marked as paid on %(date)s.") % {
            "amount": expense.amount, "date": paid_on.strftime("%d %b %Y"),
        })

    back = request.POST.get("next") or ""
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return redirect(back)
    return redirect("purchase_detail", purchase_id=purchase.id)
