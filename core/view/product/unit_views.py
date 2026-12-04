"""
Unit categories and units: view, edit and delete.

Adding happens on the Units & categories page (product_views). Everyone in
the company can look; changing needs a manager or the owner. A unit or a
category is deleted only when nothing uses it - otherwise it is switched off,
so old bills and production batches keep their units.
"""

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from core.forms import UnitCategoryForm, UnitForm
from core.models import Product, Unit, UnitCategory
from core.permissions import MANAGER, OWNER, manager_required, role_of
from core.services.units import sync_base_unit
from core.tenancy import company_of, tenant_object_or_404
from core.utils import qty_str


def _can_edit(request):
    return request.user.is_superuser or role_of(request) in (OWNER, MANAGER)


def unit_usage(unit):
    """How many products use the unit (as pack or rate unit)."""
    return Product.objects.for_company(unit.company).filter(Q(unit=unit) | Q(rate_unit=unit)).count()


@login_required
def unit_category_detail(request, category_id):
    """A category, its units and what one of each is in the base unit."""
    category = tenant_object_or_404(UnitCategory, request, category_id)
    units = list(category.units.order_by("factor", "name"))
    base = category.base_unit
    rows = []
    for unit in units:
        unit.product_count = unit_usage(unit)
        rows.append({
            "unit": unit,
            "in_base": Decimal(unit.factor) / Decimal(base.factor) if base and category.kind == "measure" else None,
        })
    return render(request, "core/unit_category_detail.html", {
        "category": category,
        "rows": rows,
        "base": base,
        "can_edit": _can_edit(request),
    })


@login_required
@manager_required
def edit_unit_category(request, category_id):
    category = tenant_object_or_404(UnitCategory, request, category_id)
    company = company_of(request)
    if request.method == "POST":
        form = UnitCategoryForm(request.POST, instance=category, company=company)
        if form.is_valid():
            if not form.cleaned_data.get("is_active") and category.is_active:
                in_use = category.units.filter(is_active=True).count()
                if in_use:
                    form.add_error("is_active", _("Switch off its %(count)d active unit(s) first.") % {"count": in_use})
            if not form.errors:
                form.save()
                messages.success(request, _("Unit category “%(name)s” saved.") % {"name": category.name})
                return redirect("unit_category_detail", category_id=category.id)
    else:
        form = UnitCategoryForm(instance=category, company=company)
    return render(request, "core/unit_form.html", {
        "form": form, "title": _("Edit unit category"), "object": category,
        "cancel_url": "units_and_categories",
    })


@login_required
@manager_required
def delete_unit_category(request, category_id):
    """Delete an empty category; one that still has units is switched off instead."""
    category = tenant_object_or_404(UnitCategory, request, category_id)
    if request.method == "POST":
        if category.units.exists():
            if category.units.filter(is_active=True).exists():
                messages.error(request, _("“%(name)s” still has active units. Delete or switch them off first.")
                               % {"name": category.name})
            else:
                category.is_active = False
                category.save(update_fields=["is_active"])
                messages.info(request, _("“%(name)s” has units, so it was switched off instead of deleted.")
                              % {"name": category.name})
        else:
            name = category.name
            category.delete()
            messages.success(request, _("Unit category “%(name)s” deleted.") % {"name": name})
    return redirect("units_and_categories")


@login_required
@manager_required
def edit_unit(request, unit_id):
    unit = tenant_object_or_404(Unit, request, unit_id)
    company = company_of(request)
    if request.method == "POST":
        form = UnitForm(request.POST, instance=unit, company=company)
        if form.is_valid():
            if unit.is_active and not form.cleaned_data.get("is_active"):
                active = Product.objects.for_company(company).filter(
                    Q(unit=unit) | Q(rate_unit=unit), is_active=True).count()
                if active:
                    form.add_error("is_active", _("Used by %(count)d active product(s), so it cannot be switched off.")
                                   % {"count": active})
            if not form.errors:
                form.save()
                messages.success(request, _("Unit “%(name)s” saved.") % {"name": unit.name})
                return redirect("units_and_categories")
    else:
        form = UnitForm(instance=unit, company=company)
    return render(request, "core/unit_form.html", {
        "form": form, "title": _("Edit unit"), "object": unit, "cancel_url": "units_and_categories",
        "usage": unit_usage(unit),
    })


@login_required
@manager_required
def delete_unit(request, unit_id):
    """
    Delete a unit nothing refers to. A unit used by a product, a production
    batch or a recipe is switched off instead, so history keeps its unit.
    """
    unit = tenant_object_or_404(Unit, request, unit_id)
    if request.method != "POST":
        return redirect("units_and_categories")

    name = unit.name
    category = unit.category
    if category is not None and category.kind == "measure" and category.base_unit_id == unit.pk \
            and category.units.exclude(pk=unit.pk).exists():
        messages.error(request, _("%(unit)s is the base unit of %(category)s. Delete the other units of the "
                                  "category first.") % {"unit": name, "category": category.name})
        return redirect("units_and_categories")

    deleted = False
    if not unit_usage(unit):
        try:
            with transaction.atomic():
                if category is not None and category.base_unit_id == unit.pk:
                    category.base_unit = None
                    category.save(update_fields=["base_unit"])
                unit.delete()
                deleted = True
        except ProtectedError:
            deleted = False
    if deleted:
        if category is not None:
            sync_base_unit(category)
        messages.success(request, _("Unit “%(name)s” deleted.") % {"name": name})
        return redirect("units_and_categories")

    active = Product.objects.for_company(unit.company).filter(Q(unit=unit) | Q(rate_unit=unit), is_active=True).count()
    if active:
        messages.error(request, _("“%(name)s” is used by %(count)d active product(s). Change their unit first.")
                       % {"name": name, "count": active})
    else:
        unit.is_active = False
        unit.save(update_fields=["is_active"])
        messages.info(request, _("“%(name)s” is used in your records, so it was switched off instead of deleted.")
                      % {"name": name})
    return redirect("units_and_categories")


@login_required
def unit_converter(request):
    """A small calculator: 5 quintal = 500 kg. Also a JSON endpoint for forms (?format=json)."""
    from django.http import JsonResponse

    from core.services.units import UnitConversionError, convert, fmt

    company = company_of(request)
    units = Unit.objects.for_company(company).filter(is_active=True).select_related("category")
    result = error = None
    qty = request.GET.get("qty", "")
    from_id, to_id = request.GET.get("from", ""), request.GET.get("to", "")
    if qty and from_id.isdigit() and to_id.isdigit():
        source = units.filter(pk=int(from_id)).first()
        target = units.filter(pk=int(to_id)).first()
        try:
            value = convert(Decimal(qty), source, target)
            result = {"value": qty_str(value), "text": f"{fmt(Decimal(qty), source)} = {fmt(value, target)}"}
        except (UnitConversionError, ArithmeticError, ValueError) as exc:
            error = str(exc) if isinstance(exc, UnitConversionError) else _("Enter a valid quantity.")
    if request.GET.get("format") == "json":
        return JsonResponse({"result": result, "error": error}, status=400 if error else 200)
    return render(request, "core/unit_converter.html", {
        "units": units.order_by("category__name", "factor"), "result": result, "error": error,
        "qty": qty, "from_id": from_id, "to_id": to_id,
    })
