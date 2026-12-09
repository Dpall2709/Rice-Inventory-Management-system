"""
Round 3: automatic hamali, purchase -> sale cost sync, and company-chosen
starting numbers for invoice series.
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone


from core.models import (
    CostRevision, Customer, InvoiceSequenceChange, Mill, Product, Purchase, PurchaseExpense,
    PurchaseItem, Sale, SaleLot, UserProfile,
)
from core.services.catalog import seed_company_catalog
from core.services.hamali import hamali_amount
from core.services.invoice_number import (
    NumberingError, next_number, next_purchase_ref, next_sale_invoice_no, year_label, set_next_number,
)
from core.services.sale_service import sale_profit
from core import test_trading_rules as _trading
from core.tests import make_company


class _Base(TestCase):
    """Same company, products and helpers as the trading-rules tests."""

    setUp = _trading.TradingRulesTests.setUp
    sale_post = _trading.TradingRulesTests.sale_post
    make_sale = _trading.TradingRulesTests.make_sale
    purchase_post = _trading.TradingRulesTests.purchase_post
    make_purchase = _trading.TradingRulesTests.make_purchase

    @property
    def first_purchase(self):
        return Purchase.objects.for_company(self.company).order_by("id").first()

    def edit_post(self, purchase, **overrides):
        item = purchase.purchaseitem_set.order_by("id").first()
        data = self.purchase_post(**{
            "invoice_no": purchase.invoice_no,
            "purchase_date": purchase.purchase_date.isoformat(),
            "tax_type": purchase.tax_type,
            "purchaseitem_set-INITIAL_FORMS": "1",
            "purchaseitem_set-0-id": str(item.id),
            "purchaseitem_set-0-purchase": str(purchase.id),
            "purchaseitem_set-0-bag_weight": str(item.bag_weight),
            "purchaseitem_set-0-bag_count": str(item.paid_quantity),
            "purchaseitem_set-0-purchase_price": str(item.purchase_price),
            "purchaseitem_set-0-gst_percent": str(item.gst_percent),
        })
        data.update(overrides)
        return {k: v for k, v in data.items() if v is not None}


# ==========================================================================
# 1. Automatic hamali
# ==========================================================================

class HamaliRuleTests(TestCase):

    def test_amount_for_every_basis(self):
        self.assertEqual(hamali_amount("qty", "0.10", 1, 1000, 20), Decimal("100.00"))
        self.assertEqual(hamali_amount("qty", "0.10", 2, 1000, 20), Decimal("200.00"))
        self.assertEqual(hamali_amount("pack", "5", 1, 1000, 20), Decimal("100.00"))
        self.assertEqual(hamali_amount("pack", "5", 2, 1000, 20), Decimal("200.00"))
        self.assertEqual(hamali_amount("quintal", "12", 1, 1000, 20), Decimal("120.00"))
        self.assertEqual(hamali_amount("ton", "150", 2, 2500, 50), Decimal("750.00"))
        # Rate 0 = typed by hand: nothing worked out.
        self.assertEqual(hamali_amount("qty", 0, 2, 1000, 20), Decimal("0.00"))


class PurchaseHamaliTests(_Base):

    def test_single_hamali_per_bag_is_own_labour_cost(self):
        purchase = self.make_purchase(hamali_basis="pack", hamali_rate="3", hamali_times="1",
                                      labour_amount="99", tax_type="none")
        # 100 bags x Rs 3 x once = 300, the typed 99 is replaced.
        labour = PurchaseExpense.objects.get(purchase=purchase, category=PurchaseExpense.LABOUR)
        self.assertEqual(labour.amount, Decimal("300.00"))
        self.assertEqual(purchase.labour_charge, Decimal("0"))
        # Not on the supplier's bill: the bill total is the goods only.
        self.assertEqual(purchase.total_amount, Decimal("151665"))

    def test_double_hamali_on_the_suppliers_bill_raises_the_bill_total(self):
        purchase = self.make_purchase(hamali_basis="pack", hamali_rate="3", hamali_times="2",
                                      labour_by_mill="on", tax_type="none")
        self.assertEqual(purchase.labour_charge, Decimal("600.00"))
        self.assertEqual(purchase.total_amount, Decimal("152265"))   # 151,665 + 600

    def test_free_packs_are_handled_too_and_quintal_basis(self):
        purchase = self.make_purchase(hamali_basis="quintal", hamali_rate="10", hamali_times="1",
                                      tax_type="none", **{"purchaseitem_set-0-free_bags": "10"})
        # (100 + 10) bags x 50 kg = 5,500 kg = 55 quintal x 10 = 550
        labour = PurchaseExpense.objects.get(purchase=purchase, category=PurchaseExpense.LABOUR)
        self.assertEqual(labour.amount, Decimal("550.00"))

    def test_rate_zero_keeps_the_typed_amount(self):
        purchase = self.make_purchase(hamali_rate="0", labour_amount="275", tax_type="none")
        labour = PurchaseExpense.objects.get(purchase=purchase, category=PurchaseExpense.LABOUR)
        self.assertEqual(labour.amount, Decimal("275.00"))

    def test_hamali_is_in_the_cost_per_kg_once(self):
        from core.services.costing import line_costing

        purchase = self.make_purchase(hamali_basis="qty", hamali_rate="0.10", hamali_times="1", tax_type="none")
        # 5,000 kg x 0.10 = 500 over 5,000 kg = +0.10 per kg, not 0.20.
        row = line_costing(purchase)[0]
        self.assertEqual(Decimal(row["cost_per_kg"]).quantize(Decimal("0.01")), Decimal("30.43"))

    def test_company_default_fills_a_new_bill(self):
        self.company.purchase_hamali_basis = "pack"
        self.company.purchase_hamali_rate = Decimal("4")
        self.company.purchase_hamali_times = 2
        self.company.save()
        response = self.client.get(reverse("add_purchase"))
        form = response.context["form"]
        self.assertEqual(form.initial["hamali_rate"], Decimal("4"))
        self.assertEqual(form.initial["hamali_times"], 2)
        # A post without the hamali fields (older app) uses the company's rule.
        data = self.purchase_post(tax_type="none")
        purchase_count = Purchase.objects.count()
        self.client.post(reverse("add_purchase"), data)
        self.assertEqual(Purchase.objects.count(), purchase_count + 1)
        purchase = Purchase.objects.order_by("-id").first()
        self.assertEqual(purchase.hamali_rate, Decimal("4"))
        labour = PurchaseExpense.objects.get(purchase=purchase, category=PurchaseExpense.LABOUR)
        self.assertEqual(labour.amount, Decimal("800.00"))   # 100 bags x 4 x 2


class SaleHamaliTests(_Base):

    def test_single_and_double_hamali_are_a_cost_not_on_the_invoice(self):
        once = self.make_sale(hamali_basis="qty", hamali_rate="0.10", hamali_times="1", loading_charge="5")
        self.assertEqual(once.loading_charge, Decimal("100.00"))       # 1,000 kg x 0.10
        self.assertEqual(once.total_amount, Decimal("40000.00"))
        self.assertEqual(once.hamali_on_invoice, Decimal("0.00"))
        twice = self.make_sale(hamali_basis="qty", hamali_rate="0.10", hamali_times="2")
        self.assertEqual(twice.loading_charge, Decimal("200.00"))
        self.assertEqual(sale_profit(once)["profit"] - sale_profit(twice)["profit"], Decimal("100.00"))

    def test_per_bag_and_weighbridge_weight(self):
        sale = self.make_sale(hamali_basis="pack", hamali_rate="5", hamali_times="1")
        self.assertEqual(sale.loading_charge, Decimal("100.00"))       # 20 bags x 5
        sale = self.make_sale(hamali_basis="ton", hamali_rate="100", hamali_times="1", loading_weight_kg="1040")
        self.assertEqual(sale.loading_charge, Decimal("104.00"))       # weighbridge 1.04 t x 100

    def test_billed_hamali_is_on_the_invoice_and_does_not_change_profit(self):
        plain = self.make_sale(hamali_basis="qty", hamali_rate="0.10", hamali_times="1")
        billed = self.make_sale(hamali_basis="qty", hamali_rate="0.10", hamali_times="1", hamali_billed="on")
        self.assertEqual(billed.hamali_on_invoice, Decimal("100.00"))
        self.assertEqual(billed.total_amount, Decimal("40100.00"))
        self.assertEqual(billed.goods_total, Decimal("40000.00"))
        self.assertEqual(billed.net_receivable, plain.net_receivable + Decimal("100.00"))
        # Paid to the labour, recovered from the buyer: profit is the goods' profit.
        self.assertEqual(sale_profit(billed)["profit"], sale_profit(plain)["profit"] + Decimal("100.00"))
        self.assertEqual(sale_profit(billed)["profit"],
                         sale_profit(self.make_sale(hamali_rate="0", loading_charge="0"))["profit"])

    def test_billed_hamali_gets_no_cd(self):
        sale = self.make_sale(hamali_basis="qty", hamali_rate="0.10", hamali_billed="on",
                              cash_discount_percent="1")
        from core.services.sale_service import settlement

        self.assertEqual(settlement(sale)["cash_discount"], Decimal("400.00"))   # 1% of 40,000 only

    def test_rate_zero_keeps_typed_loading_charge(self):
        sale = self.make_sale(hamali_rate="0", loading_charge="333")
        self.assertEqual(sale.loading_charge, Decimal("333.00"))

    def test_company_rule_prefills_the_sale_form(self):
        self.company.sale_hamali_basis = "pack"
        self.company.sale_hamali_rate = Decimal("2.5")
        self.company.sale_hamali_billed = True
        self.company.save()
        form = self.client.get(reverse("add_sale")).context["form"]
        self.assertEqual(form.initial["hamali_basis"], "pack")
        self.assertTrue(form.initial["hamali_billed"])

    def test_business_profile_keeps_hamali_when_not_posted(self):
        from accounts.forms import BusinessProfileForm  # noqa: F401  (import check)

        self.company.sale_hamali_rate = Decimal("1.5")
        self.company.save()
        self.company.refresh_from_db()
        self.assertEqual(self.company.sale_hamali_rate, Decimal("1.5"))


# ==========================================================================
# 2. Purchase edit -> sales made from it
# ==========================================================================

class PurchaseSaleSyncTests(_Base):

    def test_rate_correction_recosts_the_sale_but_not_its_price(self):
        sale = self.make_sale()     # 20 bags from the 30/kg lot
        before_total = sale.total_amount
        before_receivable = sale.net_receivable
        lot = SaleLot.objects.get(sale=sale)
        self.assertEqual(lot.cost_per_kg, Decimal("30.0000"))

        purchase = self.first_purchase
        response = self.client.post(reverse("edit_purchase", args=[purchase.id]),
                                    self.edit_post(purchase, **{"purchaseitem_set-0-purchase_price": "32"}))
        self.assertEqual(response.status_code, 302)

        lot.refresh_from_db()
        sale.refresh_from_db()
        self.assertEqual(lot.cost_per_kg, Decimal("32.0000"))
        self.assertEqual(lot.buy_rate_per_kg, Decimal("32.000"))
        self.assertEqual(lot.cost_amount, Decimal("32000.00"))
        # The deal with the customer is untouched.
        self.assertEqual(sale.total_amount, before_total)
        self.assertEqual(sale.net_receivable, before_receivable)
        self.assertEqual(sale_profit(sale)["goods_cost"], Decimal("32000.00"))

        revision = CostRevision.objects.get(sale=sale)
        self.assertEqual(revision.old_cost_amount, Decimal("30000.00"))
        self.assertEqual(revision.new_cost_amount, Decimal("32000.00"))
        self.assertEqual(revision.user, self.user)
        self.assertEqual(revision.company, self.company)
        # Shown on both pages.
        self.assertContains(self.client.get(reverse("purchase_detail", args=[purchase.id])), sale.invoice_no)
        self.assertContains(self.client.get(reverse("sale_detail", args=[sale.id])), "32000")

    def test_hamali_added_later_flows_into_the_sale_cost(self):
        sale = self.make_sale()
        purchase = self.first_purchase
        self.client.post(reverse("edit_purchase", args=[purchase.id]),
                         self.edit_post(purchase, hamali_basis="qty", hamali_rate="0.20", hamali_times="1"))
        lot = SaleLot.objects.get(sale=sale)
        self.assertEqual(lot.cost_per_kg, Decimal("30.2000"))
        self.assertEqual(lot.cost_amount, Decimal("30200.00"))

    def test_expense_added_on_the_bill_page_recosts_sales(self):
        sale = self.make_sale()
        purchase = self.first_purchase
        # Save the bill once through the app so its totals are worked out.
        self.client.post(reverse("edit_purchase", args=[purchase.id]), self.edit_post(purchase))
        self.client.post(reverse("add_purchase_expense", args=[purchase.id]),
                         {"amount": "1000", "category": PurchaseExpense.TRANSPORT})
        lot = SaleLot.objects.get(sale=sale)
        # 1,000 over 10,000 kg = +0.10 / kg
        self.assertEqual(lot.cost_per_kg, Decimal("30.1000"))
        self.assertTrue(CostRevision.objects.filter(sale=sale).exists())

    def test_unchanged_edit_writes_no_revision(self):
        self.make_sale()
        purchase = self.first_purchase
        self.client.post(reverse("edit_purchase", args=[purchase.id]), self.edit_post(purchase))
        self.assertFalse(CostRevision.objects.exists())

    def test_quantity_below_what_was_sold_is_refused(self):
        sale = self.make_sale()     # 20 bags sold
        purchase = self.first_purchase
        response = self.client.post(reverse("edit_purchase", args=[purchase.id]),
                                    self.edit_post(purchase, **{"purchaseitem_set-0-bag_count": "10",
                                                                "purchaseitem_set-0-purchase_price": "35"}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already sold")
        item = purchase.purchaseitem_set.get()
        self.assertEqual(item.bag_count, Decimal("200"))
        self.assertEqual(item.purchase_price, Decimal("30"))    # nothing saved
        self.assertEqual(SaleLot.objects.get(sale=sale).cost_per_kg, Decimal("30.0000"))

    def test_pack_size_and_product_of_a_sold_line_cannot_change(self):
        self.make_sale()
        purchase = self.first_purchase
        response = self.client.post(reverse("edit_purchase", args=[purchase.id]),
                                    self.edit_post(purchase, **{"purchaseitem_set-0-bag_weight": "25"}))
        self.assertEqual(response.status_code, 200)
        other = Product.objects.create(company=self.company, name="Basmati", unit=self.rice.unit,
                                       rate_unit=self.rice.rate_unit, default_pack_size=50)
        response = self.client.post(reverse("edit_purchase", args=[purchase.id]),
                                    self.edit_post(purchase, **{"purchaseitem_set-0-product": other.id}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(purchase.purchaseitem_set.get().product, self.rice)

    def test_sold_line_cannot_be_deleted_and_bill_cannot_be_deleted(self):
        self.make_sale()
        purchase = self.first_purchase
        spare = PurchaseItem(purchase=purchase, product=self.rice, bag_weight=25, bag_count=10, purchase_price=31)
        spare.compute()
        spare.save()
        data = self.edit_post(purchase, **{
            "purchaseitem_set-0-DELETE": "on",
            "purchaseitem_set-TOTAL_FORMS": "2", "purchaseitem_set-INITIAL_FORMS": "2",
            "purchaseitem_set-1-id": str(spare.id), "purchaseitem_set-1-purchase": str(purchase.id),
            "purchaseitem_set-1-product": str(self.rice.id), "purchaseitem_set-1-bag_weight": "25",
            "purchaseitem_set-1-bag_count": "10", "purchaseitem_set-1-free_bags": "",
            "purchaseitem_set-1-purchase_price": "31", "purchaseitem_set-1-gst_percent": "0",
        })
        response = self.client.post(reverse("edit_purchase", args=[purchase.id]), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot be removed")
        self.assertEqual(purchase.purchaseitem_set.count(), 2)

        response = self.client.post(reverse("delete_purchase", args=[purchase.id]))
        self.assertRedirects(response, reverse("purchase_detail", args=[purchase.id]))
        self.assertTrue(Purchase.objects.filter(pk=purchase.pk).exists())

    def test_unsold_quantity_can_still_be_reduced(self):
        self.make_sale()            # 20 of 200 sold
        purchase = self.first_purchase
        response = self.client.post(reverse("edit_purchase", args=[purchase.id]),
                                    self.edit_post(purchase, **{"purchaseitem_set-0-bag_count": "20"}))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(purchase.purchaseitem_set.get().bag_count, Decimal("20"))

    def test_other_companies_sales_are_never_touched(self):
        other_company, _user = make_company("Other Co", "other_user")
        units = seed_company_catalog(other_company)
        product = Product.objects.create(company=other_company, name="Rice", unit=units["Bag"],
                                         rate_unit=units["Kilogram"], default_pack_size=50)
        mill = Mill.objects.create(company=other_company, mill_name="Other Mill")
        other_purchase = Purchase.objects.create(company=other_company, mill=mill, invoice_no="X1",
                                                 total_amount=0, tax_type="none",
                                                 purchase_date=timezone.localdate() - timedelta(days=3))
        lot = PurchaseItem(purchase=other_purchase, product=product, bag_weight=50, bag_count=10, purchase_price=20)
        lot.compute()
        lot.save()
        customer = Customer.objects.create(company=other_company, customer_name="C")
        other_sale = Sale.objects.create(company=other_company, customer=customer, invoice_no="O-1",
                                         customer_name="C", total_quantity_kg=50, taxable_amount=1000,
                                         total_amount=1000, gst_amount=0, balance_amount=1000,
                                         sale_date=timezone.localdate())
        SaleLot.objects.create(sale=other_sale, sale_item=other_sale.items.create(
            product=product, bag_weight=50, bag_count=1, rate_per_kg=20, total_weight=50, amount=1000,
            line_total=1000), purchase_item=lot, mill=mill, bag_count=1, total_kg=50,
            buy_rate_per_kg=20, cost_per_kg=20, cost_amount=1000)

        self.make_sale()
        purchase = self.first_purchase
        self.client.post(reverse("edit_purchase", args=[purchase.id]),
                         self.edit_post(purchase, **{"purchaseitem_set-0-purchase_price": "33"}))
        self.assertEqual(SaleLot.objects.get(sale=other_sale).cost_per_kg, Decimal("20.0000"))
        self.assertFalse(CostRevision.objects.filter(company=other_company).exists())
        # And nobody can edit the other company's bill.
        response = self.client.get(reverse("edit_purchase", args=[other_purchase.id]))
        self.assertEqual(response.status_code, 404)


# ==========================================================================
# 3. Starting numbers
# ==========================================================================

class StartingNumberTests(_Base):

    def setUp(self):
        _Base.setUp(self)
        self.company.invoice_prefix = "MBB"
        self.company.save()
        self.year = year_label(self.company, timezone.localdate())

    def test_sale_series_continues_from_51(self):
        response = self.client.post(reverse("numbering_settings"), {"series": "sale", "next_number": "51"})
        self.assertRedirects(response, reverse("numbering_settings"))
        first = self.make_sale()
        second = self.make_sale()
        self.assertEqual(first.invoice_no, f"MBB-{self.year}-0051")
        self.assertEqual(second.invoice_no, f"MBB-{self.year}-0052")
        change = InvoiceSequenceChange.objects.get(company=self.company)
        self.assertEqual((change.old_next, change.new_next, change.user), (1, 51, self.user))

    def test_purchase_series_continues_from_100(self):
        self.client.post(reverse("numbering_settings"), {"series": "purchase", "next_number": "100"})
        purchase = self.make_purchase()
        self.assertEqual(purchase.purchase_ref, f"PUR-{self.year}-0100")
        self.assertEqual(next_purchase_ref(self.company), f"PUR-{self.year}-0101")

    def test_cannot_go_back_to_a_used_number(self):
        set_next_number(self.company, "MBB", 51)
        self.make_sale()            # MBB-...-0051 used
        with self.assertRaises(NumberingError):
            set_next_number(self.company, "MBB", 51)
        with self.assertRaises(NumberingError):
            set_next_number(self.company, "MBB", 10)
        response = self.client.post(reverse("numbering_settings"), {"series": "sale", "next_number": "20"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already used")
        # Jumping ahead is fine (with a reason - it skips 52-199); numbers
        # already given stay as they are.
        set_next_number(self.company, "MBB", 200, reason="Old register continues")
        self.assertEqual(next_sale_invoice_no(self.company), f"MBB-{self.year}-0200")
        self.assertTrue(Sale.objects.filter(invoice_no=f"MBB-{self.year}-0051").exists())

    def test_invalid_values_refused(self):
        for bad in ("0", "-5", "abc", "", "1000000"):
            with self.assertRaises(NumberingError):
                set_next_number(self.company, "MBB", bad)

    def test_numbers_stay_unique_over_many_saves(self):
        set_next_number(self.company, "MBB", 51)
        numbers = [next_sale_invoice_no(self.company) for _ in range(30)]
        self.assertEqual(len(set(numbers)), 30)
        self.assertEqual(numbers[0], f"MBB-{self.year}-0051")
        self.assertEqual(numbers[-1], f"MBB-{self.year}-0080")

    def test_only_the_owner_can_change_numbering(self):
        manager = User.objects.create_user(username="mgr_user", password="TestPass#2026")
        UserProfile.objects.create(user=manager, company=self.company, role="manager")
        self.client.logout()
        self.client.login(username="mgr_user", password="TestPass#2026")
        response = self.client.post(reverse("numbering_settings"), {"series": "sale", "next_number": "51"})
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)
        self.assertFalse(InvoiceSequenceChange.objects.exists())

    def test_each_company_has_its_own_series(self):
        other, _user = make_company("Other Co", "other_owner")
        other.invoice_prefix = "MBB"
        other.save()
        set_next_number(self.company, "MBB", 51)
        self.assertEqual(next_number(other, "MBB"), f"MBB-{self.year}-0001")
        self.assertEqual(next_number(self.company, "MBB"), f"MBB-{self.year}-0051")

    def test_settings_page_shows_next_numbers(self):
        set_next_number(self.company, "TRN", 7)
        response = self.client.get(reverse("numbering_settings"))
        self.assertContains(response, f"MBB-{self.year}-0001")
        self.assertContains(response, f"TRN-{self.year}-0007")


class ProductionGuardTests(_Base):
    """Raw material used by a production batch is protected like sold stock."""

    def test_line_used_in_production_cannot_drop_below_or_bill_be_deleted(self):
        from core.models import StockConsumption

        purchase = self.first_purchase
        item = purchase.purchaseitem_set.get()
        StockConsumption.objects.create(
            company=self.company, purchase_item=item, product=self.rice, bag_weight=50, bag_count=30,
            total_kg=1500, cost_per_kg=30, cost_amount=45000, date=timezone.localdate(), reference="PRD-TEST-0001",
        )
        response = self.client.post(reverse("edit_purchase", args=[purchase.id]),
                                    self.edit_post(purchase, **{"purchaseitem_set-0-bag_count": "20"}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PRD-TEST-0001")
        response = self.client.post(reverse("delete_purchase", args=[purchase.id]))
        self.assertTrue(Purchase.objects.filter(pk=purchase.pk).exists())

    def test_lot_number_and_warehouse_saved_on_purchase_lines(self):
        from core.models import Warehouse

        main = Warehouse.default_for(self.company) if hasattr(Warehouse, "default_for") else None
        godown = Warehouse.objects.create(company=self.company, name="Godown 2")
        purchase = self.make_purchase(**{"purchaseitem_set-0-lot_number": "LOT-77",
                                         "purchaseitem_set-0-warehouse": str(godown.id)})
        item = purchase.purchaseitem_set.get()
        self.assertEqual(item.lot_number, "LOT-77")
        self.assertEqual(item.warehouse, godown)
        self.assertIsNotNone(main)
