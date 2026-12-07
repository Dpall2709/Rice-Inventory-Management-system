"""
Paying the transporter for a sale's trip after the sale was entered.

The advance paid at loading stays on the sale (transport_paid_by_dealer);
later payments are TransportPayment rows. Together with the deduction cut
from the transporter they give the balance still payable to him
(sale_service.transport_account). They do not touch the customer's ledger:
what the party owes was settled on the sale itself.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext as _

from core.forms import TransportPaymentForm
from core.models import Sale, TransportPayment
from core.permissions import manager_required
from core.tenancy import tenant_object_or_404


@login_required
def add_transport_payment(request, sale_id):
    sale = tenant_object_or_404(Sale, request, sale_id)
    if request.method == "POST":
        form = TransportPaymentForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            TransportPayment.objects.create(
                sale=sale,
                amount=data["amount"],
                payment_mode=data["payment_mode"],
                payment_date=data["payment_date"],
                notes=data["notes"] or "",
            )
            messages.success(request, _("₹ %(amount)s paid to the transporter for invoice %(no)s.") % {
                "amount": data["amount"], "no": sale.invoice_no,
            })
        else:
            problems = "; ".join(str(e) for errors in form.errors.values() for e in errors)
            messages.error(request, _("Transport payment not saved: %(problems)s") % {"problems": problems})
    return redirect(f"{sale_url(sale)}#transport")


@login_required
@manager_required
def delete_transport_payment(request, sale_id, payment_id):
    sale = tenant_object_or_404(Sale, request, sale_id)
    payment = get_object_or_404(TransportPayment, id=payment_id, sale=sale)
    if request.method == "POST":
        amount = payment.amount
        payment.delete()
        messages.success(request, _("Transport payment of ₹ %(amount)s deleted.") % {"amount": amount})
    return redirect(f"{sale_url(sale)}#transport")


def sale_url(sale):
    from django.urls import reverse

    return reverse("sale_detail", args=[sale.id])
