"""
Number series settings: where each document series continues from.

A business moving from another software (or a register) is already at,
say, MBB-2026-27-0050, so its next invoice in this app must be
MBB-2026-27-0051. Jumping ahead (53 is the last, 55 wanted) skips 54: a
reason is required and the skip is logged. Owner only - the numbers are
what GST returns and auditors rely on.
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
    highest_skipped,
    highest_used,
    peek_number,
    series_for,
    set_next_number,
    skipped_numbers,
    year_label,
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
            "highest_skipped": highest_skipped(company, prefix, today),
        })
        rows[-1]["minimum"] = max(rows[-1]["highest_used"], rows[-1]["highest_skipped"]) + 1
        rows[-1]["started"] = rows[-1]["next_value"] > 1 or rows[-1]["minimum"] > 1
    return rows


@login_required
@owner_required
def numbering_settings(request):
    company = company_of(request)
    errors = {}
    posted = {}

    if request.method == "POST":
        code = request.POST.get("series")
        prefixes = {c: p for c, _label, p in series_for(company)}
        if code not in prefixes:
            messages.error(request, _("Choose a number series."))
            return redirect("numbering_settings")
        posted = {"series": code, "next_number": request.POST.get("next_number", ""),
                  "reason": request.POST.get("reason", "")}
        try:
            change = set_next_number(company, prefixes[code], request.POST.get("next_number"),
                                     user=request.user, reason=request.POST.get("reason", ""))
        except NumberingError as exc:
            errors[code] = str(exc)
        else:
            skipped = change.skipped_range
            if skipped is not None:
                messages.success(request, _("Skipped %(skipped)s. The next number will be %(number)s.") % {
                    "skipped": str(skipped), "number": f"{change.key}-{change.new_next:04d}",
                })
            else:
                messages.success(request, _("The next number will be %(number)s.") % {
                    "number": f"{change.key}-{change.new_next:04d}",
                })
            return redirect("numbering_settings")

    return render(request, "core/numbering_settings.html", {
        "rows": _rows(company),
        "errors": errors,
        "posted": posted,
        "year": year_label(company, timezone.localdate()),
        "history": InvoiceSequenceChange.objects.for_company(company).select_related("user")[:30],
        "skipped": skipped_numbers(company)[:200],
    })
