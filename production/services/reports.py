"""
Production reports. Every report is a plain table:

    {"key", "title", "columns": [(field, label, kind)], "rows": [{field: value}],
     "totals": {field: value} or None, "note": str}

kind is "text", "qty", "money" or "percent". The screen, the PDF and the
Excel download all render the same table, so they always agree.

Only completed batches count (cancelled ones are reversed, drafts did
nothing). Quantities summed across products use each batch's balance unit
(kg for a rice mill); products in other units are listed in their own unit.
"""

from collections import OrderedDict, defaultdict
from decimal import Decimal

from django.db.models import Sum
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from core.models import Product, SaleItem, SaleLot, StockConsumption
from production.models import BatchExpense, BatchOutput, ProductionBatch, EXPENSE_HEADS
from production.services.costing import money, percent

ZERO = Decimal("0")

REPORTS = OrderedDict([
    ("daily", gettext_lazy("Daily production")),
    ("monthly", gettext_lazy("Monthly production")),
    ("consumption", gettext_lazy("Raw material consumption")),
    ("expenses", gettext_lazy("Production expenses")),
    ("batches", gettext_lazy("Batch-wise costing")),
    ("yield", gettext_lazy("Yield & wastage")),
    ("pnl", gettext_lazy("Product-wise profit / loss")),
    ("comparison", gettext_lazy("Raw material vs finished goods")),
])


def _completed(company, date_from, date_to):
    return (ProductionBatch.objects.for_company(company)
            .filter(status=ProductionBatch.COMPLETED, date__range=(date_from, date_to))
            .select_related("balance_unit"))


def _unit_label(units):
    units = {str(u) for u in units if u is not None}
    return units.pop() if len(units) == 1 else ""


def _period_report(company, date_from, date_to, by_month):
    groups = OrderedDict()
    units = []
    for batch in _completed(company, date_from, date_to).order_by("date", "id"):
        key = batch.date.replace(day=1) if by_month else batch.date
        row = groups.setdefault(key, {"period": key.strftime("%b %Y") if by_month else key.strftime("%d %b %Y"),
                                      "batches": 0, "input": ZERO, "output": ZERO, "loss": ZERO,
                                      "material": ZERO, "expenses": ZERO, "cost": ZERO})
        row["batches"] += 1
        row["input"] += batch.input_qty or ZERO
        row["output"] += batch.output_qty or ZERO
        row["loss"] += batch.loss_qty or ZERO
        row["material"] += batch.material_cost
        row["expenses"] += batch.expense_total
        row["cost"] += batch.total_cost
        units.append(batch.balance_unit)
    rows = list(groups.values())
    for row in rows:
        row["yield"] = percent(row["output"], row["input"])
    unit = _unit_label(units)
    totals = {k: sum((r[k] for r in rows), ZERO) for k in ("batches", "input", "output", "loss", "material",
                                                          "expenses", "cost")}
    totals["period"] = _("Total")
    totals["yield"] = percent(totals["output"], totals["input"])
    return {
        "columns": [("period", _("Month") if by_month else _("Date"), "text"), ("batches", _("Batches"), "qty"),
                    ("input", _("Input") + f" ({unit})", "qty"), ("output", _("Output") + f" ({unit})", "qty"),
                    ("loss", _("Loss") + f" ({unit})", "qty"), ("yield", _("Yield %"), "percent"),
                    ("material", _("Material cost"), "money"), ("expenses", _("Expenses"), "money"),
                    ("cost", _("Total cost"), "money")],
        "rows": rows, "totals": totals if rows else None,
    }


def daily(company, date_from, date_to):
    return _period_report(company, date_from, date_to, by_month=False)


def monthly(company, date_from, date_to):
    return _period_report(company, date_from, date_to, by_month=True)


def consumption(company, date_from, date_to):
    rows = []
    for row in (StockConsumption.objects.for_company(company)
                .filter(source=StockConsumption.SOURCE_PRODUCTION, date__range=(date_from, date_to))
                .values("product").annotate(qty=Sum("total_kg"), packs=Sum("bag_count"), cost=Sum("cost_amount"))
                .order_by("product")):
        product = Product.objects.select_related("rate_unit", "unit").get(pk=row["product"])
        qty = row["qty"] or ZERO
        rows.append({"product": product.name, "kind": product.get_kind_display(), "qty": qty,
                     "unit": product.rate_unit_label, "packs": row["packs"] or ZERO, "cost": money(row["cost"]),
                     "avg": money((row["cost"] or ZERO) / qty) if qty else ZERO})
    rows.sort(key=lambda r: r["product"].lower())
    return {
        "columns": [("product", _("Material"), "text"), ("kind", _("Type"), "text"), ("qty", _("Quantity"), "qty"),
                    ("unit", _("Unit"), "text"), ("packs", _("Packs"), "qty"), ("avg", _("Avg cost / unit"), "money"),
                    ("cost", _("Cost"), "money")],
        "rows": rows,
        "totals": {"product": _("Total"), "cost": money(sum((r["cost"] for r in rows), ZERO))} if rows else None,
    }


def expenses(company, date_from, date_to):
    totals = defaultdict(Decimal)
    for row in (BatchExpense.objects.for_company(company)
                .filter(batch__status=ProductionBatch.COMPLETED, batch__date__range=(date_from, date_to))
                .values("head").annotate(amount=Sum("amount"))):
        totals[row["head"]] += row["amount"] or ZERO
    whole = sum(totals.values(), ZERO)
    rows = [{"head": str(label), "amount": money(totals[head]), "share": percent(totals[head], whole)}
            for head, label in EXPENSE_HEADS if totals.get(head)]
    return {
        "columns": [("head", _("Expense"), "text"), ("amount", _("Amount"), "money"), ("share", _("Share %"), "percent")],
        "rows": rows, "totals": {"head": _("Total"), "amount": money(whole)} if rows else None,
    }


def batches(company, date_from, date_to):
    rows = []
    for batch in _completed(company, date_from, date_to).prefetch_related("outputs__product").order_by("date", "id"):
        outputs = list(batch.outputs.all())
        main = max((o for o in outputs if o.role == "main"), key=lambda o: o.allocated_cost, default=None)
        rows.append({
            "batch": batch.batch_no, "date": batch.date.strftime("%d %b %Y"), "type": batch.get_batch_type_display(),
            "outputs": ", ".join(f"{o.product.name} {o.rate_qty.normalize():f}" for o in outputs),
            "material": batch.material_cost, "expenses": batch.expense_total, "cost": batch.total_cost,
            "main_cost": main.cost_per_unit if main else None,
            "main": main.product.name if main else "",
        })
    return {
        "columns": [("batch", _("Batch"), "text"), ("date", _("Date"), "text"), ("type", _("Type"), "text"),
                    ("outputs", _("Outputs"), "text"), ("material", _("Material cost"), "money"),
                    ("expenses", _("Expenses"), "money"), ("cost", _("Total cost"), "money"),
                    ("main", _("Main product"), "text"), ("main_cost", _("Its cost / unit"), "money")],
        "rows": rows,
        "totals": {"batch": _("Total"), **{k: money(sum((r[k] for r in rows), ZERO))
                                           for k in ("material", "expenses", "cost")}} if rows else None,
    }


def yields(company, date_from, date_to):
    rows = []
    for batch in _completed(company, date_from, date_to).order_by("date", "id"):
        if batch.input_qty is None:
            continue
        wastage = batch.wastage_qty or ZERO
        rows.append({
            "batch": batch.batch_no, "date": batch.date.strftime("%d %b %Y"), "unit": str(batch.balance_unit or ""),
            "input": batch.input_qty, "output": batch.output_qty, "loss": batch.loss_qty, "wastage": wastage,
            "yield": percent(batch.output_qty, batch.input_qty), "loss_pct": percent(batch.loss_qty, batch.input_qty),
        })
    totals = None
    if rows:
        totals = {"batch": _("Total"), **{k: sum((r[k] for r in rows), ZERO) for k in ("input", "output", "loss",
                                                                                    "wastage")}}
        totals["yield"] = percent(totals["output"], totals["input"])
        totals["loss_pct"] = percent(totals["loss"], totals["input"])
    return {
        "columns": [("batch", _("Batch"), "text"), ("date", _("Date"), "text"), ("unit", _("Unit"), "text"),
                    ("input", _("Input"), "qty"), ("output", _("Output"), "qty"), ("loss", _("Loss"), "qty"),
                    ("wastage", _("Recorded wastage"), "qty"), ("yield", _("Yield %"), "percent"),
                    ("loss_pct", _("Loss %"), "percent")],
        "rows": rows, "totals": totals,
    }


def product_pnl(company, date_from, date_to, kind=None):
    """
    Revenue (sale line value before GST) minus the cost of the goods sold
    (SaleLot cost snapshots: purchase landed cost, or production cost for
    produced lots), per product, for sales dated in the period. Lines saved
    before lots existed have no known cost and are counted separately.
    """
    items = (
        SaleItem.objects.for_company(company).exclude(sale__status="cancelled")   # cancelled sales count nowhere
        .filter(sale__sale_date__range=(date_from, date_to))
    )
    if kind:
        items = items.filter(product__kind=kind)
    revenue = defaultdict(lambda: {"qty": ZERO, "revenue": ZERO, "uncosted": ZERO})
    for row in items.values("product").annotate(qty=Sum("total_weight"), amount=Sum("amount")):
        revenue[row["product"]]["qty"] += row["qty"] or ZERO
        revenue[row["product"]]["revenue"] += row["amount"] or ZERO
    for row in (items.filter(lots__isnull=True).values("product").annotate(amount=Sum("amount"))):
        revenue[row["product"]]["uncosted"] += row["amount"] or ZERO
    cost = defaultdict(Decimal)
    for row in (SaleLot.objects.for_company(company).filter(sale_item__in=items)
                .values("sale_item__product").annotate(cost=Sum("cost_amount"))):
        cost[row["sale_item__product"]] += row["cost"] or ZERO
    products = {p.id: p for p in Product.objects.for_company(company).filter(id__in=revenue).select_related("rate_unit", "unit")}
    rows = []
    for product_id, figures in revenue.items():
        product = products[product_id]
        costed_revenue = figures["revenue"] - figures["uncosted"]
        profit = costed_revenue - cost[product_id]
        rows.append({
            "product": product.name, "kind": product.get_kind_display(), "qty": figures["qty"],
            "unit": product.rate_unit_label, "revenue": money(figures["revenue"]), "cogs": money(cost[product_id]),
            "profit": money(profit), "margin": percent(profit, costed_revenue),
            "uncosted": money(figures["uncosted"]),
        })
    rows.sort(key=lambda r: r["product"].lower())
    totals = None
    if rows:
        totals = {"product": _("Total"), **{k: money(sum((r[k] for r in rows), ZERO))
                                            for k in ("revenue", "cogs", "profit", "uncosted")}}
        totals["margin"] = percent(totals["profit"], totals["revenue"] - totals["uncosted"])
    return {
        "columns": [("product", _("Product"), "text"), ("kind", _("Type"), "text"), ("qty", _("Quantity sold"), "qty"),
                    ("unit", _("Unit"), "text"), ("revenue", _("Sales (before GST)"), "money"),
                    ("cogs", _("Cost of goods sold"), "money"), ("profit", _("Gross profit"), "money"),
                    ("margin", _("Margin %"), "percent"), ("uncosted", _("Sales with unknown cost"), "money")],
        "rows": rows, "totals": totals,
        "note": _("Cost of goods sold comes from the cost saved with each sale: landed purchase cost, or production "
                  "cost for goods you made. Old sales without a lot breakup have no known cost and are left out "
                  "of the profit."),
    }


def comparison(company, date_from, date_to):
    months = OrderedDict()

    def month(date):
        key = date.replace(day=1)
        return months.setdefault(key, {"period": key.strftime("%b %Y"), "raw_qty": ZERO, "raw_cost": ZERO,
                                       "pack_cost": ZERO, "fg_qty": ZERO, "fg_cost": ZERO, "by_qty": ZERO,
                                       "by_cost": ZERO, "expenses": ZERO})

    for c in (StockConsumption.objects.for_company(company)
              .filter(source=StockConsumption.SOURCE_PRODUCTION, date__range=(date_from, date_to))
              .select_related("product").order_by("date")):
        row = month(c.date)
        if c.product.kind == Product.PACKAGING:
            row["pack_cost"] += c.cost_amount
        else:
            row["raw_qty"] += c.total_kg
            row["raw_cost"] += c.cost_amount
    for o in (BatchOutput.objects.for_company(company)
              .filter(batch__status=ProductionBatch.COMPLETED, batch__date__range=(date_from, date_to))
              .select_related("batch").order_by("batch__date")):
        row = month(o.batch.date)
        prefix = "by" if o.role == "by" else "fg"
        row[f"{prefix}_qty"] += o.rate_qty
        row[f"{prefix}_cost"] += o.allocated_cost
    for b in _completed(company, date_from, date_to):
        month(b.date)["expenses"] += b.expense_total
    rows = [months[k] for k in sorted(months)]
    for row in rows:
        out = row["fg_qty"] + row["by_qty"]
        row["yield"] = percent(out, row["raw_qty"])
    keys = ("raw_qty", "raw_cost", "pack_cost", "expenses", "fg_qty", "fg_cost", "by_qty", "by_cost")
    totals = {"period": _("Total"), **{k: sum((r[k] for r in rows), ZERO) for k in keys}} if rows else None
    if totals:
        totals["yield"] = percent(totals["fg_qty"] + totals["by_qty"], totals["raw_qty"])
    return {
        "columns": [("period", _("Month"), "text"), ("raw_qty", _("Raw material used"), "qty"),
                    ("raw_cost", _("Raw material cost"), "money"), ("pack_cost", _("Packaging cost"), "money"),
                    ("expenses", _("Expenses"), "money"), ("fg_qty", _("Main products made"), "qty"),
                    ("fg_cost", _("Main products cost"), "money"), ("by_qty", _("By-products made"), "qty"),
                    ("by_cost", _("By-products cost"), "money"), ("yield", _("Yield %"), "percent")],
        "rows": rows, "totals": totals,
        "note": _("Quantities are in each product's rate unit (kg for a rice mill)."),
    }


BUILDERS = {
    "daily": daily, "monthly": monthly, "consumption": consumption, "expenses": expenses, "batches": batches,
    "yield": yields, "pnl": product_pnl, "comparison": comparison,
}


def build(key, company, date_from, date_to, **options):
    if key not in BUILDERS:
        key = "daily"
    report = BUILDERS[key](company, date_from, date_to, **options)
    report.setdefault("note", "")
    report.update({"key": key, "title": str(REPORTS[key]), "date_from": date_from, "date_to": date_to})
    return report
