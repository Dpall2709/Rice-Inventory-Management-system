"""
Stock page: opening, bought, sold and closing stock per product and pack size
for a period, grouped by category, with PDF and Excel downloads.

The figures come from core.services.stock_report (shared with the API).
"""

from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import Product, ProductCategory
from core.services.periods import parse_date
from core.services.stock_report import financial_year_start, stock_report
from core.services.stock_report_export import build_excel, build_pdf
from core.tenancy import company_of


def _filters(request):
    """Read the query string once for the page and both downloads."""
    company = company_of(request)
    today = timezone.localdate()
    default_from = financial_year_start(today)

    date_from = parse_date(request.GET.get("from")) or default_from
    date_to = parse_date(request.GET.get("to")) or today
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    category_id = request.GET.get("category", "")
    category = None
    if category_id.isdigit():
        category = ProductCategory.objects.for_company(company).filter(pk=int(category_id)).first()
    search = request.GET.get("q", "").strip()
    hide_zero = request.GET.get("hide_zero") in ("1", "on", "true")
    kind = request.GET.get("kind", "")
    if kind not in dict(Product.KIND_CHOICES):
        kind = ""

    report = stock_report(company, date_from, date_to, category=category, search=search, hide_zero=hide_zero,
                          kind=kind or None)

    applied = []                       # (label, value) for the PDF / Excel header
    if category:
        applied.append(("Category", category.name))
    if search:
        applied.append(("Search", search))
    if hide_zero:
        applied.append(("Zero stock", "hidden"))
    if kind:
        applied.append(("Type", str(dict(Product.KIND_CHOICES)[kind])))

    return {
        "company": company,
        "today": today,
        "default_from": default_from,
        "date_from": report["date_from"],
        "date_to": report["date_to"],
        "category": category,
        "category_id": str(category.pk) if category else "",
        "search": search,
        "hide_zero": hide_zero,
        "kind": kind,
        "kinds": Product.KIND_CHOICES,
        "report": report,
        "applied": applied,
    }


@login_required
def stock_report_view(request):
    ctx = _filters(request)
    company = ctx["company"]

    if request.GET.get("export") == "xlsx":
        return build_excel(company, ctx["report"], ctx["applied"])

    params = request.GET.copy()
    params.pop("export", None)
    params["from"] = ctx["date_from"].isoformat()
    params["to"] = ctx["date_to"].isoformat()
    excel_params = params.copy()
    excel_params["export"] = "xlsx"

    today = ctx["today"]
    month_start = today.replace(day=1)
    last_fy_end = ctx["default_from"] - timedelta(days=1)
    periods = [
        (_("This month"), month_start, today),
        (_("This financial year"), ctx["default_from"], today),
        (_("Last financial year"), financial_year_start(last_fy_end), last_fy_end),
    ]

    return render(request, "core/stock_report.html", {
        **ctx,
        "categories": ProductCategory.objects.for_company(company).order_by("-is_active", "name"),
        "periods": [
            {"label": label, "from": start, "to": end,
             "active": (start, end) == (ctx["date_from"], ctx["date_to"])}
            for label, start, end in periods
        ],
        "export_query": params.urlencode(),
        "excel_query": excel_params.urlencode(),
        "filtered": bool(ctx["category"] or ctx["search"] or ctx["hide_zero"] or ctx["kind"])
                    or (ctx["date_from"], ctx["date_to"]) != (ctx["default_from"], today),
    })


@login_required
def stock_report_pdf(request):
    ctx = _filters(request)
    return build_pdf(ctx["company"], ctx["report"], ctx["applied"])
