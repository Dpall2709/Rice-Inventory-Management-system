"""Production reports page: one report at a time, with PDF and Excel downloads (managers / owner)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import Product
from core.services.periods import parse_date
from core.services.stock_report import financial_year_start
from core.tenancy import company_of
from production.services import export
from production.services import reports as report_service
from production.views import can_manage


@login_required
def reports(request):
    company = company_of(request)
    today = timezone.localdate()
    date_from = parse_date(request.GET.get("from")) or financial_year_start(today)
    date_to = parse_date(request.GET.get("to")) or today
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    key = request.GET.get("report", "daily")
    options = {}
    kind = request.GET.get("kind", "")
    if key == "pnl" and kind in dict(Product.KIND_CHOICES):
        options["kind"] = kind
    report = report_service.build(key, company, date_from, date_to, **options)

    fmt = request.GET.get("export")
    if fmt in ("pdf", "xlsx"):
        if not can_manage(request):
            messages.error(request, _("You do not have permission for this action. Ask the account owner."))
            return redirect("production:reports")
        return export.build_pdf(company, report) if fmt == "pdf" else export.build_excel(company, report)

    params = request.GET.copy()
    params.pop("export", None)
    params["report"] = report["key"]
    params["from"], params["to"] = date_from.isoformat(), date_to.isoformat()
    return render(request, "production/reports.html", {
        "report": report, "reports": report_service.REPORTS, "date_from": date_from, "date_to": date_to,
        "query": params.urlencode(), "kind": kind, "kinds": Product.KIND_CHOICES, "can_export": can_manage(request),
    })
