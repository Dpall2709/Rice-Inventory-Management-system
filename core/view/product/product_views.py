"""
Products, and the units and categories they are counted and grouped in.

Nothing here is tied to one trade: a product is counted in a pack unit
(bag, box, carton, piece) and priced per a rate unit (kg, piece, litre),
with a pack size linking the two.
"""

from collections import defaultdict
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from core.forms import ProductCategoryForm, ProductForm, UnitForm
from core.models import Product, ProductCategory, Unit
from core.permissions import manager_required
from core.services.catalog import seed_company_catalog
from core.tenancy import company_of, tenant_object_or_404


@login_required
def product_list(request):
    company = company_of(request)
    q = request.GET.get("q", "").strip()
    category_id = request.GET.get("category", "")

    products = (
        Product.objects.for_company(company)
        .select_related("category", "unit", "rate_unit")
        .order_by("name")
    )
    if q:
        from core.services.search import FIELDS, text_filter

        products = text_filter(products, q, FIELDS["product"])
    if category_id == "none":
        products = products.filter(category__isnull=True)
    elif category_id.isdigit():
        products = products.filter(category_id=int(category_id))
    kind = request.GET.get("kind", "")
    if kind in dict(Product.KIND_CHOICES):
        products = products.filter(kind=kind)
    else:
        kind = ""

    # Stock in hand per product, split by pack size (25 kg and 50 kg bags).
    from core.services.sale_service import product_stock

    stock = defaultdict(list)
    for (product_id, pack_size), quantity in product_stock(company).items():
        if quantity:
            stock[product_id].append((Decimal(pack_size), Decimal(quantity)))
    products = list(products)
    for product in products:
        lines = sorted(stock.get(product.id, []))
        product.stock_qty = sum((qty for _size, qty in lines), Decimal("0"))
        product.stock_lines = lines if len(lines) > 1 or (lines and lines[0][0] != product.default_pack_size) else []

    return render(request, "core/product_list.html", {
        "products": products,
        "categories": ProductCategory.objects.for_company(company).filter(is_active=True),
        "category_id": category_id,
        "kinds": Product.KIND_CHOICES,
        "kind": kind,
        "uncategorised": Product.objects.for_company(company).filter(category__isnull=True).exists(),
    })


def _ensure_units(company):
    """Older companies may have no units yet; give them the defaults once."""
    if not Unit.objects.for_company(company).exists():
        seed_company_catalog(company)


@login_required
def add_product(request):
    company = company_of(request)
    _ensure_units(company)

    if request.method == "POST":
        form = ProductForm(request.POST, company=company)
        if form.is_valid():
            product = form.save(commit=False)
            product.company = company
            product.save()
            messages.success(request, "✅ " + _("Product saved successfully!"))
            if request.POST.get("save_and_new"):
                return redirect("add_product")
            return redirect("product_list")
    else:
        form = ProductForm(company=company)

    return render(request, "core/product_form.html", {"form": form, "mode": "add"})


@login_required
def edit_product(request, product_id):
    company = company_of(request)
    product = tenant_object_or_404(Product, request, product_id)
    _ensure_units(company)

    if request.method == "POST":
        form = ProductForm(request.POST, instance=product, company=company)
        if form.is_valid():
            form.save()
            messages.success(request, "✅ " + _("Product updated successfully!"))
            return redirect("product_list")
    else:
        form = ProductForm(instance=product, company=company)

    return render(request, "core/product_form.html", {"form": form, "mode": "edit", "product": product})


@login_required
def units_and_categories(request):
    """
    Units, unit categories and product categories on one page.

    Everyone can look; adding needs a manager or the owner (the role rule of
    every other master).
    """
    from core.forms import UnitCategoryForm
    from core.models import UnitCategory
    from core.permissions import MANAGER, OWNER, role_of

    company = company_of(request)
    _ensure_units(company)
    can_edit = request.user.is_superuser or role_of(request) in (OWNER, MANAGER)

    unit_form = UnitForm(company=company, prefix="unit")
    category_form = ProductCategoryForm(company=company, prefix="cat")
    unit_category_form = UnitCategoryForm(company=company, prefix="ucat")

    if request.method == "POST":
        if not can_edit:
            messages.error(request, _("You do not have permission for this action. Ask the account owner."))
            return redirect("units_and_categories")
        if "add_unit" in request.POST:
            unit_form = UnitForm(request.POST, company=company, prefix="unit")
            if unit_form.is_valid():
                unit = unit_form.save()
                messages.success(request, _("Unit “%(name)s” added.") % {"name": unit.name})
                return redirect("units_and_categories")
        elif "add_category" in request.POST:
            category_form = ProductCategoryForm(request.POST, company=company, prefix="cat")
            if category_form.is_valid():
                category = category_form.save(commit=False)
                category.company = company
                category.save()
                messages.success(request, _("Category “%(name)s” added.") % {"name": category.name})
                return redirect("units_and_categories")
        elif "add_unit_category" in request.POST:
            unit_category_form = UnitCategoryForm(request.POST, company=company, prefix="ucat")
            if unit_category_form.is_valid():
                unit_category = unit_category_form.save()
                messages.success(request, _("Unit category “%(name)s” added. Now add its base unit (factor 1).")
                                 % {"name": unit_category.name})
                return redirect("units_and_categories")

    products = Product.objects.for_company(company)
    units = list(
        Unit.objects.for_company(company).select_related("category", "category__base_unit")
        .order_by("-is_active", "name")
    )
    for unit in units:
        used = products.filter(Q(unit=unit) | Q(rate_unit=unit))
        unit.product_count = used.count()
        unit.active_product_count = used.filter(is_active=True).count()

    unit_categories = list(
        UnitCategory.objects.for_company(company).select_related("base_unit").order_by("-is_active", "name")
    )
    by_category = defaultdict(list)
    for unit in units:
        by_category[unit.category_id].append(unit)
    for unit_category in unit_categories:
        unit_category.unit_rows = sorted(by_category.get(unit_category.id, []), key=lambda u: (u.factor, u.name))
    uncategorised_units = by_category.get(None, [])

    categories = list(
        ProductCategory.objects.for_company(company)
        .annotate(
            product_count=Count("products", filter=Q(products__company=company)),
            active_product_count=Count("products", filter=Q(products__company=company, products__is_active=True)),
        )
        .order_by("-is_active", "name")
    )

    return render(request, "core/units_categories.html", {
        "units": units,
        "unit_categories": unit_categories,
        "uncategorised_units": uncategorised_units,
        "categories": categories,
        "uncategorised": products.filter(category__isnull=True, is_active=True).count(),
        "unit_form": unit_form,
        "category_form": category_form,
        "unit_category_form": unit_category_form,
        "can_edit": can_edit,
    })


@login_required
@manager_required
def toggle_unit(request, unit_id):
    unit = tenant_object_or_404(Unit, request, unit_id)
    if request.method == "POST":
        if unit.is_active:
            in_use = (
                Product.objects.for_company(unit.company)
                .filter(Q(unit=unit) | Q(rate_unit=unit), is_active=True).count()
            )
            if in_use:
                messages.error(request, ngettext(
                    "“%(name)s” is used by %(count)d active product. Change that product's unit or "
                    "switch the product off first.",
                    "“%(name)s” is used by %(count)d active products. Change their unit or "
                    "switch those products off first.",
                    in_use,
                ) % {"name": unit.name, "count": in_use})
                return redirect("units_and_categories")
        unit.is_active = not unit.is_active
        unit.save(update_fields=["is_active"])
    return redirect("units_and_categories")


@login_required
@manager_required
def toggle_category(request, category_id):
    category = tenant_object_or_404(ProductCategory, request, category_id)
    if request.method == "POST":
        if category.is_active:
            in_use = Product.objects.for_company(category.company).filter(category=category, is_active=True).count()
            if in_use:
                messages.error(request, ngettext(
                    "“%(name)s” has %(count)d active product. Move it to another category or "
                    "switch it off first.",
                    "“%(name)s” has %(count)d active products. Move them to another category or "
                    "switch them off first.",
                    in_use,
                ) % {"name": category.name, "count": in_use})
                return redirect("units_and_categories")
        category.is_active = not category.is_active
        category.save(update_fields=["is_active"])
    return redirect("units_and_categories")
