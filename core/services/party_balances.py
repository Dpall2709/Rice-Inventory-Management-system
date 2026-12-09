"""
Balances for many customers or brokers at once, in a fixed number of queries.

`customer_ledger.customer_statement()` / `broker_statement()` build the full
khata for ONE party (several queries each). Lists and exports need only the
totals for hundreds of parties, so this module loads the sales and payments of
the whole company once and applies exactly the same rules:

Customer (see customer_ledger._settle):
    * only invoices the customer pays directly (not trucks a broker collects);
    * money against an invoice settles that invoice, any excess plus money
      on account clears the opening balance first, then the invoices;
    * total due = opening still due + invoices still due (never below zero
      per invoice; a negative opening balance stays as a credit).

Broker (see customer_ledger.broker_statement):
    * commission earned only on trucks where you pay him;
    * owed = opening + earned - paid (shown as advance when negative);
    * he owes you = what is still due on trucks he collects for.

core/test_search_exports.py checks that these figures equal the one-party
functions on mixed data, so the list, the export and the ledger agree.
"""

from collections import defaultdict
from decimal import Decimal

from django.db.models import Q

from core.models import Payment, Sale

ZERO = Decimal("0")

SALE_FIELDS = (
    "id", "customer_id", "broker_id", "collect_from", "net_receivable", "total_amount",
    "advance_received", "broker_commission", "broker_paid_by", "total_bags",
)


def _money(value):
    return Decimal(value or 0)


def _receivable(row):
    """Same as customer_ledger.receivable(), on a values() row."""
    value = row["net_receivable"]
    if value is None or (not value and row["total_amount"]):
        return _money(row["total_amount"])
    return _money(value)


def _collected_by_broker(row):
    return bool(row["broker_id"]) and row["collect_from"] == Sale.COLLECT_FROM_BROKER


def _settle_totals(sales, payments, opening):
    """
    The totals customer_ledger._settle() would produce, without the rows.

    sales:    values() rows of the invoices in this account
    payments: (sale_id or None, amount) pairs received for this account
    """
    sale_ids = {row["id"] for row in sales}
    direct = defaultdict(Decimal)
    on_account = ZERO
    for row in sales:
        if row["advance_received"]:
            direct[row["id"]] += _money(row["advance_received"])
    for sale_id, amount in payments:
        if sale_id:
            # Money against an invoice outside this account counts as received
            # but settles nothing here - exactly as in _settle().
            if sale_id in sale_ids:
                direct[sale_id] += _money(amount)
        else:
            on_account += _money(amount)

    billed = ZERO
    overpaid = ZERO
    outstanding = ZERO
    for row in sales:
        total = _receivable(row)
        billed += total
        received = direct.get(row["id"], ZERO)
        if received > total:
            overpaid += received - total
            received = total
        outstanding += max(total - received, ZERO)

    unapplied = on_account + overpaid
    opening_paid = min(unapplied, opening) if opening > 0 else ZERO
    unapplied -= opening_paid
    applied = min(unapplied, outstanding)

    received_total = (
        sum((_money(row["advance_received"]) for row in sales), ZERO)
        + sum((_money(amount) for _sale_id, amount in payments), ZERO)
    )
    return {
        "billed": billed,
        "received": received_total,
        "due": (opening - opening_paid) + outstanding - applied,
        "advance": unapplied - applied,
    }


def customer_totals(company, customers):
    """
    {customer id: {"billed", "received", "due", "advance"}} for the given
    customers, in two queries. Equal to customer_statement()'s
    total_sold / total_received / total_due / advance.
    """
    customers = list(customers)
    ids = [c.id for c in customers]
    if not ids:
        return {}

    sales = defaultdict(list)
    for row in (
        Sale.objects.for_company(company).active()
        .filter(customer_id__in=ids)
        .values(*SALE_FIELDS)
    ):
        if not _collected_by_broker(row):
            sales[row["customer_id"]].append(row)

    # Old receipts were linked only to a sale, newer ones also to the customer;
    # a receipt counts for every customer it is linked to either way.
    payments = defaultdict(list)
    for row in (
        Payment.objects.filter(company=company, related_type="sale", broker__isnull=True)
        .filter(Q(customer_id__in=ids) | Q(sale__customer_id__in=ids))
        .values("sale_id", "amount", "customer_id", "sale__customer_id")
    ):
        for owner in {row["customer_id"], row["sale__customer_id"]}:
            if owner is not None:
                payments[owner].append((row["sale_id"], row["amount"]))

    return {
        c.id: _settle_totals(sales.get(c.id, []), payments.get(c.id, []), _money(c.opening_balance))
        for c in customers
    }


def broker_totals(company, brokers):
    """
    {broker id: {...}} with the figures broker_statement() shows on the list:
    earned, paid, owed, advance, owes_us, total_bags, sale_count - in three
    queries for any number of brokers.
    """
    brokers = list(brokers)
    ids = [b.id for b in brokers]
    if not ids:
        return {}

    sales = defaultdict(list)
    for row in (
        Sale.objects.for_company(company).active()
        .filter(broker_id__in=ids)
        .values(*SALE_FIELDS)
    ):
        sales[row["broker_id"]].append(row)

    commission_paid = defaultdict(Decimal)
    collection_payments = defaultdict(list)
    for row in (
        Payment.objects.filter(company=company, broker_id__in=ids, related_type__in=("broker", "sale"))
        .values("broker_id", "related_type", "sale_id", "amount")
    ):
        if row["related_type"] == "broker":
            commission_paid[row["broker_id"]] += _money(row["amount"])
        else:
            collection_payments[row["broker_id"]].append((row["sale_id"], row["amount"]))

    result = {}
    for broker in brokers:
        rows = sales.get(broker.id, [])
        earned = sum(
            (_money(r["broker_commission"]) for r in rows
             if r["broker_paid_by"] != Sale.BROKER_PAID_BY_CUSTOMER and not _collected_by_broker(r)),
            ZERO,
        )
        paid = commission_paid.get(broker.id, ZERO)
        owed = _money(broker.opening_balance) + earned - paid
        collections = _settle_totals(
            [r for r in rows if _collected_by_broker(r)], collection_payments.get(broker.id, []), ZERO
        )
        result[broker.id] = {
            "earned": earned,
            "paid": paid,
            "owed": owed if owed > 0 else ZERO,
            "advance": -owed if owed < 0 else ZERO,
            "owes_us": collections["due"],
            "collected": collections["received"],
            "total_bags": sum((Decimal(r["total_bags"] or 0) for r in rows), ZERO),
            "sale_count": len(rows),
        }
    return result
