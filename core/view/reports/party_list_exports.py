"""
PDF / Excel of the Suppliers, Customers and Brokers lists, as currently filtered.

The list pages link here with their own query string, so the file always
holds exactly the rows (and balances) the screen shows. Any role that can
see a list can export it.
"""

from django.contrib.auth.decorators import login_required
from django.http import Http404

from core.services.party_list_export import broker_report, customer_report, export_response, supplier_report
from core.tenancy import company_of

FORMATS = ("pdf", "xlsx")


def _check(fmt):
    if fmt not in FORMATS:
        raise Http404("Unknown export format.")


@login_required
def supplier_list_export(request, fmt):
    from core.view.mill.mill_list import filtered_mills

    _check(fmt)
    company = company_of(request)
    mills, filters = filtered_mills(company, request.GET)
    return export_response(supplier_report(company, mills, filters), fmt)


@login_required
def customer_list_export(request, fmt):
    from core.view.customer.customer_view import filtered_customers

    _check(fmt)
    company = company_of(request)
    customers, filters = filtered_customers(company, request.GET)
    return export_response(customer_report(company, customers, filters), fmt)


@login_required
def broker_list_export(request, fmt):
    from core.view.broker.broker_views import filtered_brokers

    _check(fmt)
    company = company_of(request)
    brokers, filters = filtered_brokers(company, request.GET)
    return export_response(broker_report(company, brokers, filters), fmt)
