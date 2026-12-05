"""Forms for production batches, recipes and warehouses - every dropdown limited to one company."""

from decimal import Decimal

from django import forms
from django.forms import inlineformset_factory
from django.utils.translation import gettext_lazy as _

from core.models import Product, PurchaseItem, Unit, Warehouse
from core.utils import qty_str
from production.models import (
    BatchExpense, BatchInput, BatchOutput, ProductionBatch, ProductionRecipe, RecipeExpense, RecipeInput,
    RecipeOutput,
)

INPUT = {"class": "input"}
SELECT = {"class": "select"}
NUM = {"class": "input", "step": "0.001", "min": "0"}


def _products(company):
    return Product.objects.for_company(company).filter(is_active=True).select_related("unit", "rate_unit").order_by("name")


def _units(company):
    return Unit.objects.for_company(company).filter(is_active=True).order_by("name")


class CompanyFormMixin:
    """Limit every foreign-key dropdown to the company (keeping a since-deactivated current value)."""

    company_fields = {}

    def limit(self, company):
        sources = {
            "product": _products(company), "unit": _units(company), "wastage_unit": _units(company),
            "batch_unit": _units(company),
            "warehouse": Warehouse.objects.for_company(company).filter(is_active=True),
            "recipe": ProductionRecipe.objects.for_company(company).filter(is_active=True),
        }
        for name, queryset in sources.items():
            if name not in self.fields:
                continue
            current = getattr(self.instance, f"{name}_id", None)
            if current:
                queryset = queryset | queryset.model.objects.filter(pk=current, **{
                    getattr(queryset.model, "company_path", "company"): company})
            self.fields[name].queryset = queryset.distinct()


class BatchForm(CompanyFormMixin, forms.ModelForm):
    class Meta:
        model = ProductionBatch
        fields = ["date", "batch_type", "recipe", "warehouse", "allocation_method", "allow_over_output",
                  "wastage_qty", "wastage_unit", "wastage_note", "notes"]
        widgets = {
            "date": forms.DateInput(attrs={"class": "input", "type": "date"}, format="%Y-%m-%d"),
            "batch_type": forms.Select(attrs=SELECT),
            "recipe": forms.Select(attrs=SELECT),
            "warehouse": forms.Select(attrs=SELECT),
            "allocation_method": forms.Select(attrs=SELECT),
            "wastage_qty": forms.NumberInput(attrs=NUM),
            "wastage_unit": forms.Select(attrs=SELECT),
            "wastage_note": forms.TextInput(attrs={**INPUT, "placeholder": _("e.g. stones, dust")}),
            "notes": forms.Textarea(attrs={"class": "textarea", "rows": 2}),
        }
        labels = {
            "date": _("Date"), "batch_type": _("Type"), "recipe": _("Recipe"), "warehouse": _("Warehouse"),
            "allocation_method": _("Share the cost by"),
            "allow_over_output": _("Allow more output than input (e.g. water added)"),
            "wastage_qty": _("Recorded wastage"), "wastage_unit": _("Wastage unit"),
            "wastage_note": _("Wastage note"), "notes": _("Notes"),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        self.limit(company)
        self.fields["recipe"].required = False
        self.fields["warehouse"].required = False
        self.fields["warehouse"].empty_label = _("Any warehouse")

    def clean_wastage_qty(self):
        value = self.cleaned_data.get("wastage_qty")
        if value is not None and value < 0:
            raise forms.ValidationError(_("Cannot be negative."))
        return value


def _lot_label(lot):
    extra = "".join(f" · {part}" for part in (lot.lot_number, getattr(lot.warehouse, "name", "")) if part)
    return (f"{lot.product.name} · {lot.purchase.invoice_no} · {lot.purchase.purchase_date:%d %b %Y} · "
            f"{qty_str(lot.bags_left)} × {qty_str(lot.bag_weight)} {lot.product.rate_unit_label}{extra}")


class BatchInputForm(CompanyFormMixin, forms.ModelForm):
    class Meta:
        model = BatchInput
        fields = ["product", "quantity", "unit", "pack_size", "lot"]
        widgets = {
            "product": forms.Select(attrs=SELECT), "quantity": forms.NumberInput(attrs=NUM),
            "unit": forms.Select(attrs=SELECT), "pack_size": forms.NumberInput(attrs=NUM),
            "lot": forms.Select(attrs=SELECT),
        }
        labels = {"product": _("Material"), "quantity": _("Quantity"), "unit": _("Unit"),
                  "pack_size": _("Pack size"), "lot": _("Lot (empty = oldest first)")}

    def __init__(self, *args, company=None, lots=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit(company)
        self.fields["unit"].required = False
        self.fields["unit"].empty_label = _("Product's rate unit")
        self.fields["lot"].required = False
        self.fields["lot"].empty_label = _("FIFO")
        lots = lots or []
        ids = [lot.id for lot in lots]
        current = self.instance.lot_id
        if current and current not in ids:
            ids.append(current)
        self.fields["lot"].queryset = PurchaseItem.objects.for_company(company).filter(id__in=ids)
        labels = {lot.id: _lot_label(lot) for lot in lots}
        self.fields["lot"].label_from_instance = lambda lot: labels.get(lot.id, str(lot))

    def clean_quantity(self):
        qty = self.cleaned_data.get("quantity")
        if qty is not None and qty <= 0:
            raise forms.ValidationError(_("Must be more than zero."))
        return qty

    def clean(self):
        cleaned = super().clean()
        lot, product = cleaned.get("lot"), cleaned.get("product")
        if lot and product and lot.product_id != product.id:
            self.add_error("lot", _("This lot is a different product."))
        return cleaned


class BatchOutputForm(CompanyFormMixin, forms.ModelForm):
    class Meta:
        model = BatchOutput
        fields = ["product", "role", "quantity", "unit", "pack_size", "market_value", "fixed_percent"]
        widgets = {
            "product": forms.Select(attrs=SELECT), "role": forms.Select(attrs=SELECT),
            "quantity": forms.NumberInput(attrs=NUM), "unit": forms.Select(attrs=SELECT),
            "pack_size": forms.NumberInput(attrs=NUM), "market_value": forms.NumberInput(attrs=NUM),
            "fixed_percent": forms.NumberInput(attrs=NUM),
        }
        labels = {"product": _("Output"), "role": _("Main / by-product"), "quantity": _("Quantity"),
                  "unit": _("Unit"), "pack_size": _("Pack size"),
                  "market_value": _("Market value / NRV per rate unit"), "fixed_percent": _("Cost share %")}

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit(company)
        self.fields["unit"].required = False
        self.fields["unit"].empty_label = _("Product's rate unit")

    def clean_quantity(self):
        qty = self.cleaned_data.get("quantity")
        if qty is not None and qty <= 0:
            raise forms.ValidationError(_("Must be more than zero."))
        return qty

    def clean_pack_size(self):
        size = self.cleaned_data.get("pack_size")
        if size is not None and size <= 0:
            raise forms.ValidationError(_("Must be more than zero."))
        return size


class BatchExpenseForm(forms.ModelForm):
    class Meta:
        model = BatchExpense
        fields = ["head", "amount", "note"]
        widgets = {"head": forms.Select(attrs=SELECT),
                   "amount": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0"}),
                   "note": forms.TextInput(attrs=INPUT)}
        labels = {"head": _("Expense"), "amount": _("Amount (₹)"), "note": _("Note")}

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)

    def clean_amount(self):
        amount = self.cleaned_data.get("amount")
        if amount is not None and amount < 0:
            raise forms.ValidationError(_("Cannot be negative."))
        return amount


InputFormSet = inlineformset_factory(ProductionBatch, BatchInput, form=BatchInputForm, extra=1, can_delete=True)
OutputFormSet = inlineformset_factory(ProductionBatch, BatchOutput, form=BatchOutputForm, extra=1, can_delete=True)
ExpenseFormSet = inlineformset_factory(ProductionBatch, BatchExpense, form=BatchExpenseForm, extra=1,
                                       can_delete=True)


# --------------------------------------------------------------------------
# Recipes
# --------------------------------------------------------------------------

class RecipeForm(CompanyFormMixin, forms.ModelForm):
    class Meta:
        model = ProductionRecipe
        fields = ["name", "batch_type", "batch_size", "batch_unit", "allocation_method", "description", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={**INPUT, "placeholder": _("e.g. Paddy milling, Wheat to atta")}),
            "batch_type": forms.Select(attrs=SELECT), "batch_size": forms.NumberInput(attrs=NUM),
            "batch_unit": forms.Select(attrs=SELECT), "allocation_method": forms.Select(attrs=SELECT),
            "description": forms.Textarea(attrs={"class": "textarea", "rows": 2}),
        }
        labels = {"name": _("Recipe name"), "batch_type": _("Type"), "batch_size": _("Standard batch size"),
                  "batch_unit": _("Batch unit"), "allocation_method": _("Share the cost by"),
                  "description": _("Description"), "is_active": _("Active")}

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        self.limit(company)
        self.fields["batch_unit"].required = False
        self.fields["is_active"].required = False
        if not self.instance.pk:
            self.fields["is_active"].initial = True

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        clash = ProductionRecipe.objects.for_company(self.company).filter(name__iexact=name)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError(_("A recipe with this name already exists."))
        return name

    def clean_batch_size(self):
        size = self.cleaned_data.get("batch_size")
        if size is None or size <= 0:
            raise forms.ValidationError(_("Must be more than zero."))
        return size


class RecipeInputForm(CompanyFormMixin, forms.ModelForm):
    class Meta:
        model = RecipeInput
        fields = ["product", "quantity", "unit", "pack_size"]
        widgets = {"product": forms.Select(attrs=SELECT), "quantity": forms.NumberInput(attrs=NUM),
                   "unit": forms.Select(attrs=SELECT), "pack_size": forms.NumberInput(attrs=NUM)}
        labels = BatchInputForm.Meta.labels

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit(company)
        self.fields["unit"].required = False


class RecipeOutputForm(CompanyFormMixin, forms.ModelForm):
    class Meta:
        model = RecipeOutput
        fields = ["product", "role", "yield_percent", "quantity", "unit", "pack_size", "market_value",
                  "fixed_percent"]
        widgets = {"product": forms.Select(attrs=SELECT), "role": forms.Select(attrs=SELECT),
                   "yield_percent": forms.NumberInput(attrs=NUM), "quantity": forms.NumberInput(attrs=NUM),
                   "unit": forms.Select(attrs=SELECT), "pack_size": forms.NumberInput(attrs=NUM),
                   "market_value": forms.NumberInput(attrs=NUM), "fixed_percent": forms.NumberInput(attrs=NUM)}
        labels = {**BatchOutputForm.Meta.labels, "yield_percent": _("Expected yield %"),
                  "quantity": _("…or quantity per batch")}

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit(company)
        self.fields["unit"].required = False

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("product") and cleaned.get("yield_percent") is None and cleaned.get("quantity") is None \
                and not cleaned.get("DELETE"):
            raise forms.ValidationError(_("Give an expected yield % or a quantity per batch."))
        return cleaned


class RecipeExpenseForm(forms.ModelForm):
    class Meta:
        model = RecipeExpense
        fields = ["head", "amount", "note"]
        widgets = BatchExpenseForm.Meta.widgets
        labels = BatchExpenseForm.Meta.labels

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)


RecipeInputFormSet = inlineformset_factory(ProductionRecipe, RecipeInput, form=RecipeInputForm, extra=1,
                                           can_delete=True)
RecipeOutputFormSet = inlineformset_factory(ProductionRecipe, RecipeOutput, form=RecipeOutputForm, extra=1,
                                            can_delete=True)
RecipeExpenseFormSet = inlineformset_factory(ProductionRecipe, RecipeExpense, form=RecipeExpenseForm, extra=1,
                                             can_delete=True)


class WarehouseForm(forms.ModelForm):
    class Meta:
        model = Warehouse
        fields = ["name", "code", "address", "is_default", "is_active"]
        widgets = {"name": forms.TextInput(attrs={**INPUT, "placeholder": _("e.g. Main godown, Mill store")}),
                   "code": forms.TextInput(attrs=INPUT), "address": forms.TextInput(attrs=INPUT)}
        labels = {"name": _("Warehouse name"), "code": _("Code"), "address": _("Address"),
                  "is_default": _("Default warehouse"), "is_active": _("Active")}

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        self.fields["is_active"].required = False
        if not self.instance.pk:
            self.fields["is_active"].initial = True

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        clash = Warehouse.objects.for_company(self.company).filter(name__iexact=name)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError(_("A warehouse with this name already exists."))
        return name

    def clean_is_active(self):
        if not self.instance.pk and self.add_prefix("is_active") not in self.data:
            return True
        active = self.cleaned_data.get("is_active")
        if self.instance.pk and self.instance.is_default and not active:
            raise forms.ValidationError(_("The default warehouse cannot be switched off."))
        return active

    def save(self, commit=True):
        warehouse = super().save(commit=False)
        warehouse.company = self.company
        if commit:
            warehouse.save()
            if warehouse.is_default:
                Warehouse.objects.for_company(self.company).exclude(pk=warehouse.pk).update(is_default=False)
            elif not Warehouse.objects.for_company(self.company).filter(is_default=True).exists():
                Warehouse.default_for(self.company)
        return warehouse


def scale(value, factor):
    return (Decimal(value) * factor).quantize(Decimal("0.001")) if value is not None else None
