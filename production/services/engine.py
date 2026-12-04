"""
The production engine: number, preview, start, complete and cancel a batch.

Completing a batch happens in ONE transaction, with this company's stock lots
locked (select_for_update, the same lock save_sale takes), so a sale and a
batch can never use the same last kilos:

    1. every input is converted to its product's rate unit (unit categories)
       and taken out of stock lots - the chosen lot, else oldest first
       (FIFO) - as core.StockConsumption rows with the lot's landed cost
    2. material cost = what those lots cost; + the batch expenses = total
    3. the total is shared among the outputs (services/costing.py)
    4. every output becomes a stock lot: a PurchaseItem of the batch's
       internal "production" purchase, priced at its cost per rate unit, so
       the sales FIFO sells it and sale profit uses the production cost

Cancelling a completed batch removes its output lots and gives the consumed
stock back - only while none of the output has been sold or used.
"""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import InvoiceSequence, Mill, Product, Purchase, PurchaseItem, SaleLot, StockConsumption, Warehouse
from core.services.invoice_number import number_year
from core.services.sale_service import lot_cost_per_kg, product_stock, stock_lots
from core.services.units import UnitConversionError, convert, to_rate_units
from core.utils import qty_str
from production.models import BatchEvent, ProductionBatch
from production.services import costing

ZERO = Decimal("0")
THREE = Decimal("0.001")
BATCH_PREFIX = "PRD"
INTERNAL_SUPPLIER_NAME = "Own production"


class ProductionError(Exception):
    """A batch cannot be completed / cancelled. `messages` lists every problem."""

    def __init__(self, messages):
        if isinstance(messages, str):
            messages = [messages]
        super().__init__("; ".join(str(m) for m in messages))
        self.messages = [str(m) for m in messages]


def q3(value):
    return Decimal(value or 0).quantize(THREE, rounding=ROUND_HALF_UP)


# --------------------------------------------------------------------------
# Numbering, internal supplier, audit
# --------------------------------------------------------------------------

@transaction.atomic
def next_batch_no(company, on_date=None):
    """PRD-2026-0001: yearly series per company, same counter table as invoices."""
    on_date = on_date or timezone.localdate()
    key = f"{BATCH_PREFIX}-{number_year(company, on_date)}"
    sequence, _created = InvoiceSequence.objects.get_or_create(company=company, key=key)
    sequence = InvoiceSequence.objects.select_for_update().get(pk=sequence.pk)
    sequence.last_number += 1
    sequence.save(update_fields=["last_number", "updated_at"])
    return f"{key}-{sequence.last_number:04d}"


def internal_supplier(company):
    """The hidden supplier production lots are filed under (never listed anywhere)."""
    mill = Mill.all_objects.filter(company=company, is_internal=True).first()
    if mill is None:
        mill = Mill(company=company, mill_name=INTERNAL_SUPPLIER_NAME, mobile="", is_internal=True,
                    notes="Internal: output of production batches. Not a real supplier.")
        mill.save()
    return mill


def log(batch, user, action, details="", from_status="", to_status=""):
    return BatchEvent.objects.create(
        batch=batch, user=user if getattr(user, "is_authenticated", False) else None,
        action=action, details=details, from_status=from_status, to_status=to_status,
    )


# --------------------------------------------------------------------------
# Quantities
# --------------------------------------------------------------------------

def _rate_unit(product):
    return product.rate_unit if product.rate_unit_id else product.unit


def line_rate_qty(line):
    """The line's quantity in its product's rate unit (kg for rice priced per kg)."""
    product = line.product
    pack_size = line.pack_size if line.pack_size else product.default_pack_size
    return to_rate_units(product, line.quantity, line.unit, pack_size)


def _base_in(qty, product, ref_unit):
    """`qty` (product's rate units) in `ref_unit`, or None when not comparable."""
    unit = _rate_unit(product)
    if unit is None or ref_unit is None:
        return None
    if unit.pk == ref_unit.pk:
        return Decimal(qty)
    try:
        return convert(qty, unit, ref_unit)
    except UnitConversionError:
        return None


def balance_unit(inputs):
    """
    The unit yield and loss are measured in: the base unit of the first input
    that is not packaging material (kg for paddy). Packaging and anything in
    another unit category are left out of the mass balance.
    """
    for line in inputs:
        if line.product.kind == Product.PACKAGING:
            continue
        unit = _rate_unit(line.product)
        if unit is None:
            continue
        if unit.category_id and unit.category.kind == "measure" and unit.category.base_unit_id:
            return unit.category.base_unit
        return unit
    return None


def compute_balance(batch, inputs, outputs, input_qtys, output_qtys):
    """Mass balance in the balance unit. Returns (unit, costing.balance dict, per-output base qty list)."""
    ref = balance_unit(inputs)
    if ref is None:
        return None, None, [None] * len(outputs)
    input_base = ZERO
    for line, qty in zip(inputs, input_qtys):
        if line.product.kind == Product.PACKAGING:
            continue
        base = _base_in(qty, line.product, ref)
        if base is not None:
            input_base += base
    output_bases = [_base_in(qty, line.product, ref) for line, qty in zip(outputs, output_qtys)]
    wastage = ZERO
    if batch.wastage_qty:
        unit = batch.wastage_unit or ref
        try:
            wastage = convert(batch.wastage_qty, unit, ref)
        except UnitConversionError as exc:
            raise ProductionError(_("Wastage: %(error)s") % {"error": exc})
    figures = costing.balance(input_base, [b for b in output_bases if b is not None], wastage)
    return ref, figures, output_bases


# --------------------------------------------------------------------------
# Picking lots
# --------------------------------------------------------------------------

def _lot_in_warehouse(lot, warehouse, default_id):
    if warehouse is None:
        return True
    return (lot.warehouse_id or default_id) == warehouse.id


def plan_consumption(company, batch, inputs, input_qtys):
    """
    Which lots each input comes out of: [(lot, packs, rate units), ...] per
    input. Chosen lot first, then FIFO. Raises ProductionError listing every
    shortage, so the user sees all problems at once.
    """
    lots = stock_lots(company)
    left = {lot.id: Decimal(lot.bags_left) for lot in lots}
    by_id = {lot.id: lot for lot in lots}
    default_id = Warehouse.default_for(company).id if batch.warehouse_id else None
    totals = product_stock(company)
    asked = defaultdict(Decimal)

    errors, plan = [], {}
    order = sorted(range(len(inputs)), key=lambda i: 0 if inputs[i].lot_id else 1)
    for index in order:
        line, need = inputs[index], Decimal(input_qtys[index])
        product = line.product
        unit = _rate_unit(product)
        unit_label = str(unit) if unit else ""

        if line.lot_id:
            lot = by_id.get(line.lot_id)
            if lot is None:
                errors.append(_("%(product)s: the chosen lot is empty.") % {"product": product.name})
                continue
            candidates = [lot] if lot.product_id == product.id else []
            if not candidates:
                errors.append(_("%(product)s: the chosen lot is %(other)s.") % {"product": product.name,
                                                                                "other": lot.product.name})
                continue
        else:
            candidates = [
                lot for lot in lots
                if lot.product_id == product.id
                and (not line.pack_size or Decimal(lot.bag_weight) == Decimal(line.pack_size))
                and _lot_in_warehouse(lot, batch.warehouse, default_id)
            ]

        taken, remaining = [], need
        for lot in candidates:
            if remaining <= 0:
                break
            size = Decimal(lot.bag_weight or 0)
            packs_left = left.get(lot.id, ZERO)
            if packs_left <= 0 or size <= 0:
                continue
            available = packs_left * size
            use = min(available, remaining)
            packs = packs_left if use == available else min(q3(use / size), packs_left)
            left[lot.id] -= packs
            remaining -= use
            asked[(lot.product_id, size)] += packs
            taken.append((lot, packs, use))

        if remaining > 0:
            errors.append(
                _("%(product)s: only %(have)s %(unit)s in stock%(where)s, the batch needs %(need)s %(unit)s.")
                % {"product": product.name, "have": qty_str(need - remaining), "unit": unit_label,
                   "need": qty_str(need),
                   "where": (" " + _("in %(warehouse)s") % {"warehouse": batch.warehouse.name})
                   if batch.warehouse_id and not line.lot_id else ""}
            )
            continue
        plan[index] = taken

    # Old sales saved before lots existed: also check bought - sold per product and pack size.
    if not errors:
        for (product_id, size), packs in asked.items():
            available = Decimal(totals.get((product_id, size), 0))
            if packs > available:
                name = next(line.product.name for line in inputs if line.product_id == product_id)
                errors.append(_("%(product)s (pack size %(size)s): only %(left)s in stock, the batch needs %(need)s.")
                              % {"product": name, "size": qty_str(size), "left": qty_str(max(available, ZERO)),
                                 "need": qty_str(packs)})
    if errors:
        raise ProductionError(errors)
    return plan


# --------------------------------------------------------------------------
# Preview (no saving) and completion
# --------------------------------------------------------------------------

def _validate_lines(batch, inputs, outputs, expenses):
    errors = []
    if not inputs:
        errors.append(_("Add at least one input (raw material or bulk stock)."))
    if not outputs:
        errors.append(_("Add at least one output."))
    for line in list(inputs) + list(outputs):
        if line.quantity is None or line.quantity <= 0:
            errors.append(_("%(product)s: the quantity must be more than zero.") % {"product": line.product.name})
    for expense in expenses:
        if expense.amount is None or expense.amount < 0:
            errors.append(_("Expenses cannot be negative."))
    if errors:
        raise ProductionError(errors)


def _rate_qtys(lines):
    qtys, errors = [], []
    for line in lines:
        try:
            qtys.append(line_rate_qty(line))
        except UnitConversionError as exc:
            errors.append(f"{line.product.name}: {exc}")
            qtys.append(ZERO)
    if errors:
        raise ProductionError(errors)
    return qtys


def _output_packs(outputs, qtys):
    packs, errors = [], []
    for line, qty in zip(outputs, qtys):
        size = Decimal(line.pack_size or line.product.default_pack_size or 1)
        if size <= 0:
            errors.append(_("%(product)s: the pack size must be more than zero.") % {"product": line.product.name})
            packs.append(ZERO)
            continue
        count = q3(qty / size)
        if count * size != q3(qty):
            errors.append(
                _("%(product)s: %(qty)s %(unit)s is not a whole number of %(size)s %(unit)s packs. "
                  "Change the quantity or the pack size.")
                % {"product": line.product.name, "qty": qty_str(qty), "unit": _rate_unit(line.product) or "",
                   "size": qty_str(size)}
            )
        packs.append(count)
    if errors:
        raise ProductionError(errors)
    return packs


def calculate(batch, inputs=None, outputs=None, expenses=None, material_costs=None):
    """
    Every figure of a batch without saving anything: quantities, mass
    balance, cost and its allocation. `material_costs` (one amount per input)
    is the actual cost of the lots consumed; when missing (a draft) it is
    estimated from the lots FIFO would pick today, or the stored figures
    of a completed batch are used.
    """
    inputs = list(inputs if inputs is not None else batch.inputs.select_related(
        "product__unit", "product__rate_unit__category__base_unit", "unit__category"))
    outputs = list(outputs if outputs is not None else batch.outputs.select_related(
        "product__unit", "product__rate_unit__category__base_unit", "unit__category"))
    expenses = list(expenses if expenses is not None else batch.expenses.all())

    input_qtys = _rate_qtys(inputs)
    output_qtys = _rate_qtys(outputs)
    ref, figures, output_bases = compute_balance(batch, inputs, outputs, input_qtys, output_qtys)

    estimated = False
    if material_costs is None:
        if batch.status == ProductionBatch.COMPLETED:
            material_costs = [Decimal(line.cost_amount) for line in inputs]
        else:
            estimated = True
            try:
                plan = plan_consumption(batch.company, batch, inputs, input_qtys)
                cache = {}
                material_costs = [
                    sum((costing.money(use * lot_cost_per_kg(lot, cache)) for lot, _packs, use in plan[i]), ZERO)
                    for i in range(len(inputs))
                ]
            except ProductionError:
                material_costs = [ZERO for _line in inputs]
    material = sum((Decimal(c) for c in material_costs), ZERO)
    expense_total = sum((Decimal(e.amount or 0) for e in expenses), ZERO)
    total = costing.money(material + expense_total)

    specs = [{
        "name": line.product.name, "role": line.role, "qty": qty, "base_qty": base,
        "market_value": line.market_value, "fixed_percent": line.fixed_percent,
    } for line, qty, base in zip(outputs, output_qtys, output_bases)]

    allocation_error = None
    try:
        allocated = costing.allocate(total, specs, batch.allocation_method) if outputs else []
    except costing.CostingError as exc:
        allocation_error = str(exc)
        allocated = [ZERO for _line in outputs]

    rows = []
    for line, qty, base, amount in zip(outputs, output_qtys, output_bases, allocated):
        size = Decimal(line.pack_size or line.product.default_pack_size or 1)
        per_rate = costing.per_unit(amount, qty)
        rows.append({
            "line": line, "product": line.product, "role": line.role, "rate_qty": qty,
            "rate_unit": _rate_unit(line.product), "base_qty": base, "pack_size": size,
            "packs": q3(qty / size) if size else ZERO,
            "allocated": amount, "cost_per_unit": per_rate,
            "cost_per_base": costing.per_unit(amount, base) if base else None,
            "cost_per_pack": costing.money(per_rate * size),
            "yield_percent": costing.percent(base, figures["input"]) if figures and base is not None else None,
            "share_percent": costing.percent(amount, total) if total else None,
        })

    return {
        "inputs": [{"line": line, "rate_qty": qty, "rate_unit": _rate_unit(line.product), "cost": cost}
                   for line, qty, cost in zip(inputs, input_qtys, material_costs)],
        "outputs": rows,
        "expenses": expenses,
        "material_cost": costing.money(material),
        "expense_total": costing.money(expense_total),
        "total_cost": total,
        "estimated": estimated,
        "balance_unit": ref,
        "balance": figures,
        "allocation_error": allocation_error,
        "allocated_total": sum((r["allocated"] for r in rows), ZERO),
    }


def _lock_company_lots(company):
    # Same lock save_sale takes: one stock writer at a time per company.
    list(PurchaseItem.objects.for_company(company).select_for_update().values_list("id", flat=True))


def start_batch(batch, user):
    with transaction.atomic():
        batch = ProductionBatch.objects.select_for_update().get(pk=batch.pk)
        if batch.status != ProductionBatch.DRAFT:
            raise ProductionError(_("Only a draft batch can be started."))
        batch.status = ProductionBatch.IN_PROGRESS
        batch.save(update_fields=["status", "updated_at"])
        log(batch, user, "started", from_status=ProductionBatch.DRAFT, to_status=batch.status)
    return batch


def complete_batch(batch, user=None, allow_over_output=None):
    """Consume inputs, create output lots with their cost - all or nothing."""
    with transaction.atomic():
        batch = ProductionBatch.objects.select_for_update().select_related("warehouse").get(pk=batch.pk)
        company = batch.company
        if batch.status not in ProductionBatch.EDITABLE:
            raise ProductionError(_("This batch is %(status)s; only a draft or running batch can be completed.")
                                  % {"status": batch.get_status_display()})
        if allow_over_output is not None:
            batch.allow_over_output = bool(allow_over_output)

        _lock_company_lots(company)

        inputs = list(batch.inputs.select_related(
            "product__unit", "product__rate_unit__category__base_unit", "unit__category"))
        outputs = list(batch.outputs.select_related(
            "product__unit", "product__rate_unit__category__base_unit", "unit__category"))
        expenses = list(batch.expenses.all())
        _validate_lines(batch, inputs, outputs, expenses)

        input_qtys = _rate_qtys(inputs)
        output_qtys = _rate_qtys(outputs)
        packs = _output_packs(outputs, output_qtys)

        ref, figures, _bases = compute_balance(batch, inputs, outputs, input_qtys, output_qtys)
        if figures is not None and not batch.allow_over_output:
            if figures["output"] + figures["wastage"] > figures["input"]:
                raise ProductionError(
                    _("Outputs (%(out)s %(unit)s) plus wastage (%(waste)s %(unit)s) are more than the input "
                      "(%(in)s %(unit)s). Check the quantities, or tick “allow more output than input” "
                      "(e.g. water added in processing).")
                    % {"out": qty_str(figures["output"]), "waste": qty_str(figures["wastage"]),
                       "in": qty_str(figures["input"]), "unit": ref}
                )

        plan = plan_consumption(company, batch, inputs, input_qtys)

        # Consume: one StockConsumption per lot used, at that lot's landed cost.
        cache = {}
        material_costs = []
        for index, line in enumerate(inputs):
            line_cost = ZERO
            for lot, lot_packs, use in plan[index]:
                cost_per = Decimal(lot_cost_per_kg(lot, cache))
                amount = costing.money(use * cost_per)
                line_cost += amount
                StockConsumption.objects.create(
                    company=company, purchase_item=lot, product=lot.product, bag_weight=lot.bag_weight,
                    bag_count=lot_packs, total_kg=q3(use), cost_per_kg=cost_per.quantize(Decimal("0.0001")),
                    cost_amount=amount, date=batch.date, source=StockConsumption.SOURCE_PRODUCTION,
                    source_id=batch.id, source_line_id=line.id, reference=batch.batch_no,
                )
            line.rate_qty = q3(input_qtys[index])
            line.cost_amount = line_cost
            line.save(update_fields=["rate_qty", "cost_amount"])
            material_costs.append(line_cost)

        figures_all = calculate(batch, inputs, outputs, expenses, material_costs=material_costs)
        if figures_all["allocation_error"]:
            raise ProductionError(figures_all["allocation_error"])

        # Output lots, under the batch's internal production purchase.
        total = figures_all["total_cost"]
        purchase = Purchase.all_objects.create(
            company=company, mill=internal_supplier(company), source=Purchase.SOURCE_PRODUCTION,
            invoice_no=batch.batch_no, purchase_ref=batch.batch_no, purchase_date=batch.date,
            tax_type=Purchase.NO_TAX, goods_amount=total, taxable_amount=total, total_amount=total,
            round_off_enabled=False, entry_source="production",
            notes=f"Output of production batch {batch.batch_no}. Internal - not a supplier purchase.",
        )
        for line, row, count in zip(outputs, figures_all["outputs"], packs):
            size = row["pack_size"]
            amount = row["allocated"]
            lot = PurchaseItem.objects.create(
                purchase=purchase, product=line.product, bag_weight=size, bag_count=count, free_bags=0,
                purchase_price=q3(row["cost_per_unit"]), gst_percent=0, total_kg=q3(row["rate_qty"]),
                taxable_amount=amount, gst_amount=0, line_total=amount,
                warehouse=batch.warehouse, lot_number=batch.batch_no,
            )
            line.rate_qty = q3(row["rate_qty"])
            line.packs = count
            line.pack_size = size
            line.allocated_cost = amount
            line.cost_per_unit = row["cost_per_unit"]
            line.lot = lot
            line.save(update_fields=["rate_qty", "packs", "pack_size", "allocated_cost", "cost_per_unit", "lot"])

        before = batch.status
        batch.output_purchase = purchase
        batch.material_cost = figures_all["material_cost"]
        batch.expense_total = figures_all["expense_total"]
        batch.total_cost = total
        if figures is not None:
            batch.balance_unit = ref
            batch.input_qty = q3(figures["input"])
            batch.output_qty = q3(figures["output"])
            batch.loss_qty = q3(figures["loss"])
        batch.status = ProductionBatch.COMPLETED
        batch.completed_at = timezone.now()
        batch.completed_by = user if getattr(user, "is_authenticated", False) else None
        batch.save()
        log(batch, user, "completed", from_status=before, to_status=batch.status,
            details=f"Material {batch.material_cost}, expenses {batch.expense_total}, total {batch.total_cost}; "
                    f"{len(outputs)} output lot(s) created.")
    return batch


def outputs_used(batch):
    """True when any output lot of the batch has been sold or used in another batch."""
    lot_ids = [lot_id for lot_id in batch.outputs.values_list("lot_id", flat=True) if lot_id]
    if not lot_ids:
        return False
    return (
        SaleLot.objects.filter(purchase_item_id__in=lot_ids).exists()
        or StockConsumption.objects.filter(purchase_item_id__in=lot_ids).exists()
    )


def cancel_batch(batch, user=None, reason=""):
    """
    Cancel a batch. A completed one is reversed: its output lots are removed
    and the consumed stock comes back - refused once any output was sold or
    used in another batch.
    """
    with transaction.atomic():
        batch = ProductionBatch.objects.select_for_update().get(pk=batch.pk)
        before = batch.status
        if before == ProductionBatch.CANCELLED:
            raise ProductionError(_("This batch is already cancelled."))
        if before == ProductionBatch.COMPLETED:
            _lock_company_lots(batch.company)
            if outputs_used(batch):
                raise ProductionError(_("Some output of this batch has already been sold or used in another "
                                        "batch, so it cannot be cancelled. Cancel those sales / batches first."))
            StockConsumption.objects.filter(
                company=batch.company, source=StockConsumption.SOURCE_PRODUCTION, source_id=batch.id,
            ).delete()
            purchase = batch.output_purchase
            batch.outputs.update(lot=None)
            if purchase is not None:
                batch.output_purchase = None
                batch.save(update_fields=["output_purchase"])
                PurchaseItem.objects.filter(purchase=purchase).delete()
                purchase.delete()
        batch.status = ProductionBatch.CANCELLED
        batch.cancelled_at = timezone.now()
        batch.cancelled_by = user if getattr(user, "is_authenticated", False) else None
        batch.cancel_reason = (reason or "")[:200]
        batch.save()
        log(batch, user, "cancelled", from_status=before, to_status=batch.status,
            details=(("Stock restored. " if before == ProductionBatch.COMPLETED else "") + (reason or "")).strip())
    return batch


def describe_lines(batch):
    """A one-line summary of a batch's lines, for the audit trail."""
    parts = []
    for line in batch.inputs.select_related("product", "unit"):
        parts.append(f"in {line.product.name} {qty_str(line.quantity)} {line.unit or ''}".strip())
    for line in batch.outputs.select_related("product", "unit"):
        parts.append(f"out {line.product.name} {qty_str(line.quantity)} {line.unit or ''}".strip())
    total = sum((e.amount for e in batch.expenses.all()), ZERO)
    if total:
        parts.append(f"expenses {total}")
    return "; ".join(parts)
