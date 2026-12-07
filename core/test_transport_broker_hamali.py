"""
Round 4: transport settlement (freight follows the quantity, supplier-paid
freight, the transporter's account), broker commission / CD automation and
printing CD / brokerage on the invoice, hamali manual override, hamali
switches and pending / paid unloading charges.
"""

from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Broker, Purchase, PurchaseExpense, Sale, TransportPayment
from core.services.hamali import hamali_amount
from core.services.sale_service import (
    freight_figures, money, sale_profit, settlement, transport_account,
)
from core import test_trading_rules as _trading


class _Base(TestCase):
    """Same company, products and helpers as the trading-rules tests (200 bags of 50 kg in stock)."""

    setUp = _trading.TradingRulesTests.setUp
    sale_post = _trading.TradingRulesTests.sale_post
    make_sale = _trading.TradingRulesTests.make_sale
    purchase_post = _trading.TradingRulesTests.purchase_post
    make_purchase = _trading.TradingRulesTests.make_purchase

    def edit_sale(self, sale, **overrides):
        """Post the edit form with the sale's own values, changed by `overrides`."""
        item = sale.items.order_by("id").first()
        data = self.sale_post(**{
            "freight_borne_by": sale.freight_borne_by,
            "freight_amount": str(sale.freight_amount) if sale.freight_amount else "",
            "transport_rate_per_ton": str(sale.transport_rate_per_ton) if sale.transport_rate_per_ton else "",
            "transport_paid_by_dealer": str(sale.transport_paid_by_dealer),
            "items-INITIAL_FORMS": "1",
            "items-0-id": item.id,
            "items-0-sale": sale.id,
            "items-0-bag_count": str(item.bag_count),
        })
        data.update(overrides)
        data = {k: v for k, v in data.items() if v is not None}
        response = self.client.post(reverse("edit_sale", args=[sale.id]), data)
        if response.status_code != 302:
            self.fail(f"edit not saved: {response.context['form'].errors} {response.context.get('stock_errors')}")
        sale.refresh_from_db()
        return sale

    def settle(self, sale, **overrides):
        data = {
            "unload_date": timezone.localdate().isoformat(),
            "received_weight_kg": str(sale.total_quantity_kg),
            "cash_discount_type": sale.cash_discount_type,
            "cash_discount_percent": str(sale.cash_discount_percent),
            "transport_paid_by_customer": str(sale.transport_paid_by_customer),
            "other_deductions": "0", "other_deductions_note": "",
        }
        data.update(overrides)
        data = {k: v for k, v in data.items() if v is not None}
        response = self.client.post(reverse("settle_sale", args=[sale.id]), data)
        if response.status_code != 302:
            self.fail(f"settlement not saved: {response.context['form'].errors}")
        sale.refresh_from_db()
        return sale

    def printed(self, sale):
        """Every text the invoice PDF prints."""
        from core.function import sale_invoice_pdf as pdf

        texts = []
        real_p = pdf._p

        def recording(text, style):
            texts.append(str(text))
            return real_p(text, style)

        with mock.patch.object(pdf, "_p", side_effect=recording):
            data = pdf.build_invoice_pdf(self.company, sale)
        self.assertTrue(data.startswith(b"%PDF"))
        return " | ".join(texts)


# ==========================================================================
# 5. Transport settlement
# ==========================================================================

class FreightFollowsQuantityTests(_Base):

    def test_lump_sum_freight_keeps_its_total_and_stores_the_implied_rate(self):
        sale = self.make_sale(freight_amount="5000")             # 20 bags = 1 ton
        self.assertEqual(sale.transport_charge, Decimal("5000.00"))
        self.assertEqual(sale.freight_amount, Decimal("5000.00"))
        self.assertEqual(sale.transport_rate_per_ton, Decimal("5000.000"))
        self.assertEqual(sale.freight_basis_qty, Decimal("1000.000"))   # agreed for 1000 kg

    def test_sale_edit_with_fewer_bags_reworks_a_lump_sum_in_proportion(self):
        sale = self.make_sale(freight_amount="5000")
        sale = self.edit_sale(sale, **{"items-0-bag_count": "16"})       # 800 kg
        self.assertEqual(sale.freight_amount, Decimal("4000.00"))
        self.assertEqual(sale.transport_charge, Decimal("4000.00"))
        self.assertEqual(sale.freight_basis_qty, Decimal("800.000"))
        self.assertEqual(sale_profit(sale)["freight_cost"], Decimal("4000.00"))

    def test_page_that_already_reworked_the_total_is_not_scaled_twice(self):
        sale = self.make_sale(freight_amount="5000")
        # The page (JS) sends the new total with the quantity it stands for.
        sale = self.edit_sale(sale, freight_amount="4000", freight_basis_qty="800",
                              **{"items-0-bag_count": "16"})
        self.assertEqual(sale.transport_charge, Decimal("4000.00"))

    def test_sale_edit_with_fewer_bags_reworks_rate_freight(self):
        sale = self.make_sale(transport_rate_per_ton="800")
        self.assertEqual(sale.transport_charge, Decimal("800.00"))
        sale = self.edit_sale(sale, **{"items-0-bag_count": "10"})
        self.assertEqual(sale.transport_charge, Decimal("400.00"))

    def test_changing_only_the_rate_on_edit_replaces_the_old_total(self):
        sale = self.make_sale(freight_amount="5000")
        sale = self.edit_sale(sale, transport_rate_per_ton="900")
        self.assertEqual(sale.freight_amount, Decimal("0.00"))
        self.assertEqual(sale.transport_charge, Decimal("900.00"))

    def test_freight_per_bag_and_per_quintal(self):
        per_bag = self.make_sale(freight_rate_basis="bag", transport_rate_per_ton="25")
        self.assertEqual(per_bag.transport_charge, Decimal("500.00"))        # 20 bags x 25
        per_qtl = self.make_sale(freight_rate_basis="quintal", transport_rate_per_ton="90")
        self.assertEqual(per_qtl.transport_charge, Decimal("900.00"))        # 10 qtl x 90

    def test_settlement_reworks_freight_on_the_weight_received(self):
        sale = self.make_sale(transport_rate_per_ton="1000")
        sale = self.settle(sale, received_weight_kg="900", freight_on_received="on", freight_received_shown="1")
        self.assertTrue(sale.freight_on_received)
        self.assertEqual(sale.transport_charge, Decimal("900.00"))
        self.assertEqual(sale_profit(sale)["freight_cost"], Decimal("900.00"))
        page = self.client.get(reverse("sale_detail", args=[sale.id]))
        self.assertContains(page, "on the quantity received")

    def test_settlement_reworks_a_lump_sum_and_per_bag_freight_on_what_arrived(self):
        lump = self.make_sale(freight_amount="5000")
        lump = self.settle(lump, received_weight_kg="950", freight_on_received="on", freight_received_shown="1")
        self.assertEqual(lump.transport_charge, Decimal("4750.00"))
        per_bag = self.make_sale(freight_rate_basis="bag", transport_rate_per_ton="25")
        per_bag = self.settle(per_bag, received_weight_kg="900", received_bags="18",
                              freight_on_received="on", freight_received_shown="1")
        self.assertEqual(per_bag.transport_charge, Decimal("450.00"))

    def test_settlement_without_the_box_keeps_the_loaded_freight(self):
        sale = self.make_sale(transport_rate_per_ton="1000")
        sale = self.settle(sale, received_weight_kg="900")
        self.assertFalse(sale.freight_on_received)
        self.assertEqual(sale.transport_charge, Decimal("1000.00"))

    def test_invoice_freight_stays_as_loaded_when_paid_on_received(self):
        sale = self.make_sale(freight_borne_by="customer", transport_rate_per_ton="1000")
        self.assertEqual(sale.total_amount, Decimal("41000.00"))
        sale = self.settle(sale, received_weight_kg="900", freight_on_received="on", freight_received_shown="1")
        self.assertEqual(sale.total_amount, Decimal("41000.00"))             # invoice unchanged
        self.assertEqual(freight_figures(sale)["on_invoice"], Decimal("1000.00"))
        self.assertEqual(freight_figures(sale)["customer_share"], Decimal("900.00"))

    def test_settle_page_ticks_freight_on_received_for_a_new_unloading(self):
        sale = self.make_sale(transport_rate_per_ton="1000")
        page = self.client.get(reverse("settle_sale", args=[sale.id]))
        self.assertTrue(page.context["form"].initial.get("freight_on_received"))
        self.assertContains(page, 'name="freight_received_shown"')


class SupplierPaidFreightTests(_Base):

    def test_supplier_paid_freight_is_neither_our_cost_nor_the_buyers(self):
        sale = self.make_sale(freight_borne_by="supplier", freight_amount="5000")
        self.assertEqual(sale.total_amount, Decimal("40000.00"))
        self.assertEqual(sale.freight_on_invoice, Decimal("0.00"))
        self.assertEqual(sale.net_receivable, Decimal("40000.00"))
        self.assertEqual(sale_profit(sale)["freight_cost"], Decimal("0.00"))
        account = transport_account(sale)
        self.assertFalse(account["in_books"])
        self.assertEqual(account["responsibility"], "supplier")
        self.assertEqual(account["total"], Decimal("5000.00"))

    def test_freight_choice_is_grouped_by_who_pays(self):
        page = self.client.get(reverse("add_sale"))
        self.assertContains(page, "<optgroup")
        self.assertContains(page, "Paid by the supplier")
        self.assertContains(page, 'value="supplier"')


class TransportAccountTests(_Base):

    def test_total_deduction_paid_balance_and_a_later_payment(self):
        # 10,000 freight, 5,000 advance; 500 cut from the transporter at unloading.
        sale = self.make_sale(freight_amount="10000", transport_paid_by_dealer="5000")
        sale = self.settle(sale, transport_deduction="500", transport_deduction_note="2 bags short")
        account = transport_account(sale)
        self.assertEqual(account["total"], Decimal("10000.00"))
        self.assertEqual(account["deduction"], Decimal("500.00"))
        self.assertEqual(account["paid"], Decimal("5000.00"))
        self.assertEqual(account["pending"], Decimal("5000.00"))
        self.assertEqual(account["balance"], Decimal("4500.00"))
        # We carry the freight (A), so the deduction lowers our freight cost.
        profit_before = sale_profit(sale)
        self.assertEqual(profit_before["freight_cost"], Decimal("9500.00"))
        # The buyer's bill is not touched by the deduction.
        self.assertEqual(sale.net_receivable, Decimal("40000.00"))

        page = self.client.get(reverse("sale_detail", args=[sale.id]))
        self.assertContains(page, "Balance payable to the transporter")
        self.assertEqual(page.context["transport"]["balance"], Decimal("4500.00"))

        response = self.client.post(reverse("add_transport_payment", args=[sale.id]), {
            "amount": "4500", "payment_mode": "Bank", "payment_date": timezone.localdate().isoformat(),
            "notes": "balance fare",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(TransportPayment.objects.filter(sale=sale).count(), 1)
        account = transport_account(sale)
        self.assertEqual(account["paid"], Decimal("9500.00"))
        self.assertEqual(account["balance"], Decimal("0.00"))
        # Paying the transporter settles a cost already counted: profit is the same.
        self.assertEqual(sale_profit(sale)["profit"], profit_before["profit"])

        payment = TransportPayment.objects.get(sale=sale)
        self.client.post(reverse("delete_transport_payment", args=[sale.id, payment.id]))
        self.assertEqual(transport_account(sale)["balance"], Decimal("4500.00"))

    def test_deduction_does_not_create_a_cost_when_the_buyer_carries_freight(self):
        sale = self.make_sale(freight_borne_by="customer", freight_amount="3000")
        sale = self.settle(sale, transport_deduction="300")
        self.assertEqual(sale_profit(sale)["freight_cost"], Decimal("0.00"))
        self.assertEqual(transport_account(sale)["balance"], Decimal("2700.00"))

    def test_transport_payments_are_company_scoped(self):
        from core.tests import make_company

        sale = self.make_sale(freight_amount="1000")
        other, _user = make_company("Other Traders", "other_user")
        self.client.logout()
        self.client.login(username="other_user", password="TestPass#2026")
        response = self.client.post(reverse("add_transport_payment", args=[sale.id]), {
            "amount": "100", "payment_mode": "Cash", "payment_date": timezone.localdate().isoformat(),
        })
        self.assertEqual(response.status_code, 404)
        self.assertFalse(TransportPayment.objects.exists())


# ==========================================================================
# 6. Broker commission & CD automation
# ==========================================================================

class BrokerAutomationTests(_Base):

    def setUp(self):
        super().setUp()
        self.broker.default_cash_discount_type = Sale.CD_FIXED
        self.broker.default_cash_discount_percent = Decimal("500")
        self.broker.save()

    def test_empty_commission_and_cd_take_the_brokers_usual_deal(self):
        sale = self.make_sale(broker=self.broker.id, broker_commission_type="", broker_commission_rate="",
                              cash_discount_type="percent", cash_discount_percent="")
        self.assertEqual(sale.broker_commission_type, Broker.PER_TON)
        self.assertEqual(sale.broker_commission_rate, Decimal("100.000"))
        self.assertEqual(sale.broker_commission, Decimal("100.00"))          # 1 ton x 100
        self.assertEqual(sale.cash_discount_type, Sale.CD_FIXED)
        self.assertEqual(sale.cash_discount_amount, Decimal("500.00"))

    def test_typed_values_win_over_the_brokers_defaults(self):
        sale = self.make_sale(broker=self.broker.id, broker_commission_type="per_bag", broker_commission_rate="0",
                              cash_discount_type="percent", cash_discount_percent="0")
        self.assertEqual(sale.broker_commission_rate, Decimal("0.000"))
        self.assertEqual(sale.broker_commission, Decimal("0.00"))
        self.assertEqual(sale.cash_discount_amount, Decimal("0.00"))

    def test_sale_form_gets_the_brokers_cd_type_and_print_choices(self):
        page = self.client.get(reverse("add_sale"))
        broker = page.context["form_data"]["brokers"][str(self.broker.id)]
        self.assertEqual(broker["cd_type"], "fixed")
        self.assertEqual(broker["cd"], 500.0)
        self.assertFalse(broker["show_cd"])

    def test_broker_form_saves_cd_type_and_print_choice(self):
        response = self.client.post(reverse("edit_broker", args=[self.broker.id]), {
            "broker_name": "Ramesh Broker", "mobile": "", "city": "", "address": "", "gst_number": "",
            "commission_type": "per_ton", "commission_rate": "100",
            "default_cash_discount_type": "per_ton", "default_cash_discount_percent": "20",
            "show_cd_on_invoice": "true", "show_brokerage_on_invoice": "unknown",
            "opening_balance": "0", "notes": "",
        })
        self.assertEqual(response.status_code, 302)
        self.broker.refresh_from_db()
        self.assertEqual(self.broker.default_cash_discount_type, "per_ton")
        self.assertEqual(self.broker.default_cash_discount_percent, Decimal("20.000"))
        self.assertTrue(self.broker.show_cd_on_invoice)
        self.assertIsNone(self.broker.show_brokerage_on_invoice)

    def test_api_sale_takes_the_brokers_defaults(self):
        from rest_framework.test import APIClient

        api = APIClient()
        api.force_authenticate(self.user)
        response = api.post("/api/v1/sales/", {
            "customer": self.customer.id, "sale_date": timezone.localdate().isoformat(), "tax_type": "none",
            "broker": self.broker.id,
            "items": [{"product": self.rice.id, "pack_size": "50", "quantity": "20", "rate": "40", "gst_percent": "0"}],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        sale = Sale.objects.get(pk=response.data["id"])
        self.assertEqual(sale.broker_commission_rate, Decimal("100.000"))
        self.assertEqual(sale.cash_discount_amount, Decimal("500.00"))
        self.assertIn("transport_account", response.data)


class InvoicePrintingTests(_Base):

    def broker_sale(self, **overrides):
        data = dict(broker=self.broker.id, collect_from="broker", broker_paid_by="customer",
                    broker_commission_type="per_ton", broker_commission_rate="100",
                    cash_discount_type="percent", cash_discount_percent="1.5")
        data.update(overrides)
        return self.make_sale(**data)

    def test_ticked_cd_and_brokerage_print_below_the_total(self):
        plain = self.broker_sale()
        ticked = self.broker_sale(invoice_lines_shown="1", show_cd_on_invoice="on", show_brokerage_on_invoice="on")
        self.assertTrue(ticked.show_cd_on_invoice and ticked.show_brokerage_on_invoice)
        # GST / taxable / total maths unchanged.
        for field in ("taxable_amount", "gst_amount", "total_amount", "net_receivable"):
            self.assertEqual(getattr(ticked, field), getattr(plain, field), field)

        text = self.printed(ticked)
        self.assertIn("Less: Cash discount (1.5%)", text)
        self.assertIn("600.00", text)                                         # 1.5% of 40,000
        self.assertIn("Less: Brokerage", text)
        self.assertIn("Net Payable", text)
        self.assertIn("39,300.00", text)                                      # 40,000 - 600 - 100

        page = self.client.get(reverse("sale_detail", args=[ticked.id]))
        self.assertContains(page, "Net payable")
        self.assertEqual(page.context["invoice_net"], Decimal("39300.00"))

    def test_unticked_prints_nothing_extra(self):
        sale = self.broker_sale(invoice_lines_shown="1")
        text = self.printed(sale)
        for hidden in ("discount", "Brokerage", "brokerage", "Net Payable"):
            self.assertNotIn(hidden, text, hidden)

    def test_only_cd_ticked(self):
        sale = self.broker_sale(invoice_lines_shown="1", show_cd_on_invoice="on")
        text = self.printed(sale)
        self.assertIn("Less: Cash discount", text)
        self.assertNotIn("Brokerage", text)
        self.assertIn("39,400.00", text)

    def test_defaults_come_from_the_broker_then_the_business(self):
        self.company.show_cd_on_invoice = True
        self.company.save()
        self.broker.show_brokerage_on_invoice = True
        self.broker.save()
        via_broker = self.broker_sale()                     # no boxes on the post: defaults
        self.assertTrue(via_broker.show_cd_on_invoice)
        self.assertTrue(via_broker.show_brokerage_on_invoice)
        direct = self.make_sale()
        self.assertTrue(direct.show_cd_on_invoice)
        self.assertFalse(direct.show_brokerage_on_invoice)
        # An edit without the boxes keeps what the sale had.
        self.company.show_cd_on_invoice = False
        self.company.save()
        direct = self.edit_sale(direct)
        self.assertTrue(direct.show_cd_on_invoice)

    def test_business_profile_switches(self):
        from accounts.forms import BusinessProfileForm

        form = BusinessProfileForm(instance=self.company)
        self.assertIn("show_cd_on_invoice", form.fields)
        self.assertIn("purchase_hamali_enabled", form.fields)
        page = self.client.get(reverse("accounts:business_profile"))
        self.assertContains(page, 'name="invoice_lines_shown"')
        self.assertContains(page, 'name="hamali_switches_shown"')


class PagesOpenTests(_Base):

    def test_every_changed_screen_opens(self):
        sale = self.make_sale(freight_amount="5000", broker=self.broker.id, broker_commission_rate="100",
                              broker_commission_type="per_ton", hamali_basis="pack", hamali_rate="2")
        purchase = self.make_purchase(hamali_basis="pack", hamali_rate="2", hamali_paid_shown="1")
        for url in (reverse("add_sale"), reverse("edit_sale", args=[sale.id]), reverse("sale_detail", args=[sale.id]),
                    reverse("settle_sale", args=[sale.id]), reverse("add_purchase"),
                    reverse("edit_purchase", args=[purchase.id]), reverse("purchase_detail", args=[purchase.id]),
                    reverse("hamali_charges"), reverse("edit_broker", args=[self.broker.id]),
                    reverse("sale_transport_invoice_pdf", args=[sale.id]), reverse("sale_statement_pdf", args=[sale.id])):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        edit_page = self.client.get(reverse("edit_sale", args=[sale.id]))
        self.assertContains(edit_page, 'data-hamali="manual"')
        self.assertContains(edit_page, 'name="freight_basis_qty"')
        self.assertContains(edit_page, 'name="invoice_lines_shown"')
        purchase_page = self.client.get(reverse("edit_purchase", args=[purchase.id]))
        self.assertFalse(purchase_page.context["form"].initial["hamali_paid_now"])
        hindi = self.client.get(reverse("hamali_charges"), HTTP_ACCEPT_LANGUAGE="hi")
        self.assertEqual(hindi.status_code, 200)


# ==========================================================================
# 7. Hamali automation
# ==========================================================================

class HamaliTests(_Base):

    def test_two_rupees_per_bag_on_500_bags_is_1000(self):
        self.assertEqual(hamali_amount("pack", Decimal("2"), 1, Decimal("25000"), Decimal("500")), Decimal("1000.00"))
        purchase = self.make_purchase(hamali_basis="pack", hamali_rate="2", hamali_times="1",
                                      **{"purchaseitem_set-0-bag_count": "500"})
        labour = purchase.expenses.get(category=PurchaseExpense.LABOUR)
        self.assertEqual(labour.amount, Decimal("1000.00"))
        self.assertFalse(purchase.hamali_manual)

    def test_typed_amount_over_the_rule_is_kept(self):
        purchase = self.make_purchase(hamali_basis="pack", hamali_rate="2", hamali_times="1", labour_amount="900",
                                      hamali_manual="on", **{"purchaseitem_set-0-bag_count": "500"})
        self.assertTrue(purchase.hamali_manual)
        self.assertEqual(purchase.expenses.get(category=PurchaseExpense.LABOUR).amount, Decimal("900.00"))
        # Without the tick the rule wins again.
        again = self.make_purchase(hamali_basis="pack", hamali_rate="2", hamali_times="1", labour_amount="900",
                                   **{"purchaseitem_set-0-bag_count": "500"})
        self.assertEqual(again.expenses.get(category=PurchaseExpense.LABOUR).amount, Decimal("1000.00"))

    def test_sale_loading_typed_over_the_rule_is_kept(self):
        auto = self.make_sale(hamali_basis="pack", hamali_rate="2", hamali_times="1", loading_charge="55")
        self.assertEqual(auto.loading_charge, Decimal("40.00"))              # 20 bags x 2
        manual = self.make_sale(hamali_basis="pack", hamali_rate="2", hamali_times="1", loading_charge="55",
                                hamali_manual="on")
        self.assertTrue(manual.hamali_manual)
        self.assertEqual(manual.loading_charge, Decimal("55.00"))
        self.assertEqual(sale_profit(manual)["loading"], Decimal("55.00"))

    def test_switched_off_hamali_works_nothing_out_and_hides_the_rule(self):
        self.company.purchase_hamali_enabled = False
        self.company.sale_hamali_enabled = False
        self.company.purchase_hamali_basis = "pack"
        self.company.purchase_hamali_rate = Decimal("2")
        self.company.save()

        page = self.client.get(reverse("add_purchase"))
        self.assertNotContains(page, 'data-hamali="rate"')
        self.assertEqual(page.context["form"].initial.get("hamali_rate"), Decimal("0"))
        page = self.client.get(reverse("add_sale"))
        self.assertNotContains(page, 'data-hamali="rate"')

        purchase = self.make_purchase(hamali_basis="pack", hamali_rate="2", hamali_times="1", labour_amount="",
                                      **{"purchaseitem_set-0-bag_count": "500"})
        self.assertFalse(purchase.expenses.filter(category=PurchaseExpense.LABOUR).exists())
        self.assertEqual(purchase.hamali_rate, Decimal("0.000"))
        sale = self.make_sale(hamali_basis="pack", hamali_rate="2", hamali_times="1", loading_charge="75")
        self.assertEqual(sale.loading_charge, Decimal("75.00"))

    def test_business_profile_switches_are_kept_when_not_posted(self):
        from accounts.forms import BusinessProfileForm

        self.company.sale_hamali_enabled = False
        self.company.save()
        form = BusinessProfileForm(data={"sale_hamali_rate": "1"}, instance=self.company)
        form.is_valid()
        self.assertFalse(form.cleaned_data.get("sale_hamali_enabled"))
        self.assertTrue(form.cleaned_data.get("purchase_hamali_enabled"))


class UnloadingChargesTests(_Base):

    def make_hamali_purchase(self, **overrides):
        return self.make_purchase(hamali_basis="pack", hamali_rate="2", hamali_times="1",
                                  **{"purchaseitem_set-0-bag_count": "500"}, **overrides)

    def test_hamali_paid_now_is_the_default(self):
        purchase = self.make_hamali_purchase()                    # old post: no box on the page
        labour = purchase.expenses.get(category=PurchaseExpense.LABOUR)
        self.assertTrue(labour.is_paid)
        self.assertEqual(labour.paid_date, purchase.purchase_date)

    def test_unpaid_hamali_is_pending_still_in_cost_and_can_be_marked_paid(self):
        purchase = self.make_hamali_purchase(hamali_paid_shown="1")      # box shown, left unticked
        labour = purchase.expenses.get(category=PurchaseExpense.LABOUR)
        self.assertFalse(labour.is_paid)
        self.assertIsNone(labour.paid_date)
        self.assertEqual(purchase.own_expense_total, Decimal("1000.00"))  # still part of the cost

        page = self.client.get(reverse("purchase_detail", args=[purchase.id]))
        self.assertContains(page, "Mark paid")
        listing = self.client.get(reverse("hamali_charges"), {"status": "pending", "mill": self.supplier.id})
        self.assertEqual([e.id for e in listing.context["expenses"]], [labour.id])
        self.assertEqual(listing.context["pending_total"], Decimal("1000.00"))

        paid_on = timezone.localdate().isoformat()
        self.client.post(reverse("mark_expense_paid", args=[purchase.id, labour.id]), {"paid_date": paid_on})
        labour.refresh_from_db()
        self.assertTrue(labour.is_paid)
        self.assertEqual(labour.paid_date.isoformat(), paid_on)
        listing = self.client.get(reverse("hamali_charges"), {"status": "pending"})
        self.assertEqual(list(listing.context["expenses"]), [])
        listing = self.client.get(reverse("hamali_charges"), {"status": "paid"})
        self.assertEqual(listing.context["paid_total"], Decimal("1000.00"))

    def test_staff_cannot_mark_paid(self):
        from core.models import UserProfile

        purchase = self.make_hamali_purchase(hamali_paid_shown="1")
        labour = purchase.expenses.get(category=PurchaseExpense.LABOUR)
        UserProfile.objects.filter(user=self.user).update(role="staff")
        self.client.post(reverse("mark_expense_paid", args=[purchase.id, labour.id]), {})
        labour.refresh_from_db()
        self.assertFalse(labour.is_paid)

    def test_edit_keeps_pending_status_unless_the_box_is_changed(self):
        from core import test_hamali_sync_numbering as hamali_tests

        purchase = self.make_hamali_purchase(hamali_paid_shown="1")
        edit_post = hamali_tests._Base.edit_post
        data = edit_post(self, purchase, hamali_basis="pack", hamali_rate="2", hamali_times="1")
        self.client.post(reverse("edit_purchase", args=[purchase.id]), data)
        self.assertFalse(purchase.expenses.get(category=PurchaseExpense.LABOUR).is_paid)

        data.update(hamali_paid_shown="1", hamali_paid_now="on")
        self.client.post(reverse("edit_purchase", args=[purchase.id]), data)
        labour = purchase.expenses.get(category=PurchaseExpense.LABOUR)
        self.assertTrue(labour.is_paid)
        self.assertEqual(labour.paid_date, timezone.localdate())

    def test_expense_added_later_can_be_pending(self):
        purchase = self.make_purchase()
        self.client.post(reverse("add_purchase_expense", args=[purchase.id]), {
            "category": PurchaseExpense.UNLOADING, "amount": "350", "pending": "1",
        })
        expense = purchase.expenses.get(category=PurchaseExpense.UNLOADING)
        self.assertFalse(expense.is_paid)


# ==========================================================================
# Regression: sales and purchases entered the old way add up as before
# ==========================================================================

def old_freight_figures(sale, dispatched_kg):
    """freight_figures() exactly as it was before round 4 (copied)."""
    paid_by_us = money(sale.transport_paid_by_dealer)
    paid_by_party = money(sale.transport_paid_by_customer)
    entered = money(sale.freight_amount)
    rate_based = money(Decimal(dispatched_kg) / Decimal("1000") * Decimal(sale.transport_rate_per_ton or 0))
    if entered > 0:
        total = entered
    elif rate_based > 0:
        total = rate_based
    else:
        total = paid_by_us + paid_by_party
    mode = sale.freight_borne_by
    zero = Decimal("0.00")
    if mode == Sale.FREIGHT_SEPARATE:
        return {"total": total, "customer_share": zero, "on_invoice": zero, "adjustment": zero, "cost": zero,
                "payable_by_buyer": zero, "outstanding": zero}
    if mode in (Sale.FREIGHT_CUSTOMER, Sale.FREIGHT_BILL):
        share = total
    elif mode == Sale.FREIGHT_SHARED:
        share = min(money(sale.freight_customer_share), total)
    elif mode == Sale.FREIGHT_ADVANCE:
        share = total if sale.freight_advance_recover else max(total - paid_by_us, zero)
    else:
        share = zero
    if mode == Sale.FREIGHT_ADVANCE:
        payable_by_buyer = max(total - paid_by_us, zero)
        outstanding = max(payable_by_buyer - paid_by_party, zero)
    else:
        payable_by_buyer = share
        outstanding = zero
    return {
        "total": total, "customer_share": share,
        "on_invoice": share if mode in Sale.FREIGHT_ON_INVOICE else zero,
        "adjustment": money(share - paid_by_party), "cost": money(total - share),
        "payable_by_buyer": money(payable_by_buyer), "outstanding": money(outstanding),
    }


class OldStyleRegressionTests(_Base):

    CASES = [
        dict(freight_borne_by="us", freight_amount="4000", transport_paid_by_dealer="4000"),
        dict(freight_borne_by="us", transport_rate_per_ton="950.5"),
        dict(freight_borne_by="customer", freight_amount="3000"),
        dict(freight_borne_by="customer", transport_rate_per_ton="1200", transport_paid_by_customer="500"),
        dict(freight_borne_by="shared", freight_amount="3000", freight_customer_share="1000"),
        dict(freight_borne_by="bill", transport_rate_per_ton="800"),
        dict(freight_borne_by="included", freight_amount="2500"),
        dict(freight_borne_by="separate", freight_amount="2500", transport_paid_by_customer="2500"),
        dict(freight_borne_by="advance", freight_amount="5000", transport_paid_by_dealer="2000",
             transport_paid_by_customer="2500"),
        dict(freight_borne_by="advance", freight_amount="5000", transport_paid_by_dealer="2000",
             freight_advance_recover=None),
        dict(freight_borne_by="us", transport_paid_by_dealer="700", transport_paid_by_customer="300"),
        dict(freight_borne_by="us", transport_rate_per_ton="1000", loading_weight_kg="520"),
    ]

    def test_old_style_sales_compute_the_same_freight_and_totals(self):
        for case in self.CASES:
            with self.subTest(case=case):
                sale = self.make_sale(**case, **{"items-0-bag_count": "10"})    # 500 kg, 20,000
                for received in (None, Decimal("480")):
                    if received is not None:
                        sale = self.settle(sale, received_weight_kg=str(received))
                    figures = settlement(sale)
                    old = old_freight_figures(sale, figures["dispatched_kg"])
                    new = freight_figures(sale)
                    for key, value in old.items():
                        self.assertEqual(new[key], value, key)
                    self.assertEqual(sale.transport_charge, old["total"])
                    self.assertEqual(sale.freight_on_invoice, old["on_invoice"])
                    # Invoice total = goods + freight on invoice, rounded.
                    self.assertEqual(sale.total_amount, Decimal("20000.00") + old["on_invoice"])

    def test_legacy_sale_resaved_without_changes_keeps_every_total(self):
        sale = self.make_sale(freight_borne_by="shared", freight_amount="3000", freight_customer_share="1000",
                              broker=self.broker.id, broker_commission_type="per_ton", broker_commission_rate="100",
                              cash_discount_percent="1")
        # As saved before round 4: no basis, no implied rate.
        Sale.objects.filter(pk=sale.pk).update(freight_basis_qty=None, transport_rate_per_ton=0)
        sale.refresh_from_db()
        before = {f: getattr(sale, f) for f in ("total_amount", "taxable_amount", "gst_amount", "freight_on_invoice",
                                                "transport_charge", "net_receivable", "broker_commission",
                                                "cash_discount_amount", "balance_amount")}
        profit_before = sale_profit(sale)["profit"]
        sale = self.edit_sale(sale, freight_customer_share="1000", broker=self.broker.id,
                              broker_commission_type="per_ton", broker_commission_rate="100",
                              cash_discount_percent="1", transport_rate_per_ton="")
        for field, value in before.items():
            self.assertEqual(getattr(sale, field), value, field)
        self.assertEqual(sale_profit(sale)["profit"], profit_before)

    def test_old_style_purchase_totals_unchanged(self):
        purchase = self.make_purchase(transport_amount="1500", labour_amount="400")
        # 100 bags x 50 kg x 30.333 = 151,665.00 + 5% GST 7,583.25 = 159,248.25 -> 159,248
        self.assertEqual(purchase.taxable_amount, Decimal("151665.00"))
        self.assertEqual(purchase.total_amount, Decimal("159248.00"))
        self.assertEqual(purchase.own_expense_total, Decimal("1900.00"))
        self.assertTrue(all(e.is_paid for e in purchase.expenses.all()))
        # The labour typed by hand (no rule) is kept as typed.
        self.assertEqual(purchase.expenses.get(category=PurchaseExpense.LABOUR).amount, Decimal("400.00"))
