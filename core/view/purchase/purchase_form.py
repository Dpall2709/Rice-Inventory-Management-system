"""
Entering and editing a purchase bill.

One screen records: the supplier's bill, its product lines with GST, the bill-level
charges, and whatever you paid at that moment.
"""

import json

from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from core.forms import PurchaseForm, PurchaseItemFormSet
from core.models import Payment, Product, Purchase
from core.permissions import manager_required
from core.services.invoice_number import next_purchase_ref
from core.services.gst import record_adjustment, saved_manual_taxable, saved_manual_values
from core.services.purchase_service import apply_totals, calculated_gst, calculated_taxable, suggested_tax_type
from core.utils import qty_str
from core.tenancy import company_of, tenant_object_or_404

from ..base_imports import *


def product_tax_map(company):
    """
    GST%, HSN and pack size of each product, handed to the page as JSON so
    choosing a product fills them in automatically.
    """
    products = Product.objects.filter(company=company, is_active=True).select_related("unit", "rate_unit")
    return json.dumps({
        str(p.id): {
            "gst": float(p.gst_percent or 0),
            "hsn": p.hsn_code or "",
            "name": p.name,
            "pack_size": float(p.default_pack_size or 1),
            "unit": p.unit_label,
            "rate_unit": p.rate_unit_label,
        }
        for p in products
    })


def _supplier_from(request, company):
    """The supplier named in ?mill=<id> (or the posted lock), if it is this company's."""
    raw = request.GET.get("mill") or request.POST.get("locked_mill") or ""
    if not raw.isdigit():
        return None
    from core.models import Mill

    return Mill.objects.for_company(company).filter(pk=int(raw), is_active=True).first()


def _lock_supplier(form, supplier):
    """The bill belongs to this supplier: no dropdown to pick another one."""
    from django import forms as django_forms

    form.fields["mill"].widget = django_forms.HiddenInput()
    form.fields["mill"].initial = supplier.id
    if form.is_bound:
        data = form.data.copy()
        data["mill"] = str(supplier.id)
        form.data = data


def next_bill_numbers(company):
    """
    {mill id: number a bill without its own number will get} - a hint in the
    form. It is the next PUR- reference, the same for every supplier.
    """
    from core.models import Mill
    from core.services.invoice_number import peek_purchase_ref

    upcoming = peek_purchase_ref(company)
    return json.dumps({
        str(mill_id): upcoming
        for mill_id in Mill.objects.for_company(company).filter(is_active=True).values_list("id", flat=True)
    })


def split_charges(purchase, form, items=None):
    """
    Decide where transport and labour belong.

    Each has one amount box and one tick box:

        ticked   - the MILL charged it on its bill, so it is added to the bill
                   total and you owe it to the mill
        unticked - YOU paid it (your truck, your labour), so the mill's bill
                   stays pure rice and the money is recorded as your expense

    Either way it counts towards the cost per kg - it is what the rice cost you.

    With a hamali rate on the bill, the labour amount is worked out from the
    lines (quantity x rate x times) instead of the typed figure.
    """
    data = form.cleaned_data

    if items is not None:
        from core.services.hamali import apply_purchase_hamali

        worked_out = apply_purchase_hamali(purchase, items)
        if worked_out is not None:
            data["labour_amount"] = worked_out

    transport = data.get("transport_amount") or 0
    labour = data.get("labour_amount") or 0

    purchase.freight_charge = transport if data.get("transport_by_mill") else 0
    purchase.labour_charge = labour if data.get("labour_by_mill") else 0

    return {
        "transport": (transport, bool(data.get("transport_by_mill"))),
        "labour": (labour, bool(data.get("labour_by_mill"))),
    }


def save_own_expenses(purchase, form):
    """
    Store what the buyer paid themselves.

    These never touch the mill's balance; they are part of the cost of the
    goods, which is what the cost-per-kg figure is built from.

    Paid or pending: the labour / hamali line follows the "Hamali paid now"
    box (unticked = still owed, listed under Unloading / hamali charges).
    Every other line, and the labour line when the box was not on the page,
    keeps the paid state it had (a new bill: paid on the bill date).
    """
    from core.models import PurchaseExpense

    before = {
        e.category: (e.is_paid, e.paid_date)
        for e in PurchaseExpense.objects.filter(purchase=purchase)
    }
    PurchaseExpense.objects.filter(purchase=purchase).delete()

    data = form.cleaned_data
    today = timezone.localdate()

    def paid_state(category):
        was_paid, paid_on = before.get(category, (True, None))
        if category == PurchaseExpense.LABOUR and data.get("hamali_paid_now") is not None:
            if not data["hamali_paid_now"]:
                return False, None
            if category in before and not was_paid:
                return True, today          # was pending, paid now
            return True, paid_on or purchase.purchase_date
        if not was_paid:
            return False, None
        return True, paid_on or purchase.purchase_date

    entries = []
    if not data.get("transport_by_mill"):
        entries.append((PurchaseExpense.TRANSPORT, data.get("transport_amount"), ""))
    if not data.get("labour_by_mill"):
        entries.append((PurchaseExpense.LABOUR, data.get("labour_amount"), ""))
    entries.append((PurchaseExpense.OTHER, data.get("expense_other"),
                    data.get("expense_other_note") or ""))

    created = []
    for category, amount, note in entries:
        if not amount or amount <= 0:
            continue
        is_paid, paid_date = paid_state(category)
        created.append(PurchaseExpense.objects.create(
            purchase=purchase,
            category=category,
            amount=amount,
            notes=note,
            expense_date=purchase.purchase_date,
            is_paid=is_paid,
            paid_date=paid_date,
        ))

    return created


def record_payment(purchase, amount, mode, company):
    """A payment made while entering the bill, so the mill ledger is right at once."""
    if not amount or amount <= 0:
        return None

    return Payment.objects.create(
        company=company,
        related_type="purchase",
        mill=purchase.mill,
        purchase=purchase,
        amount=amount,
        payment_mode=mode or "Cash",
        payment_date=purchase.purchase_date,
        notes="Paid while entering the bill.",
    )


@login_required
def add_purchase(request):
    from .scan import attach_scan, clear_draft, draft_initial, get_draft

    company = company_of(request)

    # A bill scanned at /purchase/scan/ arrives here as ?scan=1 with its draft
    # in the session; the form is pre-filled and the user checks it.
    scan_draft = get_draft(request) if (request.GET.get("scan") or request.POST.get("scan")) else None

    # Opened from a supplier's page ("Add purchase bill"): the supplier is
    # fixed, and saving goes back to that supplier.
    supplier = _supplier_from(request, company)

    if request.method == "POST":
        gst_before = (None, None, None)
        taxable_before = None
        form = PurchaseForm(request.POST, company=company)
        formset = PurchaseItemFormSet(request.POST, form_kwargs={"company": company})
        if supplier:
            _lock_supplier(form, supplier)

        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                purchase = form.save(commit=False)
                purchase.company = company
                purchase.total_amount = 0
                purchase.purchase_ref = next_purchase_ref(company, purchase.purchase_date)
                if not purchase.invoice_no:
                    if not purchase.purchase_ref:
                        purchase.purchase_ref = next_purchase_ref(company, purchase.purchase_date)
                    purchase.invoice_no = purchase.purchase_ref
                purchase.save()

                items = []
                for item_form in formset.forms:
                    if item_form.cleaned_data.get("DELETE"):
                        continue
                    if not item_form.cleaned_data.get("product"):
                        continue

                    item = item_form.save(commit=False)
                    item.purchase = purchase
                    items.append(item)

                split_charges(purchase, form, items)

                apply_totals(
                    purchase,
                    items,
                    tax_type=form.cleaned_data["tax_type"],
                    discount=form.cleaned_data.get("discount_amount") or 0,
                    freight=purchase.freight_charge,
                    labour=purchase.labour_charge,
                )

                for item in items:
                    item.save()

                discount = form.cleaned_data.get("discount_amount") or 0
                record_adjustment(
                    purchase, gst_before,
                    calculated_gst(items, purchase.tax_type, discount, taxable_override=purchase.manual_taxable),
                    request.user,
                    taxable_before=taxable_before,
                    taxable_calculated=calculated_taxable(items, purchase.tax_type, discount),
                )

                purchase.save()

                save_own_expenses(purchase, form)

                record_payment(
                    purchase,
                    form.cleaned_data.get("amount_paid_now") or 0,
                    form.cleaned_data.get("payment_mode"),
                    company,
                )

                if scan_draft:
                    attach_scan(purchase, scan_draft)
                    purchase.save(update_fields=["bill_file", "entry_source", "irn"])

            if scan_draft:
                clear_draft(request)

            messages.success(
                request,
                _("Purchase %(ref)s saved · qty %(qty)s · ₹ %(total)s") % {
                    "ref": purchase.purchase_ref,
                    "qty": qty_str(purchase.total_bags),
                    "total": purchase.total_amount,
                },
            )

            if request.POST.get("save_and_new"):
                if supplier:
                    return redirect(f"{reverse('add_purchase')}?mill={supplier.id}")
                return redirect("add_purchase")

            if supplier:
                return redirect("mill_report_detail", mill_id=supplier.id)
            return redirect("purchase_detail", purchase_id=purchase.id)
    elif scan_draft:
        initial, lines = draft_initial(company, scan_draft)
        initial["purchase_date"] = initial["purchase_date"] or timezone.localdate()
        form = PurchaseForm(company=company, initial=initial)
        formset = PurchaseItemFormSet(initial=lines, form_kwargs={"company": company})
        formset.extra = max(len(lines), 1)
    else:
        initial = {"purchase_date": timezone.localdate()}
        if supplier:
            initial["mill"] = supplier.id
        form = PurchaseForm(company=company, initial=initial)
        if supplier:
            _lock_supplier(form, supplier)
        formset = PurchaseItemFormSet(form_kwargs={"company": company})

    return render(request, "core/purchase_form.html", {
        "form": form,
        "formset": formset,
        "mode": "add",
        "product_tax_json": product_tax_map(company),
        "scan": scan_draft,
        "supplier": supplier,
        "next_bill_numbers": next_bill_numbers(company),
    })



def _save_purchase_edit(request, company, purchase, form, formset, gst_before, taxable_before):
    """Save an edited bill: lines, charges, totals, GST audit, own expenses, payment."""
    formset.save()          # applies edits, additions and deletions
    items = list(purchase.purchaseitem_set.all())

    split_charges(purchase, form, items)

    apply_totals(
        purchase,
        items,
        tax_type=form.cleaned_data["tax_type"],
        discount=form.cleaned_data.get("discount_amount") or 0,
        freight=purchase.freight_charge,
        labour=purchase.labour_charge,
    )

    for item in items:
        item.save()

    discount = form.cleaned_data.get("discount_amount") or 0
    record_adjustment(
        purchase, gst_before,
        calculated_gst(items, purchase.tax_type, discount, taxable_override=purchase.manual_taxable),
        request.user,
        taxable_before=taxable_before,
        taxable_calculated=calculated_taxable(items, purchase.tax_type, discount),
    )

    if not purchase.invoice_no:
        if not purchase.purchase_ref:
            purchase.purchase_ref = next_purchase_ref(company, purchase.purchase_date)
        purchase.invoice_no = purchase.purchase_ref
    purchase.save()

    save_own_expenses(purchase, form)

    record_payment(
        purchase,
        form.cleaned_data.get("amount_paid_now") or 0,
        form.cleaned_data.get("payment_mode"),
        company,
    )


@login_required
@manager_required
def edit_purchase(request, purchase_id):
    company = company_of(request)
    purchase = tenant_object_or_404(Purchase, request, purchase_id)
    if purchase.is_cancelled:
        messages.error(request, _("Bill %(no)s is cancelled; it cannot be changed.") % {"no": purchase.invoice_no})
        return redirect("purchase_detail", purchase_id=purchase.id)

    if request.method == "POST":
        gst_before = saved_manual_values(purchase)
        taxable_before = saved_manual_taxable(purchase)
        form = PurchaseForm(request.POST, instance=purchase, company=company)
        formset = PurchaseItemFormSet(request.POST, instance=purchase, form_kwargs={"company": company})

        safe = False
        if form.is_valid() and formset.is_valid():
            from core.services.purchase_sync import check_sold_lines, resync_sale_costs

            with transaction.atomic():
                # Sales already made from this bill must stay possible: the
                # check locks the lines and refuses unsafe edits (the whole
                # save is then skipped and the form shown with the errors).
                safe = check_sold_lines(purchase, formset)
                if safe:
                    purchase = form.save(commit=False)
                    _save_purchase_edit(request, company, purchase, form, formset, gst_before, taxable_before)
                    revisions = resync_sale_costs(purchase, request.user)

        if safe:
            if revisions:
                sales = {r.sale_id for r in revisions}
                messages.info(request, _(
                    "Cost updated on %(n)s sale(s) made from this bill. Their prices are unchanged; profit now uses the new cost."
                ) % {"n": len(sales)})
            messages.success(request, _("Purchase %(ref)s updated.") % {
                "ref": purchase.purchase_ref or purchase.invoice_no,
            })
            return redirect("purchase_detail", purchase_id=purchase.id)
        if form.is_bound and not form.errors and any(f.errors for f in formset.forms):
            messages.error(request, _("Some lines of this bill are already sold - see the errors below."))
    else:
        from core.models import PurchaseExpense

        existing = {e.category: e for e in purchase.expenses.all()}
        other = existing.get(PurchaseExpense.OTHER)

        own_transport = getattr(existing.get(PurchaseExpense.TRANSPORT), "amount", None)
        own_labour = getattr(existing.get(PurchaseExpense.LABOUR), "amount", None)
        labour_paid = getattr(existing.get(PurchaseExpense.LABOUR), "is_paid", True)

        form = PurchaseForm(instance=purchase, company=company, initial={
            "transport_amount": purchase.freight_charge or own_transport,
            "transport_by_mill": bool(purchase.freight_charge),
            "labour_amount": purchase.labour_charge or own_labour,
            "labour_by_mill": bool(purchase.labour_charge),
            "hamali_paid_now": labour_paid,
            "expense_other": getattr(other, "amount", None),
            "expense_other_note": getattr(other, "notes", ""),
            "margin_percent": company.default_margin_percent,
        })
        formset = PurchaseItemFormSet(instance=purchase, form_kwargs={"company": company})

    return render(request, "core/purchase_form.html", {
        "form": form,
        "formset": formset,
        "purchase": purchase,
        "mode": "edit",
        "line_errors": [e for f in formset.forms for e in f.non_field_errors()],
        "product_tax_json": product_tax_map(company),
    })
