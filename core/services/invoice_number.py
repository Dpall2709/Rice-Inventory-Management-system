"""
Document numbers, one series per company, restarting every year.

    sale invoices        SAL-2026-27-0001, SAL-2026-27-0002, ...  (company's own prefix)
    purchase references  PUR-2026-27-0001, ...
    transport invoices   TRN-2026-27-0001, ...

The year is the Indian financial year (April to March, written 2026-27) or
the calendar year (written 2026) - chosen per company
(Company.numbering_year). A number is therefore unique for the whole year,
which is what auditors and GST returns expect.

Before December 2026 the financial year was written by its first year only
(SAL-2026-0053). Those numbers stay as they are; the 2026-27 series simply
continues after them (SAL-2026-27-0054), and a number used in either form is
never handed out again.

Each company has its own counter row per prefix per year, locked while the
next number is handed out, so two users saving at the same moment can never
receive the same number. Numbers can be skipped on purpose (see
set_next_number); a skipped number is logged and reserved for ever.
"""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _t

from core.models import InvoiceSequence


def number_year(company, on_date):
    """The year a document dated `on_date` is numbered in (FY: the year it starts)."""
    if getattr(company, "numbering_year", "fy") == "calendar":
        return on_date.year
    return on_date.year if on_date.month >= 4 else on_date.year - 1


def year_label(company, on_date):
    """How the year is written in a number: '2026-27' (financial year) or '2026'."""
    year = number_year(company, on_date)
    if getattr(company, "numbering_year", "fy") == "calendar":
        return str(year)
    return f"{year}-{(year + 1) % 100:02d}"


def _prefix(prefix):
    return (prefix or "DOC").strip().upper()


def _key(company, prefix, on_date):
    return f"{_prefix(prefix)}-{year_label(company, on_date)}"


def _legacy_key(company, prefix, on_date):
    """The older way the same financial year was written (SAL-2026), or None."""
    if getattr(company, "numbering_year", "fy") == "calendar":
        return None
    return f"{_prefix(prefix)}-{number_year(company, on_date)}"


def _legacy_last(company, legacy):
    if not legacy:
        return 0
    row = InvoiceSequence.objects.filter(company=company, key=legacy).first()
    return row.last_number if row else 0


def _sequence_for_update(company, key, legacy):
    """
    The locked counter row of a series. A new financial-year row carries on
    from the old-format row of the same year, so numbering never restarts
    in the middle of a year when the format changes.
    """
    sequence, created = InvoiceSequence.objects.get_or_create(
        company=company, key=key, defaults={"last_number": _legacy_last(company, legacy)}
    )
    # select_for_update() makes a second user wait here instead of reading the
    # same number. The lock is released when the transaction ends.
    return InvoiceSequence.objects.select_for_update().get(pk=sequence.pk)


@transaction.atomic
def next_number(company, prefix, on_date=None):
    """Reserve and return the next number in this company's `prefix` series."""
    on_date = on_date or timezone.localdate()
    key = _key(company, prefix, on_date)
    sequence = _sequence_for_update(company, key, _legacy_key(company, prefix, on_date))

    sequence.last_number += 1
    sequence.save(update_fields=["last_number", "updated_at"])

    return f"{key}-{sequence.last_number:04d}"


def peek_number(company, prefix, on_date=None):
    """What the next number will be, without reserving it (for hints on forms)."""
    on_date = on_date or timezone.localdate()
    key = _key(company, prefix, on_date)
    sequence = InvoiceSequence.objects.filter(company=company, key=key).first()
    last = sequence.last_number if sequence else _legacy_last(company, _legacy_key(company, prefix, on_date))
    return f"{key}-{last + 1:04d}"


def next_sale_invoice_no(company, on_date=None):
    """The next sale invoice number, using the company's own prefix."""
    return next_number(company, company.invoice_prefix or "SAL", on_date)


def next_purchase_ref(company, on_date=None):
    """
    Our own number for a purchase bill: PUR-2026-27-0001. Unique across all
    suppliers for the year. A supplier bill without a number of its own is
    filed under this number too.
    """
    return next_number(company, "PUR", on_date)


def peek_purchase_ref(company, on_date=None):
    return peek_number(company, "PUR", on_date)


# Older automatic numbers per supplier (BILL-001, BILL-002...). New bills
# without a supplier number use the PUR- reference instead; this is kept so
# the numbers already given keep being skipped correctly.
SUPPLIER_BILL_PREFIX = "BILL"


def _supplier_key(mill):
    return f"{SUPPLIER_BILL_PREFIX}-M{mill.pk}"


def _taken(mill, number):
    from core.models import Purchase

    return Purchase.objects.filter(mill=mill, invoice_no__iexact=number).exists()


@transaction.atomic
def next_supplier_bill_no(mill):
    """
    The next automatic bill number for one supplier: BILL-001, BILL-002, ...

    Used when the mill's bill has no number of its own. Every supplier has
    its own series, kept in the same locked counter table as invoices, and a
    number already typed in by hand for this supplier is skipped.
    """
    sequence, _ = InvoiceSequence.objects.get_or_create(company=mill.company, key=_supplier_key(mill))
    sequence = InvoiceSequence.objects.select_for_update().get(pk=sequence.pk)

    number = sequence.last_number
    while True:
        number += 1
        candidate = f"{SUPPLIER_BILL_PREFIX}-{number:03d}"
        if not _taken(mill, candidate):
            break

    sequence.last_number = number
    sequence.save(update_fields=["last_number", "updated_at"])
    return candidate


def peek_supplier_bill_no(mill):
    """What the next automatic number will be, without reserving it (for hints)."""
    sequence = InvoiceSequence.objects.filter(company=mill.company, key=_supplier_key(mill)).first()
    number = sequence.last_number if sequence else 0
    while True:
        number += 1
        candidate = f"{SUPPLIER_BILL_PREFIX}-{number:03d}"
        if not _taken(mill, candidate):
            return candidate


# --------------------------------------------------------------------------
# Starting a series from a chosen number (e.g. moving from another software)
# --------------------------------------------------------------------------

MAX_NUMBER = 999999


class NumberingError(ValueError):
    pass


def series_for(company):
    """
    The company's series, as (code, label, prefix):
        sale       - its own invoice prefix (MBB-2026-0051)
        purchase   - PUR
        transport  - TRN
    """
    from django.utils.translation import gettext as _

    return [
        ("sale", _("Sale invoices"), (company.invoice_prefix or "SAL").strip().upper()),
        ("purchase", _("Purchase references"), "PUR"),
        ("transport", _("Transport invoices"), "TRN"),
    ]


def _used_numbers(company, key):
    """Every number already printed on a document of this series."""
    from core.models import Purchase, Sale

    start = f"{key}-"
    values = []
    values += Sale.objects.for_company(company).filter(invoice_no__startswith=start).values_list("invoice_no", flat=True)
    values += Sale.objects.for_company(company).filter(transport_invoice_no__startswith=start).values_list("transport_invoice_no", flat=True)
    values += Purchase.all_objects.filter(company=company, purchase_ref__startswith=start).values_list("purchase_ref", flat=True)
    numbers = []
    for value in values:
        tail = value[len(start):]
        if tail.isdigit():                 # SAL-2026-0053 is not a SAL-2026-27 number
            numbers.append(int(tail))
    return numbers


def _keys(company, prefix, on_date):
    """This year's series key, plus the old-format key of the same year."""
    return [k for k in (_key(company, prefix, on_date), _legacy_key(company, prefix, on_date)) if k]


def highest_used(company, prefix, on_date=None):
    """The highest number of this series already on a document (0 if none)."""
    on_date = on_date or timezone.localdate()
    return max((n for k in _keys(company, prefix, on_date) for n in _used_numbers(company, k)), default=0)


def highest_skipped(company, prefix, on_date=None):
    from django.db.models import Max

    from core.models import SkippedInvoiceNumber

    on_date = on_date or timezone.localdate()
    return SkippedInvoiceNumber.objects.filter(
        company=company, key__in=_keys(company, prefix, on_date)
    ).aggregate(top=Max("to_number"))["top"] or 0


def skipped_numbers(company, on_date=None):
    """This year's skip log for every series of the company."""
    from core.models import SkippedInvoiceNumber

    on_date = on_date or timezone.localdate()
    keys = [k for _c, _l, prefix in series_for(company) for k in _keys(company, prefix, on_date)]
    return SkippedInvoiceNumber.objects.filter(company=company, key__in=keys).select_related("user")


def is_skipped(company, number):
    """True when `number` (e.g. 'SAL-2026-27-0054') was skipped on purpose."""
    from core.models import SkippedInvoiceNumber

    key, _sep, tail = (number or "").rpartition("-")
    if not key or not tail.isdigit():
        return False
    value = int(tail)
    return SkippedInvoiceNumber.objects.filter(
        company=company, key=key, from_number__lte=value, to_number__gte=value
    ).exists()


@transaction.atomic
def set_next_number(company, prefix, next_no, user=None, on_date=None, reason=""):
    """
    Make the series continue from `next_no` this year: with 55, the next
    document gets PREFIX-2026-27-0055, then 0056... Numbers already given are
    left alone.

    Choosing where a series starts, before any number of the year is given
    (e.g. 51, continuing from old books), is not a skip. After that,
    jumping forward past numbers that were never used skips them: with 53
    the last invoice and 55 asked for, 54 is skipped. Skipping needs a
    reason; every skipped range is logged (SkippedInvoiceNumber) with the
    user and time, and a skipped number is never handed out later. Going
    back to or below a number already used or skipped is refused.

    The counter row is locked, so a sale being saved at the same moment
    either gets its number before the change or after it - never a
    duplicate. Returns the InvoiceSequenceChange written.
    """
    from core.models import InvoiceSequenceChange, SkippedInvoiceNumber

    try:
        next_no = int(next_no)
    except (TypeError, ValueError):
        raise NumberingError(_t("Enter a whole number."))
    if next_no < 1 or next_no > MAX_NUMBER:
        raise NumberingError(_t("Enter a number from 1 to %(max)s.") % {"max": MAX_NUMBER})
    reason = " ".join((reason or "").split())[:200]

    on_date = on_date or timezone.localdate()
    key = _key(company, prefix, on_date)
    sequence = _sequence_for_update(company, key, _legacy_key(company, prefix, on_date))

    used = highest_used(company, prefix, on_date)
    reserved = max(used, highest_skipped(company, prefix, on_date))
    if next_no <= reserved:
        if reserved > used:
            raise NumberingError(
                _t("Numbers up to %(number)s are used or skipped. The next number must be %(next)s or more.")
                % {"number": f"{key}-{reserved:04d}", "next": reserved + 1}
            )
        raise NumberingError(
            _t("%(number)s is already used. The next number must be %(next)s or more.")
            % {"number": f"{key}-{used:04d}", "next": used + 1}
        )

    current_next = sequence.last_number + 1
    skip_from = max(current_next, reserved + 1)
    skip_to = next_no - 1
    if sequence.last_number == 0 and reserved == 0:
        # Nothing numbered yet this year: choosing where to start (e.g. 51,
        # continuing from old books) is not skipping.
        skip_to = 0
    if skip_to >= skip_from and len(reason) < 3:
        raise NumberingError(
            _t("This skips %(first)s to %(last)s. Write why they are skipped.")
            % {"first": f"{key}-{skip_from:04d}", "last": f"{key}-{skip_to:04d}"}
            if skip_to > skip_from else
            _t("This skips %(first)s. Write why it is skipped.") % {"first": f"{key}-{skip_from:04d}"}
        )

    real_user = user if getattr(user, "is_authenticated", False) else None
    change = InvoiceSequenceChange.objects.create(
        company=company, key=key, old_next=current_next, new_next=next_no, reason=reason, user=real_user,
    )
    change.skipped_range = None
    if skip_to >= skip_from:
        change.skipped_range = SkippedInvoiceNumber.objects.create(
            company=company, key=key, from_number=skip_from, to_number=skip_to, reason=reason, user=real_user,
        )
    sequence.last_number = next_no - 1
    sequence.save(update_fields=["last_number", "updated_at"])
    return change
