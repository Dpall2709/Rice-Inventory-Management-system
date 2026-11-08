"""
Rice trading rules, second round: clean customer invoice, advance freight,
CD and brokerage options, optional round-off, editable taxable amount on
purchases, supplier schemes (free quantity, scheme discount, bonus), and the
yearly PUR- / SAL- numbering.
"""

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Broker, Customer, Mill, Product, Purchase, PurchaseItem, Sale, TaxAdjustment
from core.services.catalog import seed_company_catalog
from core.services.costing import line_costing
from core.services.sale_service import product_stock, sale_profit, settlement
from core.tests import make_company


class TradingRulesTests(TestCase):

    def setUp(self):
        self.company, self.user = make_company("Annapurna Traders", "anna_user")
        self.client.login(username="anna_user", password="TestPass#2026")
        units = seed_company_catalog(self.company)
        self.rice = Product.objects.create(
            company=self.company, name="Sona Masoori", unit=units["Bag"], rate_unit=units["Kilogram"],
            default_pack_size=50, gst_percent=5, hsn_code="1006",
        )
        self.supplier = Mill.objects.create(company=self.company, mill_name="Shree Mill", mobile="9876543210")
        self.customer = Customer.objects.create(company=self.company, customer_name="Patel Wholesale")
        self.broker = Broker.objects.create(company=self.company, broker_name="Ramesh Broker",
                                            commission_type=Broker.PER_TON, commission_rate=100)
        purchase = Purchase.objects.create(
            company=self.company, mill=self.supplier, invoice_no="SM-1", total_amount=0, tax_type="none",
            purchase_date=timezone.localdate() - timedelta(days=5),
        )
        item = PurchaseItem(purchase=purchase, product=self.rice, bag_weight=50, bag_count=200, purchase_price=30)
        item.compute()
        item.save()

    # ------------------------------------------------------------------ helpers

    def sale_post(self, **overrides):
        data = {
            "customer": self.customer.id, "sale_date": timezone.localdate().isoformat(), "due_date": "",
            "tax_type": "none", "broker": "", "broker_commission_type": "", "broker_commission_rate": "",
            "broker_paid_by": "us", "vehicle_number": "BR01AB1234", "driver_name": "", "driver_mobile": "",
            "transporter_name": "", "freight_borne_by": "us", "freight_amount": "",
            "freight_customer_share": "", "transport_rate_per_ton": "", "transport_paid_by_dealer": "",
            "transport_paid_by_customer": "", "loading_charge": "0", "cash_discount_type": "percent",
            "cash_discount_percent": "0", "round_off_enabled": "on", "round_off_shown": "1",
            "freight_advance_recover": "on",
            "advance_received": "", "advance_mode": "", "notes": "",
            "manual_cgst": "", "manual_sgst": "", "manual_igst": "", "gst_adjust_reason": "",
            "items-TOTAL_FORMS": "1", "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "0", "items-MAX_NUM_FORMS": "1000",
            # 20 bags x 50 kg = 1000 kg = 1 ton x 40 = 40,000
            "items-0-product": self.rice.id, "items-0-bag_weight": "50", "items-0-bag_count": "20",
            "items-0-rate_per_kg": "40", "items-0-gst_percent": "0", "items-0-purchase_item": "",
        }
        data.update(overrides)
        return data

    def make_sale(self, **overrides):
        data = self.sale_post(**overrides)
        data = {k: v for k, v in data.items() if v is not None}
        response = self.client.post(reverse("add_sale"), data)
        if response.status_code != 302:
            self.fail(f"sale not saved: {response.context['form'].errors} {response.context.get('stock_errors')}")
        return Sale.objects.for_company(self.company).order_by("-id").first()

    def purchase_post(self, **overrides):
        data = {
            "mill": self.supplier.id, "invoice_no": "", "purchase_date": timezone.localdate().isoformat(),
            "tax_type": "cgst_sgst", "discount_amount": "0", "transport_amount": "", "labour_amount": "",
            "expense_other": "", "expense_other_note": "", "notes": "", "amount_paid_now": "", "payment_mode": "",
            "manual_taxable": "", "manual_cgst": "", "manual_sgst": "", "manual_igst": "", "gst_adjust_reason": "",
            "round_off_enabled": "on", "round_off_shown": "1",
            "scheme_note": "", "scheme_discount": "", "bonus_value": "",
            "purchaseitem_set-TOTAL_FORMS": "1", "purchaseitem_set-INITIAL_FORMS": "0",
            "purchaseitem_set-MIN_NUM_FORMS": "0", "purchaseitem_set-MAX_NUM_FORMS": "1000",
            # 100 bags x 50 kg x 30.333 = 151,665.00 + 5% GST
            "purchaseitem_set-0-product": self.rice.id, "purchaseitem_set-0-bag_weight": "50",
            "purchaseitem_set-0-bag_count": "100", "purchaseitem_set-0-free_bags": "",
            "purchaseitem_set-0-purchase_price": "30.333", "purchaseitem_set-0-gst_percent": "5",
        }
        data.update(overrides)
        return {k: v for k, v in data.items() if v is not None}

    def make_purchase(self, **overrides):
        response = self.client.post(reverse("add_purchase"), self.purchase_post(**overrides))
        if response.status_code != 302:
            self.fail(f"purchase not saved: {response.context['form'].errors} {response.context['formset'].errors}")
        return Purchase.objects.for_company(self.company).order_by("-id").first()

    # ------------------------------------------------------------------ 1. invoice

    def test_invoice_shows_broker_name_but_no_cd_brokerage_or_freight_settlement(self):
        sale = self.make_sale(broker=self.broker.id, collect_from="broker", broker_commission_type="per_ton",
                              broker_commission_rate="100", cash_discount_percent="1.5",
                              freight_borne_by="advance", freight_amount="5000", transport_paid_by_dealer="2000")
        from core.function import sale_invoice_pdf as pdf

        printed = []
        real_p = pdf._p

        def recording(text, style):
            printed.append(str(text))
            return real_p(text, style)

        with mock.patch.object(pdf, "_p", side_effect=recording):
            data = pdf.build_invoice_pdf(self.company, sale)
        self.assertTrue(data.startswith(b"%PDF"))
        text = " | ".join(printed)
        self.assertIn("Ramesh Broker", text)
        for hidden in ("discount", "Brokerage", "brokerage", "commission", "transporter", "Freight", "advance",
                       "Balance Due", "Received"):
            self.assertNotIn(hidden, text, hidden)
        # Inside the app the net amount after CD, brokerage and freight is kept.
        figures = settlement(sale)
        self.assertEqual(figures["cash_discount"], Decimal("600.00"))   # 1.5% of 40,000
        self.assertEqual(figures["commission"], Decimal("100.00"))       # Rs 100 / ton x 1 ton
        self.assertEqual(sale.net_receivable, figures["net_receivable"])

    # ------------------------------------------------------------------ 2. freight

    def test_for_freight_is_a_cost_and_a_transport_slip_can_be_printed(self):
        sale = self.make_sale(freight_borne_by="us", freight_amount="4000", transport_paid_by_dealer="4000")
        self.assertEqual(sale.total_amount, Decimal("40000.00"))
        self.assertEqual(sale_profit(sale)["freight_cost"], Decimal("4000.00"))
        response = self.client.get(reverse("sale_transport_invoice_pdf", args=[sale.id]))
        self.assertEqual(response["Content-Type"], "application/pdf")
        sale.refresh_from_db()
        self.assertTrue(sale.transport_invoice_no.startswith("TRN-"))

    def test_advance_paid_by_seller_balance_by_buyer(self):
        # Freight 5,000: we pay 2,000 advance, the buyer should pay the driver 3,000.
        sale = self.make_sale(freight_borne_by="advance", freight_amount="5000",
                              transport_paid_by_dealer="2000", transport_paid_by_customer="3000")
        f = settlement(sale)
        self.assertEqual(f["freight_total"], Decimal("5000.00"))
        self.assertEqual(f["freight_paid_by_us"], Decimal("2000.00"))
        self.assertEqual(f["freight_payable_by_buyer"], Decimal("3000.00"))
        self.assertEqual(f["freight_outstanding"], Decimal("0.00"))
        # Freight is all the buyer's: our advance is added to what they owe, no cost to us.
        self.assertEqual(sale.total_amount, Decimal("40000.00"))
        self.assertEqual(sale.net_receivable, Decimal("42000.00"))
        self.assertEqual(f["freight_cost"], Decimal("0.00"))

    def test_advance_outstanding_freight_when_buyer_pays_less(self):
        sale = self.make_sale(freight_borne_by="advance", freight_amount="5000",
                              transport_paid_by_dealer="2000", transport_paid_by_customer="1000")
        f = settlement(sale)
        self.assertEqual(f["freight_outstanding"], Decimal("2000.00"))
        # Owed: goods + our advance + the 2,000 the buyer did not pay the driver.
        self.assertEqual(sale.net_receivable, Decimal("44000.00"))
        self.assertEqual(sale_profit(sale)["freight_outstanding"], Decimal("2000.00"))
        page = self.client.get(reverse("sale_detail", args=[sale.id]))
        self.assertContains(page, "Outstanding freight")

    def test_advance_as_our_share_is_a_cost(self):
        sale = self.make_sale(freight_borne_by="advance", freight_amount="5000", transport_paid_by_dealer="2000",
                              transport_paid_by_customer="3000", freight_advance_recover=None)
        f = settlement(sale)
        self.assertEqual(f["freight_cost"], Decimal("2000.00"))
        self.assertEqual(sale.net_receivable, Decimal("40000.00"))

    # ------------------------------------------------------------------ 3. brokerage & CD

    def test_brokerage_per_bag_quintal_ton_percent(self):
        from core.services.sale_service import broker_commission

        kg, bags, taxable = Decimal("1000"), Decimal("20"), Decimal("40000")
        self.assertEqual(broker_commission("per_bag", 5, bags, kg, taxable), Decimal("100.00"))
        self.assertEqual(broker_commission("per_quintal", 10, bags, kg, taxable), Decimal("100.00"))
        self.assertEqual(broker_commission("per_ton", 100, bags, kg, taxable), Decimal("100.00"))
        self.assertEqual(broker_commission("percent", Decimal("0.25"), bags, kg, taxable), Decimal("100.00"))

    def test_cd_fixed_and_per_ton(self):
        fixed = self.make_sale(cash_discount_type="fixed", cash_discount_percent="750")
        self.assertEqual(fixed.cash_discount_amount, Decimal("750.00"))
        self.assertEqual(fixed.net_receivable, Decimal("39250.00"))
        per_ton = self.make_sale(cash_discount_type="per_ton", cash_discount_percent="200")
        self.assertEqual(per_ton.cash_discount_amount, Decimal("200.00"))
        percent_over_100 = self.client.post(reverse("add_sale"), self.sale_post(cash_discount_percent="150"))
        self.assertEqual(percent_over_100.status_code, 200)

    # ------------------------------------------------------------------ 7. round off

    def test_round_off_can_be_switched_off_per_invoice(self):
        # 20 x 50 x 40.011 = 40,011.00 + 5% = 42,011.55
        on = self.make_sale(tax_type="cgst_sgst", **{"items-0-rate_per_kg": "40.011", "items-0-gst_percent": "5"})
        self.assertEqual(on.total_amount, Decimal("42012.00"))
        off = self.make_sale(tax_type="cgst_sgst", round_off_enabled=None,
                             **{"items-0-rate_per_kg": "40.011", "items-0-gst_percent": "5"})
        self.assertFalse(off.round_off_enabled)
        self.assertEqual(off.round_off, Decimal("0.00"))
        self.assertEqual(off.total_amount, Decimal("42011.55"))

    def test_purchase_round_off_off(self):
        purchase = self.make_purchase(round_off_enabled=None)
        # 151,665.00 + 7,583.25 GST
        self.assertEqual(purchase.total_amount, Decimal("159248.25"))
        self.assertEqual(purchase.round_off, Decimal("0.00"))

    # ------------------------------------------------------------------ 6. editable taxable & GST

    def test_purchase_taxable_amount_typed_from_the_bill(self):
        self.assertEqual(
            self.client.post(reverse("add_purchase"), self.purchase_post(manual_taxable="151600")).status_code, 200,
        )  # needs a reason
        purchase = self.make_purchase(manual_taxable="151600", gst_adjust_reason="Supplier's bill says so")
        self.assertEqual(purchase.taxable_amount, Decimal("151600.00"))
        self.assertEqual(purchase.cgst_amount + purchase.sgst_amount, Decimal("7580.00"))   # 5% of the typed figure
        self.assertEqual(purchase.total_amount, Decimal("159180.00"))
        self.assertEqual(purchase.purchaseitem_set.get().taxable_amount, Decimal("151600.00"))
        log = TaxAdjustment.objects.get(purchase=purchase)
        self.assertEqual(log.calculated_taxable, Decimal("151665.00"))
        self.assertEqual(log.entered_taxable, Decimal("151600.00"))

    def test_purchase_taxable_and_gst_both_typed(self):
        purchase = self.make_purchase(manual_taxable="151600", manual_cgst="3790.10", manual_sgst="3790.10",
                                      gst_adjust_reason="Match bill", round_off_enabled=None)
        self.assertEqual(purchase.total_amount, Decimal("159180.20"))

    # ------------------------------------------------------------------ 8. schemes

    def test_free_quantity_goes_into_stock_but_is_not_charged(self):
        before = product_stock(self.company)[(self.rice.id, Decimal("50"))]
        purchase = self.make_purchase(tax_type="none", **{"purchaseitem_set-0-free_bags": "2",
                                                           "purchaseitem_set-0-purchase_price": "30"})
        item = purchase.purchaseitem_set.get()
        self.assertEqual(item.bag_count, Decimal("102.000"))
        self.assertEqual(item.free_bags, Decimal("2.000"))
        self.assertEqual(purchase.taxable_amount, Decimal("150000.00"))   # 100 paid bags only
        self.assertEqual(product_stock(self.company)[(self.rice.id, Decimal("50"))] - before, Decimal("102"))
        # Cost per kg is spread over all 5,100 kg: 150,000 / 5,100 = 29.41
        self.assertEqual(line_costing(purchase)[0]["cost_per_kg"], Decimal("29.41"))
        self.assertEqual(purchase.free_goods_value, Decimal("3000.00"))

        # The edit form shows the paid quantity again, not 102.
        page = self.client.get(reverse("edit_purchase", args=[purchase.id]))
        self.assertContains(page, 'name="purchaseitem_set-0-bag_count" value="100.000"')

    def test_scheme_discount_and_bonus_lower_cost(self):
        purchase = self.make_purchase(tax_type="none", scheme_note="Diwali cashback", scheme_discount="1000",
                                      bonus_value="500", **{"purchaseitem_set-0-purchase_price": "30"})
        # Owed to the supplier: 150,000 - 1,000 cashback. The bonus is not on the bill.
        self.assertEqual(purchase.total_amount, Decimal("149000.00"))
        # Cost: 150,000 - 1,000 - 500 = 148,500 over 5,000 kg = 29.70
        self.assertEqual(line_costing(purchase)[0]["cost_per_kg"], Decimal("29.70"))
        self.assertEqual(purchase.scheme_benefit, Decimal("1500.00"))

    # ------------------------------------------------------------------ 9, 10. numbering

    def test_purchase_and_sale_numbers_are_yearly(self):
        from core.services.invoice_number import number_year

        year = number_year(self.company, timezone.localdate())
        purchase = self.make_purchase()
        self.assertEqual(purchase.purchase_ref, f"PUR-{year}-0001")
        self.assertEqual(purchase.invoice_no, f"PUR-{year}-0001")
        sale = self.make_sale()
        self.assertEqual(sale.invoice_no, f"SAL-{year}-0001")
