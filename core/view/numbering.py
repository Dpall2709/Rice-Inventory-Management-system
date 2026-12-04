"""
Number series settings: where each document series continues from.

A business moving from another software (or a register) is already at,
say, MBB-2026-0050, so its next invoice in this app must be MBB-2026-0051.
Owner only - the numbers are what GST returns and auditors rely on.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import InvoiceSequenceChange
from core.permissions import owner_required
from core.services.invoice_number import (
    NumberingError,
    highest_used,
    number_year,
    peek_number,
    series_for,
    set_next_number,
)
from core.tenancy import company_of


def _rows(company):
    today = timezone.localdate()
    rows = []
    for code, label, prefix in series_for(company):
        upcoming = peek_number(company, prefix, today)
        rows.append({
            "code": code,
            "label": label,
            "prefix": prefix,
            "next_display": upcoming,
            "next_value": int(upcoming.rsplit("-", 1)[-1]),
            "highest_used": highest_used(company, prefix, today),
        })
    return rows


@login_required
@owner_required
def numbering_settings(request):
    company = company_of(request)
    errors = {}

    if request.method == "POST":
        code = request.POST.get("series")
        prefixes = {c: p for c, _label, p in series_for(company)}
        if code not in prefixes:
            messages.error(request, _("Choose a number series."))
            return redirect("numbering_settings")
        try:
            change = set_next_number(company, prefixes[code], request.POST.get("next_number"), user=request.user)
        except NumberingError as exc:
            errors[code] = str(exc)
        else:
            messages.success(request, _("The next number will be %(number)s.") % {
                "number": f"{change.key}-{change.new_next:04d}",
            })
            return redirect("numbering_settings")

    return render(request, "core/numbering_settings.html", {
        "rows": _rows(company),
        "errors": errors,
        "year": number_year(company, timezone.localdate()),
        "history": InvoiceSequenceChange.objects.for_company(company).select_related("user")[:30],
    })
