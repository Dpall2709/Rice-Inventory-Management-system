from .dashboard import dashboard
from .auth.register_view import register_view
from .auth.login_view import login_view
from .auth.logout_view import logout_view
from .mill.mill_form import add_mill, edit_mill
from .mill.mill_list import mill_list
from .mill.delete_mill import delete_mill, restore_mill
from core.view.customer.customer_view import (
    customer_list,
    add_customer,
    edit_customer,
    delete_customer,
    customer_ledger,
)

from .purchase.purchase_form import add_purchase, edit_purchase
from .purchase.purchase_list import (
    add_purchase_expense,
    delete_purchase,
    delete_purchase_expense,
    purchase_detail,
    purchase_list,
)
from .purchase.payments import add_mill_payment, add_purchase_payment
from .purchase.hamali_charges import hamali_charges, mark_expense_paid
from .sale.transport_payments import add_transport_payment, delete_transport_payment
from .purchase.scan import discard_scan, purchase_bill_file, scan_add_supplier, scan_purchase_bill
from .sale.sale_views import (
    add_customer_payment,
    add_sale,
    add_sale_payment,
    delete_sale,
    edit_sale,
    sale_detail,
    sale_list,
    sale_print,
    settle_sale,
)
from .broker.broker_views import (
    add_broker,
    add_broker_payment,
    add_broker_receipt,
    broker_list,
    broker_report_detail,
    edit_broker,
    toggle_broker,
)
from .reports.trade_register import trade_register
from .reports.party_statements import broker_statement_export, customer_statement_export
from .product.product_views import (
    add_product,
    edit_product,
    product_list,
    toggle_category,
    toggle_unit,
    units_and_categories,
)
from .product.unit_views import (
    delete_unit,
    delete_unit_category,
    edit_unit,
    edit_unit_category,
    unit_category_detail,
    unit_converter,
)
from .quick.quick_create import quick_customer, quick_product, quick_supplier
from .reports.stock_report import stock_report_pdf, stock_report_view as stock_report
from .search.live_search import search_suggest
from .reports.party_list_exports import broker_list_export, customer_list_export, supplier_list_export
from .numbering import numbering_settings  # noqa: E402,F401
from .corrections import (  # noqa: E402,F401
    cancel_purchase,
    cancel_sale,
    delete_payment,
    edit_payment,
    edit_sale_advance,
    payment_corrections_log,
)
