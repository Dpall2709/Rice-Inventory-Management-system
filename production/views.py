"""
Production screens: batches (list, new / edit draft, detail, start, complete,
cancel), packing, recipes, warehouses and reports.

Roles: everyone can look and create / edit drafts; starting, completing,
cancelling and deleting batches, and changing recipes and warehouses, need a
manager or the owner.
"""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _

from core.models import Product, Warehouse
from core.permissions import MANAGER, OWNER, manager_required, role_of
from core.services.periods import parse_date
from core.services.sale_service import stock_lots
from core.tenancy import company_of, tenant_object_or_404
from production import forms as f
from production.models import (
    BATCH_TYPES, PACKING, PROCESS, BatchExpense, BatchInput, BatchOutput, ProductionBatch, ProductionRecipe,
)
from production.services import engine


def can_manage(request):
    return request.user.is_superuser or role_of(request) in (OWNER, MANAGER)


# --------------------------------------------------------------------------
# Batches
# --------------------------------------------------------------------------

@login_required
def batch_list(request):
    company = company_of(request)
    batches = (
        ProductionBatch.objects.for_company(company)
        .select_related("recipe", "warehouse")
        .prefetch_related("outputs__product", "inputs__product")
    )
    status = request.GET.get("status", "")
    if status in dict(ProductionBatch.STATUSES):
        batches = batches.filter(status=status)
    batch_type = request.GET.get("type", "")
    if batch_type in dict(BATCH_TYPES):
        batches = batches.filter(batch_type=batch_type)
    date_from, date_to = parse_date(request.GET.get("from")), parse_date(request.GET.get("to"))
    if date_from:
        batches = batches.filter(date__gte=date_from)
    if date_to:
        batches = batches.filter(date__lte=date_to)
    q = request.GET.get("q", "").strip()
    if q:
        batches = batches.filter(
            Q(batch_no__icontains=q) | Q(inputs__product__name__icontains=q)
            | Q(outputs__product__name__icontains=q) | Q(recipe__name__icontains=q)
        ).distinct()
    return render(request, "production/batch_list.html", {
        "batches": batches[:300], "statuses": ProductionBatch.STATUSES, "types": BATCH_TYPES,
        "status": status, "batch_type": batch_type, "q": q, "date_from": date_from, "date_to": date_to,
        "can_manage": can_manage(request),
    })


def _from_recipe(recipe, qty):
    """Initial lines for a new batch, scaled from a recipe to `qty` (in the recipe's batch unit)."""
    factor = Decimal(qty) / Decimal(recipe.batch_size) if recipe.batch_size else Decimal("1")
    inputs = [{"product": line.product_id, "quantity": f.scale(line.quantity, factor), "unit": line.unit_id,
               "pack_size": line.pack_size} for line in recipe.inputs.all()]
    outputs = []
    for line in recipe.outputs.all():
        if line.yield_percent is not None:
            quantity = (Decimal(qty) * line.yield_percent / 100).quantize(Decimal("0.001"))
            unit = recipe.batch_unit_id
        else:
            quantity, unit = f.scale(line.quantity, factor), line.unit_id
        outputs.append({"product": line.product_id, "role": line.role, "quantity": quantity, "unit": unit,
                        "pack_size": line.pack_size, "market_value": line.market_value,
                        "fixed_percent": line.fixed_percent})
    expenses = [{"head": line.head, "amount": (line.amount * factor).quantize(Decimal("0.01")), "note": line.note}
                for line in recipe.expenses.all()]
    return inputs, outputs, expenses


def _formsets(request, company, batch, initial=None):
    lots = stock_lots(company)
    data = request.POST if request.method == "POST" else None
    initial = initial or ([], [], [])
    kwargs = {"instance": batch}

    def build(cls, prefix, rows, extra_kwargs):
        formset_cls = cls
        if rows and data is None:
            formset_cls = type(cls.__name__, (cls,), {"extra": len(rows) + 1})
        return formset_cls(data, prefix=prefix, initial=rows if data is None else None,
                           form_kwargs={"company": company, **extra_kwargs}, **kwargs)

    return (
        build(f.InputFormSet, "inputs", initial[0], {"lots": lots}),
        build(f.OutputFormSet, "outputs", initial[1], {}),
        build(f.ExpenseFormSet, "expenses", initial[2], {}),
    )


def _save_batch(request, company, batch, form, formsets, creating):
    before = engine.describe_lines(batch) if not creating else ""
    with transaction.atomic():
        batch = form.save(commit=False)
        batch.company = company
        if creating:
            batch.batch_no = engine.next_batch_no(company, batch.date)
            batch.created_by = request.user
        batch.save()
        for formset in formsets:
            formset.instance = batch
            formset.save()
        after = engine.describe_lines(batch)
        if creating:
            engine.log(batch, request.user, "created", to_status=batch.status, details=after)
        elif before != after or form.has_changed():
            changed = ", ".join(form.changed_data)
            engine.log(batch, request.user, "edited",
                       details=(f"Fields: {changed}. " if changed else "") + f"Before: {before} | After: {after}")
    return batch


def _batch_form_page(request, batch=None):
    company = company_of(request)
    creating = batch is None
    if creating:
        batch = ProductionBatch(company=company, date=timezone.localdate(),
                                batch_type=PACKING if request.GET.get("type") == PACKING else PROCESS)
    elif not batch.is_editable:
        messages.error(request, _("A completed or cancelled batch cannot be edited."))
        return redirect("production:batch_detail", batch_id=batch.id)

    initial = None
    recipe = None
    if creating and request.method == "GET" and request.GET.get("recipe", "").isdigit():
        recipe = ProductionRecipe.objects.for_company(company).filter(pk=int(request.GET["recipe"])).first()
        if recipe is not None:
            try:
                qty = Decimal(request.GET.get("qty") or recipe.batch_size)
            except ArithmeticError:
                qty = recipe.batch_size
            initial = _from_recipe(recipe, qty)
            batch.recipe = recipe
            batch.batch_type = recipe.batch_type
            batch.allocation_method = recipe.allocation_method

    if request.method == "POST":
        form = f.BatchForm(request.POST, instance=batch, company=company)
        formsets = _formsets(request, company, batch)
        if form.is_valid() and all(fs.is_valid() for fs in formsets):
            batch = _save_batch(request, company, batch, form, formsets, creating)
            messages.success(request, _("Batch %(no)s saved.") % {"no": batch.batch_no})
            if request.POST.get("complete") and can_manage(request):
                return _complete(request, batch)
            return redirect("production:batch_detail", batch_id=batch.id)
    else:
        form = f.BatchForm(instance=batch, company=company)
        formsets = _formsets(request, company, batch, initial)

    return render(request, "production/batch_form.html", {
        "form": form, "input_formset": formsets[0], "output_formset": formsets[1],
        "expense_formset": formsets[2], "batch": batch, "creating": creating,
        "recipes": ProductionRecipe.objects.for_company(company).filter(is_active=True),
        "recipe": recipe, "can_manage": can_manage(request),
    })


@login_required
def batch_create(request):
    return _batch_form_page(request)


@login_required
def batch_edit(request, batch_id):
    return _batch_form_page(request, tenant_object_or_404(ProductionBatch, request, batch_id))


@login_required
def batch_detail(request, batch_id):
    batch = tenant_object_or_404(ProductionBatch, request, batch_id)
    error = None
    try:
        figures = engine.calculate(batch)
    except engine.ProductionError as exc:
        figures, error = None, exc.messages
    consumption = []
    if batch.status == ProductionBatch.COMPLETED:
        from core.models import StockConsumption

        consumption = (StockConsumption.objects.for_company(batch.company)
                       .filter(source=StockConsumption.SOURCE_PRODUCTION, source_id=batch.id)
                       .select_related("product", "purchase_item__purchase__mill", "purchase_item__warehouse"))
    return render(request, "production/batch_detail.html", {
        "batch": batch, "figures": figures, "error": error, "consumption": consumption,
        "events": batch.events.select_related("user"), "can_manage": can_manage(request),
        "outputs_used": engine.outputs_used(batch) if batch.status == ProductionBatch.COMPLETED else False,
    })


def _complete(request, batch):
    try:
        engine.complete_batch(batch, request.user, allow_over_output=bool(request.POST.get("allow_over_output"))
                              or None)
    except engine.ProductionError as exc:
        for message in exc.messages:
            messages.error(request, message)
    else:
        messages.success(request, _("Batch %(no)s completed: stock updated.") % {"no": batch.batch_no})
    return redirect("production:batch_detail", batch_id=batch.id)


@login_required
@manager_required
def batch_complete(request, batch_id):
    batch = tenant_object_or_404(ProductionBatch, request, batch_id)
    if request.method != "POST":
        return redirect("production:batch_detail", batch_id=batch.id)
    return _complete(request, batch)


@login_required
@manager_required
def batch_start(request, batch_id):
    batch = tenant_object_or_404(ProductionBatch, request, batch_id)
    if request.method == "POST":
        try:
            engine.start_batch(batch, request.user)
        except engine.ProductionError as exc:
            messages.error(request, exc.messages[0])
    return redirect("production:batch_detail", batch_id=batch.id)


@login_required
@manager_required
def batch_cancel(request, batch_id):
    batch = tenant_object_or_404(ProductionBatch, request, batch_id)
    if request.method == "POST":
        try:
            engine.cancel_batch(batch, request.user, request.POST.get("reason", ""))
        except engine.ProductionError as exc:
            for message in exc.messages:
                messages.error(request, message)
        else:
            messages.success(request, _("Batch %(no)s cancelled.") % {"no": batch.batch_no})
    return redirect("production:batch_detail", batch_id=batch.id)


@login_required
@manager_required
def batch_delete(request, batch_id):
    """Only a draft can be deleted; anything else is cancelled instead (keeps the audit trail)."""
    batch = tenant_object_or_404(ProductionBatch, request, batch_id)
    if request.method == "POST":
        if batch.status != ProductionBatch.DRAFT:
            messages.error(request, _("Only a draft can be deleted. Cancel the batch instead."))
            return redirect("production:batch_detail", batch_id=batch.id)
        number = batch.batch_no
        batch.delete()
        messages.success(request, _("Draft %(no)s deleted.") % {"no": number})
    return redirect("production:batch_list")


# --------------------------------------------------------------------------
# Recipes
# --------------------------------------------------------------------------

@login_required
def recipe_list(request):
    company = company_of(request)
    recipes = (ProductionRecipe.objects.for_company(company)
               .prefetch_related("inputs__product", "outputs__product", "expenses", "batch_unit")
               .order_by("-is_active", "name"))
    return render(request, "production/recipe_list.html", {"recipes": recipes, "can_manage": can_manage(request)})


def _recipe_page(request, recipe=None):
    company = company_of(request)
    creating = recipe is None
    recipe = recipe or ProductionRecipe(company=company)
    data = request.POST if request.method == "POST" else None
    form = f.RecipeForm(data, instance=recipe, company=company)
    kw = {"instance": recipe, "form_kwargs": {"company": company}}
    formsets = [f.RecipeInputFormSet(data, prefix="inputs", **kw), f.RecipeOutputFormSet(data, prefix="outputs", **kw),
                f.RecipeExpenseFormSet(data, prefix="expenses", **kw)]
    if request.method == "POST" and form.is_valid() and all(fs.is_valid() for fs in formsets):
        with transaction.atomic():
            recipe = form.save(commit=False)
            recipe.company = company
            recipe.save()
            for formset in formsets:
                formset.instance = recipe
                formset.save()
        messages.success(request, _("Recipe “%(name)s” saved.") % {"name": recipe.name})
        return redirect("production:recipe_list")
    return render(request, "production/recipe_form.html", {
        "form": form, "input_formset": formsets[0], "output_formset": formsets[1], "expense_formset": formsets[2],
        "recipe": recipe, "creating": creating,
    })


@login_required
@manager_required
def recipe_create(request):
    return _recipe_page(request)


@login_required
@manager_required
def recipe_edit(request, recipe_id):
    return _recipe_page(request, tenant_object_or_404(ProductionRecipe, request, recipe_id))


@login_required
@manager_required
def recipe_delete(request, recipe_id):
    recipe = tenant_object_or_404(ProductionRecipe, request, recipe_id)
    if request.method == "POST":
        if recipe.batches.exists():
            recipe.is_active = False
            recipe.save(update_fields=["is_active"])
            messages.info(request, _("“%(name)s” is used by batches, so it was switched off instead of deleted.")
                          % {"name": recipe.name})
        else:
            name = recipe.name
            recipe.delete()
            messages.success(request, _("Recipe “%(name)s” deleted.") % {"name": name})
    return redirect("production:recipe_list")


# --------------------------------------------------------------------------
# Warehouses
# --------------------------------------------------------------------------

@login_required
def warehouse_list(request):
    company = company_of(request)
    Warehouse.default_for(company)
    form = f.WarehouseForm(company=company, prefix="wh")
    if request.method == "POST":
        if not can_manage(request):
            messages.error(request, _("You do not have permission for this action. Ask the account owner."))
            return redirect("production:warehouse_list")
        form = f.WarehouseForm(request.POST, company=company, prefix="wh")
        if form.is_valid():
            warehouse = form.save()
            messages.success(request, _("Warehouse “%(name)s” added.") % {"name": warehouse.name})
            return redirect("production:warehouse_list")

    from core.services.stock_moves import taken_per_lot
    from core.models import PurchaseItem

    taken = taken_per_lot(company)
    default = Warehouse.default_for(company)
    warehouses = list(Warehouse.objects.for_company(company))
    count = {w.id: 0 for w in warehouses}
    for lot in PurchaseItem.objects.for_company(company).only("id", "bag_count", "warehouse_id"):
        if Decimal(lot.bag_count) - taken.get(lot.id, 0) > 0:
            key = lot.warehouse_id or default.id
            count[key] = count.get(key, 0) + 1
    for warehouse in warehouses:
        warehouse.lot_count = count.get(warehouse.id, 0)
    return render(request, "production/warehouse_list.html", {
        "warehouses": warehouses, "form": form, "can_manage": can_manage(request),
    })


@login_required
@manager_required
def warehouse_edit(request, warehouse_id):
    company = company_of(request)
    warehouse = tenant_object_or_404(Warehouse, request, warehouse_id)
    form = f.WarehouseForm(request.POST or None, instance=warehouse, company=company)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Warehouse “%(name)s” saved.") % {"name": warehouse.name})
        return redirect("production:warehouse_list")
    return render(request, "core/unit_form.html", {
        "form": form, "title": _("Edit warehouse"), "object": warehouse, "cancel_url": "production:warehouse_list",
    })


@login_required
def product_lots(request):
    """JSON: lots in stock for a product (batch form helper)."""
    from django.http import JsonResponse

    company = company_of(request)
    product_id = request.GET.get("product", "")
    if not product_id.isdigit():
        raise Http404
    product = Product.objects.for_company(company).filter(pk=int(product_id)).first()
    if product is None:
        raise Http404
    lots = [lot for lot in stock_lots(company) if lot.product_id == product.id]
    return JsonResponse({"lots": [{"id": lot.id, "label": f._lot_label(lot)} for lot in lots]})
