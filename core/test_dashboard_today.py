"""The "Today" strip on the dashboard."""

from datetime import timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from core.models import PurchaseExpense, Sale
from core.services.dashboard_today import today_board
from core.test_hamali_sync_numbering import _Base
from core.tests import make_company


class TodayBoardTests(_Base):

    def setUp(self):
        _Base.setUp(self)
        self.today = timezone.localdate()
        self.purchase = self.make_purchase()
        self.sale = self.make_sale()

    def test_bills_and_amounts_today(self):
        board = today_board(self.company, self.today)
        self.assertEqual(board["purchase_count"], 1)
        self.assertEqual(board["purchase_amount"], self.purchase.total_amount)
        self.assertEqual(board["sale_count"], 1)
        self.assertEqual(board["sale_amount"], self.sale.total_amount)

        yesterday = today_board(self.company, self.today - timedelta(days=1))
        self.assertEqual((yesterday["purchase_count"], yesterday["sale_count"]), (0, 0))

    def test_pending_stock_and_trucks_unloaded(self):
        board = today_board(self.company, self.today)
        self.assertFalse(board["stock_cleared"])
        self.assertEqual(board["pending_trucks"], 1)
        self.assertEqual(board["trucks_at_buyer"], 0)
        self.assertEqual(board["trucks_at_godown"], 1)

        Sale.objects.filter(pk=self.sale.pk).update(unload_date=self.today)
        board = today_board(self.company, self.today)
        self.assertTrue(board["stock_cleared"])
        self.assertEqual(board["trucks_at_buyer"], 1)
        self.assertEqual(board["trucks_unloaded"], 2)

    def test_unloading_charges_paid_today_and_pending(self):
        PurchaseExpense.objects.create(purchase=self.purchase, category=PurchaseExpense.UNLOADING,
                                       amount=Decimal("1000"), is_paid=True, paid_date=self.today)
        PurchaseExpense.objects.create(purchase=self.purchase, category=PurchaseExpense.LABOUR,
                                       amount=Decimal("400"), is_paid=False)
        PurchaseExpense.objects.create(purchase=self.purchase, category=PurchaseExpense.TRANSPORT,
                                       amount=Decimal("5000"), is_paid=False)      # not hamali
        PurchaseExpense.objects.create(purchase=self.purchase, category=PurchaseExpense.UNLOADING,
                                       amount=Decimal("250"), is_paid=True,
                                       paid_date=self.today - timedelta(days=3))  # paid earlier
        board = today_board(self.company, self.today)
        self.assertEqual(board["hamali_paid_today"], Decimal("1000.00"))
        self.assertEqual(board["hamali_pending"], Decimal("400.00"))
        self.assertEqual(board["hamali_pending_count"], 1)

    def test_cancelled_bills_left_out(self):
        Sale.objects.filter(pk=self.sale.pk).update(status="cancelled")
        board = today_board(self.company, self.today)
        self.assertEqual(board["sale_count"], 0)
        self.assertTrue(board["stock_cleared"])

    def test_other_company_sees_nothing(self):
        other, _owner = make_company("Other Mill", "othermill")
        board = today_board(other, self.today)
        self.assertEqual((board["purchase_count"], board["sale_count"], board["pending_trucks"]), (0, 0, 0))

    def test_dashboard_shows_the_strip(self):
        page = self.client.get(reverse("dashboard"))
        self.assertEqual(page.status_code, 200)
        for text in ("Purchase bills today", "Sales bills today", "Trucks unloaded today", "Pending stock",
                     "Unloading charges paid today", "Unloading charges pending",
                     "Outstanding from customers", "Outstanding to suppliers"):
            self.assertContains(page, text)
        board = page.context["today_board"]
        self.assertEqual(board["customers_owe"], page.context["balances"]["customers_owe"])
        self.assertEqual(board["you_owe_suppliers"], page.context["balances"]["you_owe_mills"])
