"""
Document numbers, one series per company, restarting every year.

    sale invoices        SAL-2026-0001, SAL-2026-0002, ...   (company's own prefix)
    purchase references  PUR-2026-0001, ...
    transport invoices   TRN-2026-0001, ...

The year is the Indian financial year (April to March, named by the year it
starts in) or the calendar year - chosen per company (Company.numbering_year).
A number is therefore unique for the whole year, which is what auditors and
GST returns expect.

Each company has its own counter row per prefix per year, locked while the
next number is handed out, so two users saving at the same moment can never
receive the same number.
"""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _t

from core.models import InvoiceSequence


def number_year(company, on_date):
    """The year a document dated `on_date` is numbered in."""
    if getattr(company, "numbering_year", "fy") == "calendar":
        return on_date.year
    return on_date.year if on_date.month >= 4 else on_date.year - 1


def _key(company, prefix, on_date):
    prefix = (prefix or "DOC").strip().upper()
    return f"{prefix}-{number_year(company, on_date)}"


@transaction.atomic
def next_number(company, prefix, on_date=None):
    """Reserve and return the next number in this company's `prefix` series."""
    on_date = on_date or timezone.localdate()
    key = _key(company, prefix, on_date)

    sequence, _ = InvoiceSequence.objects.get_or_create(company=company, key=key)

    # select_for_update() makes a second user wait here instead of reading the
    # same number. The lock is released when the transaction ends.
    sequence = InvoiceSequence.objects.select_for_update().get(pk=sequence.pk)

    sequence.last_number += 1
    sequence.save(update_fields=["last_number", "updated_at"])

    return f"{key}-{sequence.last_number:04d}"


def peek_number(company, prefix, on_date=None):
    """What the next number will be, without reserving it (for hints on forms)."""
    on_date = on_date or timezone.localdate()
    key = _key(company, prefix, on_date)
    sequence = InvoiceSequence.objects.filter(company=company, key=key).first()
    return f"{key}-{(sequence.last_number if sequence else 0) + 1:04d}"


def next_sale_invoice_no(company, on_date=None):
    """The next sale invoice number, using the company's own prefix."""
    return next_number(company, company.invoice_prefix or "SAL", on_date)


def next_purchase_ref(company, on_date=None):
    """
    Our own number for a purchase bill: PUR-2026-0001. Unique across all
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
    values += Purchase.objects.for_company(company).filter(purchase_ref__startswith=start).values_list("purchase_ref", flat=True)
    numbers = []
    for value in values:
        tail = value[len(start):]
        if tail.isdigit():
            numbers.append(int(tail))
    return numbers


def highest_used(company, prefix, on_date=None):
    """The highest number of this series already on a document (0 if none)."""
    key = _key(company, prefix, on_date or timezone.localdate())
    return max(_used_numbers(company, key), default=0)


@transaction.atomic
def set_next_number(company, prefix, next_no, user=None, on_date=None):
    """
    Make the series continue from `next_no` this year: with 51, the next
    document gets PREFIX-2026-0051, then 0052... Numbers already given are
    left alone. The counter row is locked, so a sale being saved at the same
    moment either gets its number before the change or after it - never a
    duplicate. Going back to or below a number already used is refused.
    Returns the InvoiceSequenceChange written.
    """
    from core.models import InvoiceSequenceChange

    try:
        next_no = int(next_no)
    except (TypeError, ValueError):
        raise NumberingError(_t("Enter a whole number."))
    if next_no < 1 or next_no > MAX_NUMBER:
        raise NumberingError(_t("Enter a number from 1 to %(max)s.") % {"max": MAX_NUMBER})

    on_date = on_date or timezone.localdate()
    key = _key(company, prefix, on_date)
    sequence, _created = InvoiceSequence.objects.get_or_create(company=company, key=key)
    sequence = InvoiceSequence.objects.select_for_update().get(pk=sequence.pk)

    used = max(_used_numbers(company, key), default=0)
    if next_no <= used:
        raise NumberingError(
            _t("%(number)s is already used. The next number must be %(next)s or more.")
            % {"number": f"{key}-{used:04d}", "next": used + 1}
        )

    change = InvoiceSequenceChange.objects.create(
        company=company, key=key, old_next=sequence.last_number + 1, new_next=next_no,
        user=user if getattr(user, "is_authenticated", False) else None,
    )
    sequence.last_number = next_no - 1
    sequence.save(update_fields=["last_number", "updated_at"])
    return change
