"""
Payment corrections (edit / delete with an audit trail) and cancelling sale
invoices and purchase bills (core/services/payment_corrections.py,
core/services/cancellation.py).
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import (
    Broker, Customer, DocumentCancellation, Mill, Payment, PaymentAudit, Product, Purchase, PurchaseItem,
    Sale, SaleLot, StockConsumption, UserProfile,
)
from core.services.catalog import seed_company_catalog
from core.services.customer_ledger import broker_statement, customer_statement
from core.services.dashboard import period_kpis
from core.services.ledger import mill_statement
from core.services.party_balances import customer_totals
from core.services.sale_service import product_stock, stock_lots
from core.services.stock_report import stock_report
from core.services.trade_register import register_rows
from core import test_trading_rules
from core.tests import make_company

PASSWORD = "TestPass#2026"


class Fixture(TestCase):
    """200 bags of 50 kg rice in stock; one customer, supplier and broker; owner logged in."""

    sale_post = test_trading_rules.TradingRulesTests.sale_post
    make_sale = test_trading_rules.TradingRulesTests.make_sale
    purchase_post = test_trading_rules.TradingRulesTests.purchase_post
    make_purchase = test_trading_rules.TradingRulesTests.make_purchase

    def setUp(self):
        self.company, self.user = make_company("Annapurna Traders", "anna_user")
        self.client.login(username="anna_user", password=PASSWORD)
        units = seed_company_catalog(self.company)
        self.rice = Product.objects.create(
            company=self.company, name="Sona Masoori", unit=units["Bag"], rate_unit=units["Kilogram"],
            default_pack_size=50, gst_percent=5, hsn_code="1006",
        )
        self.supplier = Mill.objects.create(company=self.company, mill_name="Shree Mill", mobile="9876543210")
        self.customer = Customer.objects.create(company=self.company, customer_name="Patel Wholesale")
        self.broker = Broker.objects.create(company=self.company, broker_name="Ramesh Broker",
                                            commission_type=Broker.PER_TON, commission_rate=100)
        self.old_purchase = Purchase.objects.create(
            company=self.company, mill=self.supplier, invoice_no="SM-1", total_amount=0, tax_type="none",
            purchase_date=timezone.localdate() - timedelta(days=5),
        )
        self.old_lot = PurchaseItem(purchase=self.old_purchase, product=self.rice, bag_weight=50, bag_count=200,
                                    purchase_price=30)
        self.old_lot.compute()
        self.old_lot.save()
        self.today = timezone.localdate()

    # ---------------------------------------------------------------- helpers

    def stock(self):
        return product_stock(self.company).get((self.rice.id, Decimal("50.000")), Decimal("0"))

    def receive(self, sale, amount):
        response = self.client.post(reverse("add_sale_payment", args=[sale.id]), {
            "amount": str(amount), "payment_mode": "Bank", "payment_date": self.today.isoformat(),
        })
        self.assertEqual(response.status_code, 302)
        return Payment.objects.filter(sale=sale).order_by("-id").first()

    def due(self):
        return customer_statement(self.company, self.customer)["total_due"]

    def edit(self, payment, **values):
        data = {
            "amount": str(payment.amount), "payment_mode": payment.payment_mode,
            "payment_date": payment.payment_date.isoformat(), "notes": payment.notes or "",
            "invoice": str(payment.sale_id or payment.purchase_id or ""), "reason": "Typed the wrong amount",
        }
        data.update(values)
        return self.client.post(reverse("edit_payment", args=[payment.id]), data)

    def login_as(self, role, username):
        user = User.objects.create_user(username=username, password=PASSWORD)
        UserProfile.objects.create(user=user, company=self.company, role=role)
        self.client.logout()
        self.client.login(username=username, password=PASSWORD)
        return user


# ==========================================================================
# Task 1 - payment corrections
# ==========================================================================

class PaymentCorrectionTests(Fixture):

    def test_edit_payment_changes_the_balance_and_writes_the_audit(self):
        sale = self.make_sale()                                       # 20 x 50 kg x 40 = 40,000
        payment = self.receive(sale, 10000)
        self.assertEqual(self.due(), Decimal("30000"))

        response = self.edit(payment, amount="15000", payment_mode="UPI", notes="UTR 123")
        self.assertEqual(response.status_code, 302)
        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("15000"))
        self.assertEqual(self.due(), Decimal("25000"))
        self.assertEqual(customer_totals(self.company, [self.customer])[self.customer.id]["due"], Decimal("25000"))

        audit = PaymentAudit.objects.get(payment_ref=payment.id)
        self.assertEqual(audit.action, PaymentAudit.ACTION_EDIT)
        self.assertEqual(audit.before["amount"], "10000.00")
        self.assertEqual(audit.after["amount"], "15000.00")
        self.assertEqual(audit.before["payment_mode"], "Bank")
        self.assertEqual(audit.after["payment_mode"], "UPI")
        self.assertEqual(set(audit.changed_fields), {"amount", "payment_mode", "notes"})
        self.assertEqual(audit.user, self.user)
        self.assertEqual(audit.customer, self.customer)
        self.assertEqual(audit.reason, "Typed the wrong amount")

        # history shows under the payment and on the log page
        page = self.client.get(reverse("sale_detail", args=[sale.id]))
        self.assertContains(page, "Typed the wrong amount")
        log = self.client.get(reverse("payment_corrections_log"), {"party": f"customer:{self.customer.id}"})
        self.assertEqual(list(log.context["rows"]), [audit])
        other = self.client.get(reverse("payment_corrections_log"), {"party": f"mill:{self.supplier.id}"})
        self.assertEqual(list(other.context["rows"]), [])

    def test_edit_is_validated_like_the_add_form(self):
        sale = self.make_sale()
        payment = self.receive(sale, 10000)
        for values in ({"amount": "0"}, {"amount": "-5"}, {"amount": "abc"},
                       {"payment_date": (self.today + timedelta(days=1)).isoformat()},
                       {"reason": ""}, {"reason": "abc"}, {"invoice": "999999"}):
            response = self.edit(payment, amount=values.get("amount", "12000"),
                                 **{k: v for k, v in values.items() if k != "amount"})
            self.assertEqual(response.status_code, 200, values)
            self.assertTrue(response.context["errors"], values)
        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("10000"))
        self.assertFalse(PaymentAudit.objects.exists())

    def test_move_a_receipt_to_on_account_and_to_another_invoice(self):
        first = self.make_sale()
        second = self.make_sale()
        payment = self.receive(first, 10000)
        self.edit(payment, invoice="")
        payment.refresh_from_db()
        self.assertIsNone(payment.sale_id)
        self.assertEqual(payment.customer, self.customer)
        self.assertEqual(self.due(), Decimal("70000"))

        self.edit(payment, invoice=str(second.id), reason="Was for the second truck")
        payment.refresh_from_db()
        self.assertEqual(payment.sale, second)
        rows = {r["sale"].id: r for r in customer_statement(self.company, self.customer)["rows"]}
        self.assertEqual(rows[second.id]["direct_paid"], Decimal("10000"))
        self.assertEqual(PaymentAudit.objects.filter(payment_ref=payment.id).count(), 2)

    def test_delete_needs_confirmation_and_reason_and_restores_the_balance(self):
        sale = self.make_sale()
        payment = self.receive(sale, 10000)

        confirm = self.client.get(reverse("delete_payment", args=[payment.id]))
        self.assertEqual(confirm.status_code, 200)
        self.assertTrue(Payment.objects.filter(id=payment.id).exists())

        self.client.post(reverse("delete_payment", args=[payment.id]), {"reason": ""})
        self.assertTrue(Payment.objects.filter(id=payment.id).exists())

        response = self.client.post(reverse("delete_payment", args=[payment.id]), {"reason": "Cheque bounced"})
        self.assertRedirects(response, reverse("sale_detail", args=[sale.id]))
        self.assertFalse(Payment.objects.filter(id=payment.id).exists())
        self.assertEqual(self.due(), Decimal("40000"))
        audit = PaymentAudit.objects.get(payment_ref=payment.id)
        self.assertEqual(audit.action, PaymentAudit.ACTION_DELETE)
        self.assertEqual(audit.before["amount"], "10000.00")
        self.assertIsNone(audit.payment)
        self.assertEqual(audit.sale, sale)
        self.assertContains(self.client.get(reverse("sale_detail", args=[sale.id])), "Cheque bounced")

    def test_supplier_payment_made_with_the_bill_can_be_corrected(self):
        purchase = self.make_purchase(amount_paid_now="5000", payment_mode="Cash")
        payment = Payment.objects.get(purchase=purchase)
        total = purchase.total_amount
        self.assertEqual(mill_statement(self.company, self.supplier)["total_due"], total - 5000)

        self.edit(payment, amount="6000")
        self.assertEqual(mill_statement(self.company, self.supplier)["total_due"], total - 6000)
        self.edit(payment, invoice="", reason="Paid to the mill in general")
        payment.refresh_from_db()
        self.assertIsNone(payment.purchase_id)
        self.assertEqual(payment.mill, self.supplier)

        self.client.post(reverse("delete_payment", args=[payment.id]), {"reason": "Never paid"})
        self.assertEqual(mill_statement(self.company, self.supplier)["total_due"], total)
        self.assertEqual(PaymentAudit.objects.filter(mill=self.supplier).count(), 3)

    def test_broker_commission_payment_can_be_corrected(self):
        payment = Payment.objects.create(company=self.company, related_type="broker", broker=self.broker,
                                         amount=500, payment_mode="Cash", payment_date=self.today)
        self.edit(payment, amount="300", invoice="")
        self.assertEqual(broker_statement(self.company, self.broker)["paid"], Decimal("300"))
        self.client.post(reverse("delete_payment", args=[payment.id]), {"reason": "Wrong broker"})
        self.assertEqual(broker_statement(self.company, self.broker)["paid"], Decimal("0"))
        self.assertEqual(PaymentAudit.objects.filter(broker=self.broker).count(), 2)

    def test_money_received_with_the_invoice_can_be_corrected(self):
        sale = self.make_sale(advance_received="5000", advance_mode="Cash")
        self.assertEqual(self.due(), Decimal("35000"))

        self.client.post(reverse("edit_sale_advance", args=[sale.id]),
                         {"amount": "3000", "payment_mode": "UPI", "reason": "Only 3000 came"})
        sale.refresh_from_db()
        self.assertEqual(sale.advance_received, Decimal("3000"))
        self.assertEqual(sale.balance_amount, Decimal("37000"))
        self.assertEqual(self.due(), Decimal("37000"))

        self.client.post(reverse("edit_sale_advance", args=[sale.id]), {"remove": "1", "reason": "Nothing came"})
        sale.refresh_from_db()
        self.assertEqual(sale.advance_received, Decimal("0"))
        self.assertEqual(sale.balance_amount, Decimal("40000"))
        self.assertEqual(self.due(), Decimal("40000"))
        audits = PaymentAudit.objects.filter(sale=sale, kind=PaymentAudit.KIND_SALE_ADVANCE).order_by("id")
        self.assertEqual([a.action for a in audits], ["edit", "delete"])
        self.assertEqual(audits[0].before["amount"], "5000.00")

    def test_staff_cannot_correct_and_sees_no_buttons(self):
        sale = self.make_sale()
        payment = self.receive(sale, 10000)
        self.login_as("staff", "staff_user")

        page = self.client.get(reverse("sale_detail", args=[sale.id]))
        self.assertNotContains(page, reverse("edit_payment", args=[payment.id]))
        self.assertNotContains(page, reverse("delete_payment", args=[payment.id]))
        self.assertNotContains(page, reverse("cancel_sale", args=[sale.id]))

        self.assertRedirects(self.edit(payment, amount="1"), reverse("dashboard"), fetch_redirect_response=False)
        self.client.post(reverse("delete_payment", args=[payment.id]), {"reason": "Trying anyway"})
        self.client.post(reverse("cancel_sale", args=[sale.id]), {"reason": "Trying anyway"})
        self.assertEqual(self.client.get(reverse("payment_corrections_log")).status_code, 302)
        payment.refresh_from_db()
        sale.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("10000"))
        self.assertFalse(sale.is_cancelled)

    def test_manager_can_correct(self):
        sale = self.make_sale()
        payment = self.receive(sale, 10000)
        self.login_as("manager", "manager_user")
        self.assertContains(self.client.get(reverse("sale_detail", args=[sale.id])),
                            reverse("edit_payment", args=[payment.id]))
        self.edit(payment, amount="9000")
        payment.refresh_from_db()
        self.assertEqual(payment.amount, Decimal("9000"))

    def test_other_company_cannot_touch_payments_or_documents(self):
        sale = self.make_sale()
        payment = self.receive(sale, 10000)
        make_company("Other Traders", "other_user")
        self.client.logout()
        self.client.login(username="other_user", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("edit_payment", args=[payment.id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("delete_payment", args=[payment.id]),
                                          {"reason": "Not mine at all"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("cancel_sale", args=[sale.id]),
                                          {"reason": "Not mine at all"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("cancel_purchase", args=[self.old_purchase.id]),
                                          {"reason": "Not mine at all"}).status_code, 404)
        self.assertTrue(Payment.objects.filter(id=payment.id).exists())
        self.assertFalse(Sale.objects.cancelled().exists())


# ==========================================================================
# Task 2 - cancelling a sale
# ==========================================================================

class SaleCancellationTests(Fixture):

    def cancel(self, sale, reason="Truck returned, wrong rice"):
        return self.client.post(reverse("cancel_sale", args=[sale.id]), {"reason": reason})

    def test_cancelled_sale_returns_stock_and_counts_nowhere(self):
        sale = self.make_sale(broker=self.broker.id, collect_from="customer", broker_commission_type="per_ton",
                              broker_commission_rate="100")
        self.assertEqual(self.stock(), Decimal("180"))
        self.assertEqual(broker_statement(self.company, self.broker)["earned"], Decimal("100"))
        kpis = period_kpis(self.company, self.today.replace(day=1), self.today)
        self.assertEqual(kpis["sales_count"], 1)

        confirm = self.client.get(reverse("cancel_sale", args=[sale.id]))
        self.assertEqual(confirm.status_code, 200)
        self.assertRedirects(self.cancel(sale), reverse("sale_detail", args=[sale.id]))
        sale.refresh_from_db()
        self.assertTrue(sale.is_cancelled)
        self.assertEqual(sale.cancelled_by, self.user)
        self.assertIsNotNone(sale.cancelled_at)

        # stock is back - the snapshot of the lots is kept on the cancellation
        self.assertEqual(self.stock(), Decimal("200"))
        self.assertFalse(SaleLot.objects.filter(sale=sale).exists())
        record = DocumentCancellation.objects.get(sale=sale)
        self.assertEqual(record.snapshot["lots"][0]["purchase_item"], self.old_lot.id)
        self.assertEqual(record.snapshot["lots"][0]["bag_count"], "20.000")
        self.assertEqual(stock_lots(self.company)[0].bags_left, Decimal("200"))

        # customer balance, broker commission, dashboard, register, profit, GST
        self.assertEqual(self.due(), Decimal("0"))
        self.assertEqual(customer_statement(self.company, self.customer)["rows"], [])
        self.assertEqual(customer_totals(self.company, [self.customer])[self.customer.id]["billed"], Decimal("0"))
        self.assertEqual(broker_statement(self.company, self.broker)["earned"], Decimal("0"))
        kpis = period_kpis(self.company, self.today.replace(day=1), self.today)
        self.assertEqual(kpis["sales_count"], 0)
        self.assertEqual(kpis["sales_total"], Decimal("0"))
        self.assertEqual(kpis["output_gst"], Decimal("0"))
        self.assertEqual(kpis["profit"], Decimal("0"))
        self.assertEqual(register_rows(self.company, Sale.objects.for_company(self.company)), [])
        register = self.client.get(reverse("trade_register"))
        self.assertEqual(register.context["totals"]["trucks"], 0)
        report = stock_report(self.company, self.today - timedelta(days=30), self.today)
        self.assertEqual(report["totals"]["sold"], Decimal("0"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)

        # still listed, with the badge and the reason; filters work
        listing = self.client.get(reverse("sale_list"))
        self.assertContains(listing, sale.invoice_no)
        self.assertContains(listing, "Cancelled")
        self.assertEqual(listing.context["total_value"], Decimal("0"))
        self.assertEqual(len(self.client.get(reverse("sale_list"), {"doc_status": "active"}).context["sales"]), 0)
        self.assertEqual(len(self.client.get(reverse("sale_list"), {"doc_status": "cancelled"}).context["sales"]), 1)
        page = self.client.get(reverse("sale_detail", args=[sale.id]))
        self.assertContains(page, "CANCELLED")
        self.assertContains(page, "Truck returned, wrong rice")
        pdf = self.client.get(reverse("sale_invoice_pdf", args=[sale.id]))
        self.assertEqual(pdf.status_code, 200)

    def test_fifo_can_sell_the_returned_bags_again(self):
        sale = self.make_sale(**{"items-0-bag_count": "200"})
        self.assertEqual(self.stock(), Decimal("0"))
        self.cancel(sale)
        again = self.make_sale(**{"items-0-bag_count": "200"})
        self.assertEqual(SaleLot.objects.get(sale=again).purchase_item, self.old_lot)
        self.assertEqual(self.stock(), Decimal("0"))

    def test_money_received_is_kept_on_account(self):
        sale = self.make_sale(advance_received="5000", advance_mode="Cash")
        payment = self.receive(sale, 10000)
        page = self.client.get(reverse("cancel_sale", args=[sale.id]))
        self.assertContains(page, "not lost")

        self.cancel(sale)
        payment.refresh_from_db()
        self.assertIsNone(payment.sale_id)
        self.assertEqual(payment.customer, self.customer)
        advance = Payment.objects.get(customer=self.customer, amount=5000)
        self.assertIsNone(advance.sale_id)
        self.assertEqual(advance.payment_date, sale.sale_date)
        statement = customer_statement(self.company, self.customer)
        self.assertEqual(statement["total_due"], Decimal("0"))
        self.assertEqual(statement["advance"], Decimal("15000"))
        self.assertEqual(PaymentAudit.objects.filter(sale=sale).count(), 2)

        # the credit is applied to the customer's next invoice
        self.make_sale()
        self.assertEqual(self.due(), Decimal("25000"))

    def test_broker_collected_sale_money_stays_with_the_broker(self):
        sale = self.make_sale(broker=self.broker.id, collect_from="broker", broker_commission_type="per_ton",
                              broker_commission_rate="100")
        payment = self.receive(sale, 1000)
        self.assertEqual(payment.broker, self.broker)
        self.cancel(sale)
        payment.refresh_from_db()
        self.assertIsNone(payment.sale_id)
        self.assertEqual(payment.broker, self.broker)
        collections = broker_statement(self.company, self.broker)["collections"]
        self.assertEqual(collections["total_due"], Decimal("0"))
        self.assertEqual(collections["advance"], Decimal("1000"))

    def test_sale_without_a_customer_and_with_money_is_refused(self):
        sale = self.make_sale()
        Sale.objects.filter(id=sale.id).update(customer=None)
        Payment.objects.create(company=self.company, related_type="sale", sale=sale, amount=100,
                               payment_mode="Cash", payment_date=self.today)
        response = self.cancel(sale)
        self.assertEqual(response.status_code, 200)
        sale.refresh_from_db()
        self.assertFalse(sale.is_cancelled)

    def test_reason_is_mandatory(self):
        sale = self.make_sale()
        for reason in ("", "   ", "abc"):
            self.assertEqual(self.cancel(sale, reason).status_code, 200)
            sale.refresh_from_db()
            self.assertFalse(sale.is_cancelled)
        self.assertEqual(self.stock(), Decimal("180"))

    def test_cancelled_sale_cannot_be_edited_paid_or_settled(self):
        sale = self.make_sale()
        self.cancel(sale)
        self.assertRedirects(self.client.get(reverse("edit_sale", args=[sale.id])),
                             reverse("sale_detail", args=[sale.id]))
        self.client.post(reverse("edit_sale", args=[sale.id]), self.sale_post(**{"items-0-bag_count": "5"}))
        self.assertRedirects(self.client.post(reverse("add_sale_payment", args=[sale.id]), {
            "amount": "100", "payment_mode": "Cash", "payment_date": self.today.isoformat()}),
            reverse("sale_detail", args=[sale.id]))
        self.assertRedirects(self.client.get(reverse("settle_sale", args=[sale.id])),
                             reverse("sale_detail", args=[sale.id]))
        sale.refresh_from_db()
        self.assertEqual(sale.total_bags, Decimal("20"))
        self.assertFalse(Payment.objects.filter(sale=sale).exists())
        self.assertEqual(self.stock(), Decimal("200"))
        # cancelling twice does nothing
        self.cancel(sale, "Second time")
        self.assertEqual(DocumentCancellation.objects.filter(sale=sale).count(), 1)

    def test_invoice_number_is_never_reused(self):
        first = self.make_sale()
        number = first.invoice_no
        self.cancel(first)
        second = self.make_sale()
        first.refresh_from_db()
        self.assertEqual(first.invoice_no, number)
        self.assertNotEqual(second.invoice_no, number)
        self.assertGreater(second.invoice_no, number)


# ==========================================================================
# Task 2 - cancelling a purchase
# ==========================================================================

class PurchaseCancellationTests(Fixture):

    def cancel(self, purchase, reason="Supplier took the goods back"):
        return self.client.post(reverse("cancel_purchase", args=[purchase.id]), {"reason": reason})

    def test_refused_while_its_goods_are_sold(self):
        purchase = self.make_purchase()
        lot = purchase.purchaseitem_set.get()
        sale = self.make_sale(**{"items-0-purchase_item": str(lot.id), "items-0-bag_count": "10"})
        response = self.cancel(purchase)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, sale.invoice_no)
        purchase.refresh_from_db()
        self.assertFalse(purchase.is_cancelled)

        # once that sale is cancelled, the bill can be cancelled
        self.client.post(reverse("cancel_sale", args=[sale.id]), {"reason": "Sale undone first"})
        self.assertRedirects(self.cancel(purchase), reverse("purchase_detail", args=[purchase.id]))

    def test_refused_while_its_goods_are_used_in_production(self):
        purchase = self.make_purchase()
        lot = purchase.purchaseitem_set.get()
        StockConsumption.objects.create(company=self.company, purchase_item=lot, product=self.rice, bag_weight=50,
                                        bag_count=5, total_kg=250, date=self.today, reference="PRD-2026-0007",
                                        source_id=7)
        response = self.cancel(purchase)
        self.assertContains(response, "PRD-2026-0007")
        purchase.refresh_from_db()
        self.assertFalse(purchase.is_cancelled)

    def test_cancel_removes_stock_and_supplier_balance(self):
        purchase = self.make_purchase(amount_paid_now="5000", payment_mode="Cash")
        self.assertEqual(self.stock(), Decimal("300"))
        start = self.today - timedelta(days=1)
        kpis = period_kpis(self.company, start, self.today)
        self.assertEqual(kpis["purchases_count"], 1)
        self.assertGreater(kpis["input_gst"], 0)

        self.cancel(purchase)
        purchase.refresh_from_db()
        self.assertTrue(purchase.is_cancelled)
        self.assertEqual(self.stock(), Decimal("200"))
        self.assertNotIn(purchase.purchaseitem_set.get().id, [lot.id for lot in stock_lots(self.company)])
        report = stock_report(self.company, self.today - timedelta(days=30), self.today)
        self.assertEqual(report["totals"]["purchased"], Decimal("200"))

        statement = mill_statement(self.company, self.supplier)
        self.assertEqual(statement["total_purchased"], Decimal("0"))
        self.assertEqual(statement["total_due"], Decimal("0"))
        self.assertEqual(statement["advance"], Decimal("5000"))      # the payment stays, as an advance
        payment = Payment.objects.get(mill=self.supplier)
        self.assertIsNone(payment.purchase_id)
        kpis = period_kpis(self.company, start, self.today)
        self.assertEqual(kpis["purchases_count"], 0)
        self.assertEqual(kpis["input_gst"], Decimal("0"))

        mills = self.client.get(reverse("mill_list"))
        self.assertEqual(mills.status_code, 200)
        listing = self.client.get(reverse("purchase_list"))
        self.assertContains(listing, "Cancelled")
        self.assertEqual(listing.context["total_value"], Decimal("0"))
        self.assertEqual(len(self.client.get(reverse("purchase_list"), {"doc_status": "cancelled"})
                             .context["purchases"]), 1)
        self.assertContains(self.client.get(reverse("purchase_detail", args=[purchase.id])),
                            "Supplier took the goods back")
        # FIFO cannot sell from it
        response = self.client.post(reverse("add_sale"), self.sale_post(**{"items-0-bag_count": "250"}))
        self.assertEqual(response.status_code, 200)

    def test_cancelled_bill_cannot_be_edited_or_paid(self):
        purchase = self.make_purchase()
        self.cancel(purchase)
        self.assertRedirects(self.client.get(reverse("edit_purchase", args=[purchase.id])),
                             reverse("purchase_detail", args=[purchase.id]))
        self.assertRedirects(self.client.post(reverse("add_purchase_payment", args=[purchase.id]), {
            "amount": "100", "payment_mode": "Cash", "payment_date": self.today.isoformat()}),
            reverse("purchase_detail", args=[purchase.id]))
        self.client.post(reverse("add_purchase_expense", args=[purchase.id]), {"amount": "100"})
        self.assertFalse(Payment.objects.filter(purchase=purchase).exists())
        self.assertFalse(purchase.expenses.exists())

    def test_reason_is_mandatory_and_staff_cannot_cancel(self):
        purchase = self.make_purchase()
        self.cancel(purchase, "no")
        purchase.refresh_from_db()
        self.assertFalse(purchase.is_cancelled)
        self.login_as("staff", "staff_two")
        self.cancel(purchase)
        purchase.refresh_from_db()
        self.assertFalse(purchase.is_cancelled)

    def test_production_entries_cannot_be_cancelled_here(self):
        from core.services import cancellation

        internal = Mill.all_objects.create(company=self.company, mill_name="Own production", mobile="0",
                                           is_internal=True)
        produced = Purchase.all_objects.create(company=self.company, mill=internal, invoice_no="PRD-1",
                                               total_amount=0, purchase_date=self.today, source="production")
        self.assertEqual(self.cancel(produced).status_code, 404)
        with self.assertRaises(cancellation.CancelError):
            cancellation.cancel_purchase(self.company, produced.id, self.user, "Trying the service")


# ==========================================================================
# API
# ==========================================================================

class CorrectionApiTests(Fixture):

    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def test_edit_and_delete_a_payment(self):
        sale = self.make_sale()
        payment = self.receive(sale, 10000)
        url = reverse("api:payment-detail", args=[payment.id])

        self.assertEqual(self.api.patch(url, {"amount": "12000"}, format="json").status_code, 400)   # no reason
        response = self.api.patch(url, {"amount": "12000", "reason": "Typed 10000 by mistake"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["amount"], "12000.00")
        self.assertEqual(self.due(), Decimal("28000"))
        bad = self.api.patch(url, {"payment_date": (self.today + timedelta(days=3)).isoformat(),
                                   "reason": "Future date test"}, format="json")
        self.assertEqual(bad.status_code, 400)

        history = self.api.get(reverse("api:payment-history", args=[payment.id]))
        self.assertEqual(len(history.data), 1)
        self.assertEqual(history.data[0]["before"]["amount"], "10000.00")

        self.assertEqual(self.api.delete(url).status_code, 400)                                   # no reason
        self.assertEqual(self.api.delete(url, {"reason": "Cheque bounced"}, format="json").status_code, 204)
        self.assertEqual(self.due(), Decimal("40000"))
        corrections = self.api.get(reverse("api:payment-corrections"), {"customer": self.customer.id})
        self.assertEqual([row["action"] for row in corrections.data], ["delete", "edit"])

    def test_staff_cannot_correct_or_cancel_through_the_api(self):
        sale = self.make_sale()
        payment = self.receive(sale, 10000)
        staff = User.objects.create_user(username="api_staff", password=PASSWORD)
        UserProfile.objects.create(user=staff, company=self.company, role="staff")
        self.api.force_authenticate(staff)
        url = reverse("api:payment-detail", args=[payment.id])
        self.assertEqual(self.api.patch(url, {"amount": "1", "reason": "staff try"}, format="json").status_code, 403)
        self.assertEqual(self.api.delete(url, {"reason": "staff try"}, format="json").status_code, 403)
        self.assertEqual(self.api.post(reverse("api:sale-cancel", args=[sale.id]),
                                       {"reason": "staff try"}, format="json").status_code, 403)
        self.assertEqual(self.api.get(reverse("api:payment-corrections")).status_code, 403)

    def test_cancel_sale_and_purchase(self):
        sale = self.make_sale()
        self.assertEqual(self.api.post(reverse("api:sale-cancel", args=[sale.id]), {"reason": "x"},
                                       format="json").status_code, 400)
        response = self.api.post(reverse("api:sale-cancel", args=[sale.id]), {"reason": "Order cancelled"},
                                 format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data["status"], "cancelled")
        self.assertEqual(response.data["cancel_reason"], "Order cancelled")
        self.assertEqual(self.stock(), Decimal("200"))
        self.assertEqual(len(self.api.get(reverse("api:sale-list"), {"status": "cancelled"}).data["results"]), 1)
        self.assertEqual(len(self.api.get(reverse("api:sale-list"), {"status": "active"}).data["results"]), 0)
        refused = self.api.post(reverse("api:payment-list"), {
            "related_type": "sale", "sale": sale.id, "amount": "100", "payment_mode": "Cash",
            "payment_date": self.today.isoformat()}, format="json")
        self.assertEqual(refused.status_code, 400)
        summary = self.api.get(reverse("api:summary_report"))
        self.assertEqual(summary.data["sales_count"], 0)

        purchase = self.make_purchase()
        lot = purchase.purchaseitem_set.get()
        self.make_sale(**{"items-0-purchase_item": str(lot.id), "items-0-bag_count": "1"})
        blocked = self.api.post(reverse("api:purchase-cancel", args=[purchase.id]), {"reason": "Goods returned"},
                                format="json")
        self.assertEqual(blocked.status_code, 400)
        self.assertTrue(blocked.data["blockers"])

    def test_other_company_gets_404(self):
        sale = self.make_sale()
        payment = self.receive(sale, 10000)
        _company, other = make_company("Other Traders", "other_api")
        self.api.force_authenticate(other)
        self.assertEqual(self.api.patch(reverse("api:payment-detail", args=[payment.id]),
                                        {"amount": "1", "reason": "not mine"}, format="json").status_code, 404)
        self.assertEqual(self.api.post(reverse("api:sale-cancel", args=[sale.id]), {"reason": "not mine"},
                                       format="json").status_code, 404)
