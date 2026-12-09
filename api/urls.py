"""
/api/v1/ - the mobile app API.

    POST auth/token/            {username, password} -> {access, refresh}
    POST auth/token/refresh/    {refresh} -> {access}
    GET  me/                    user, role, company, choices for dropdowns
    GET  dashboard/             this period's figures, dues, recent sales

    customers/  suppliers/  products/  units/  categories/   (CRUD; delete = deactivate)
    customers/<id>/statement/   suppliers/<id>/statement/
    products/stock/
    purchases/                  list, detail, create
    sales/                      list, detail, create
    sales/<id>/invoice-pdf/     sales/<id>/transport-invoice-pdf/
    sales/lots/?product=<id>
    purchases/?status=active|cancelled   sales/?status=active|cancelled
    POST sales/<id>/cancel/  purchases/<id>/cancel/   {reason}  (owner / manager)
    payments/                   list, create (money in: related_type=sale; out: purchase)
    PATCH payments/<id>/        {amount, payment_mode, payment_date, notes, sale|purchase, reason} (owner / manager)
    DELETE payments/<id>/       {reason} (owner / manager)
    payments/<id>/history/  payments/corrections/?customer=&supplier=&broker=&from=&to=
    reports/summary/  reports/receivables/  reports/payables/
    reports/stock/?from=&to=&category=&q=&hide_zero=1
    production/recipes/         production/batches/ (+ <id>/complete/, <id>/cancel/) - see production/api.py
    GET  pin/                   {has_pin, pin_lock_enabled, idle_lock_minutes}
    POST pin/set/               {pin[, current_pin | password]}
    POST pin/verify/            {pin} -> {ok} / 400 {attempts_left} / 403 after 5 wrong
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import views

router = DefaultRouter()
router.register("customers", views.CustomerViewSet, basename="customer")
router.register("suppliers", views.SupplierViewSet, basename="supplier")
router.register("products", views.ProductViewSet, basename="product")
router.register("units", views.UnitViewSet, basename="unit")
router.register("categories", views.CategoryViewSet, basename="category")
router.register("purchases", views.PurchaseViewSet, basename="purchase")
router.register("sales", views.SaleViewSet, basename="sale")
router.register("payments", views.PaymentViewSet, basename="payment")

# Production (read-only recipes; batches list / detail / create draft / complete / cancel).
from production import api as production_api  # noqa: E402

router.register("production/recipes", production_api.RecipeViewSet, basename="production-recipe")
router.register("production/batches", production_api.BatchViewSet, basename="production-batch")

app_name = "api"

class LoginThrottledTokenView(TokenObtainPairView):
    """Logging in from the app is limited per IP, like the web login."""

    throttle_classes = [AnonRateThrottle]


urlpatterns = [
    path("auth/token/", LoginThrottledTokenView.as_view(), name="token"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("me/", views.me, name="me"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("reports/summary/", views.summary_report, name="summary_report"),
    path("reports/receivables/", views.receivables_report, name="receivables_report"),
    path("reports/payables/", views.payables_report, name="payables_report"),
    path("reports/stock/", views.stock_report, name="stock_report"),
    path("pin/", views.pin_status, name="pin_status"),
    path("pin/set/", views.pin_set, name="pin_set"),
    path("pin/verify/", views.pin_verify, name="pin_verify"),
    path("", include(router.urls)),
]
