"""
Text search shared by the live-search box, the suggest endpoint and the list pages.

Matching rules (the same everywhere, so the dropdown and the list agree):

* partial and case-insensitive, anywhere in the text: "sri", "vard" and
  "ardh" all find "Sri Vardhman Industries";
* several words must all match, each in any field: "sri ind" finds
  "Sri Vardhman Industries" but "sri cement" does not;
* whitespace-only input means "no filter".

Ranking for suggestions: name starts with the text, then a word in the name
starts with it, then the name contains it, then another field (mobile, GSTIN,
city, SKU...) matched.
"""

from django.db.models import Case, IntegerField, Q, Value, When
from django.urls import reverse
from django.utils.translation import gettext as _

from core.models import Broker, Customer, Mill, Product, Purchase, Sale
from core.services.mill_report import money

# Fields searched for each kind. The first one is the "name" used for ranking.
FIELDS = {
    "customer": ("customer_name", "mobile", "gst_number", "city"),
    "supplier": ("mill_name", "owner_name", "mobile", "gst_number", "city"),
    "broker": ("broker_name", "mobile", "gst_number", "city"),
    "product": ("name", "sku", "hsn_code"),
    "sale": ("invoice_no", "customer_name", "broker__broker_name", "vehicle_number", "customer_gst", "order_id"),
    "purchase": ("invoice_no", "purchase_ref", "mill__mill_name"),
}

KINDS = ("customer", "supplier", "broker", "product", "sale", "purchase")
MAX_QUERY = 80


def clean_query(q):
    """Collapse whitespace; '' when nothing useful was typed."""
    return " ".join((q or "").split())[:MAX_QUERY]


def text_filter(queryset, q, fields):
    """Every word in q must appear (icontains) in at least one of the fields."""
    q = clean_query(q)
    if not q:
        return queryset
    for word in q.split(" "):
        condition = Q()
        for field in fields:
            condition |= Q(**{f"{field}__icontains": word})
        queryset = queryset.filter(condition)
    return queryset


def rank(queryset, q, name_fields):
    """Annotate `search_rank`: 0 starts-with, 1 word starts-with, 2 contains, 3 other field."""
    q = clean_query(q)
    whens = []
    for level, lookup, value in (
        (0, "istartswith", q),
        (1, "icontains", " " + q),
        (2, "icontains", q),
    ):
        for field in name_fields:
            whens.append(When(**{f"{field}__{lookup}": value}, then=Value(level)))
    return queryset.annotate(
        search_rank=Case(*whens, default=Value(3), output_field=IntegerField())
    )


def _join(*parts):
    return " · ".join(str(p) for p in parts if p not in (None, ""))


def _rupees(value):
    return "₹ " + money(value)


def _customers(company, q, limit):
    rows = (
        rank(text_filter(Customer.objects.for_company(company), q, FIELDS["customer"]), q, ("customer_name",))
        .order_by("search_rank", "-is_active", "customer_name")
        .values("id", "customer_name", "mobile", "gst_number", "city", "is_active")[:limit]
    )
    return [{
        "id": r["id"], "kind": "customer", "label": r["customer_name"],
        "sub": _join(r["mobile"], r["gst_number"], r["city"], "" if r["is_active"] else _("inactive")),
        "url": reverse("customer_ledger", args=[r["id"]]),
    } for r in rows]


def _suppliers(company, q, limit):
    rows = (
        rank(text_filter(Mill.objects.for_company(company), q, FIELDS["supplier"]), q, ("mill_name",))
        .order_by("search_rank", "-is_active", "mill_name")
        .values("id", "mill_name", "mobile", "gst_number", "city", "is_active")[:limit]
    )
    return [{
        "id": r["id"], "kind": "supplier", "label": r["mill_name"],
        "sub": _join(r["mobile"], r["gst_number"], r["city"], "" if r["is_active"] else _("inactive")),
        "url": reverse("mill_report_detail", args=[r["id"]]),
    } for r in rows]


def _brokers(company, q, limit):
    rows = (
        rank(text_filter(Broker.objects.for_company(company), q, FIELDS["broker"]), q, ("broker_name",))
        .order_by("search_rank", "-is_active", "broker_name")
        .values("id", "broker_name", "mobile", "gst_number", "city", "is_active")[:limit]
    )
    return [{
        "id": r["id"], "kind": "broker", "label": r["broker_name"],
        "sub": _join(r["mobile"], r["gst_number"], r["city"], "" if r["is_active"] else _("inactive")),
        "url": reverse("broker_report_detail", args=[r["id"]]),
    } for r in rows]


def _products(company, q, limit):
    rows = (
        rank(text_filter(Product.objects.for_company(company), q, FIELDS["product"]), q, ("name", "sku"))
        .order_by("search_rank", "-is_active", "name")
        .values("id", "name", "sku", "hsn_code", "category__name", "is_active")[:limit]
    )
    return [{
        "id": r["id"], "kind": "product", "label": r["name"],
        "sub": _join(
            r["sku"] and _("SKU %(sku)s") % {"sku": r["sku"]},
            r["hsn_code"] and _("HSN %(hsn)s") % {"hsn": r["hsn_code"]},
            r["category__name"],
            "" if r["is_active"] else _("inactive"),
        ),
        "url": reverse("product_report", args=[r["id"]]),
    } for r in rows]


def _sales(company, q, limit):
    rows = (
        rank(text_filter(Sale.objects.for_company(company), q, FIELDS["sale"]), q, ("invoice_no", "customer_name"))
        .order_by("search_rank", "-sale_date", "-id")
        .values("id", "invoice_no", "customer_name", "sale_date", "total_amount")[:limit]
    )
    return [{
        "id": r["id"], "kind": "sale",
        "label": _join(r["invoice_no"] or _("Sale #%(id)s") % {"id": r["id"]}, r["customer_name"]),
        "sub": _join(r["sale_date"].strftime("%d-%m-%Y") if r["sale_date"] else "", _rupees(r["total_amount"])),
        "url": reverse("sale_detail", args=[r["id"]]),
    } for r in rows]


def _purchases(company, q, limit):
    rows = (
        rank(
            text_filter(Purchase.objects.for_company(company), q, FIELDS["purchase"]),
            q, ("invoice_no", "purchase_ref", "mill__mill_name"),
        )
        .order_by("search_rank", "-purchase_date", "-id")
        .values("id", "invoice_no", "purchase_ref", "mill__mill_name", "purchase_date", "total_amount")[:limit]
    )
    results = []
    for r in rows:
        number = r["purchase_ref"] or r["invoice_no"]
        bill = _("bill %(no)s") % {"no": r["invoice_no"]} if r["purchase_ref"] and r["invoice_no"] and r["invoice_no"] != r["purchase_ref"] else ""
        results.append({
            "id": r["id"], "kind": "purchase",
            "label": _join(number, r["mill__mill_name"]),
            "sub": _join(bill, r["purchase_date"].strftime("%d-%m-%Y") if r["purchase_date"] else "",
                         _rupees(r["total_amount"])),
            "url": reverse("purchase_detail", args=[r["id"]]),
        })
    return results


SEARCHERS = {
    "customer": _customers,
    "supplier": _suppliers,
    "broker": _brokers,
    "product": _products,
    "sale": _sales,
    "purchase": _purchases,
}


def kind_labels():
    return {
        "customer": _("Customers"),
        "supplier": _("Suppliers"),
        "broker": _("Brokers"),
        "product": _("Products"),
        "sale": _("Sales"),
        "purchase": _("Purchases"),
    }


def suggest(company, kind, q, limit=10):
    """Suggestions for one kind, or for every kind ('all', a few of each)."""
    q = clean_query(q)
    if not q or company is None:
        return []
    if kind == "all":
        per_kind = max(1, min(limit, 5))
        results = []
        for name in KINDS:
            results.extend(SEARCHERS[name](company, q, per_kind))
        return results
    searcher = SEARCHERS.get(kind)
    return searcher(company, q, limit) if searcher else []
