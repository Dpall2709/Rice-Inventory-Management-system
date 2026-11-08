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
