"""
Production / manufacturing: costing maths, the batch engine (stock, FIFO,
cost of outputs), selling production output through the existing sale flow,
packing, cancelling, screens, reports, API, roles and company isolation, and
the promise that production never shows up as a supplier purchase.
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import (
    Customer, Mill, Product, ProductCategory, Purchase, PurchaseItem, Sale, SaleLot, StockConsumption, Unit,
    UserProfile, Warehouse,
)
from core.services.catalog import seed_company_catalog
from core.services.dashboard import stock_overview
from core.services.sale_service import product_stock, stock_lots
from core.services.stock_report import stock_report
from core.tests import make_company
from production.models import (
    BatchExpense, BatchInput, BatchOutput, ProductionBatch, ProductionRecipe, RecipeExpense, RecipeInput,
    RecipeOutput,
)
from production.services import costing
from production.services.engine import ProductionError, cancel_batch, complete_batch, next_batch_no

D = Decimal


# --------------------------------------------------------------------------
# Pure costing
# --------------------------------------------------------------------------

class CostingTests(TestCase):

    def lines(self):
        return [
            {"name": "Rice", "role": "main", "qty": D("6700"), "base_qty": D("6700"), "market_value": D("40")},
            {"name": "Broken", "role": "by", "qty": D("1000"), "base_qty": D("1000"), "market_value": D("20")},
            {"name": "Bran", "role": "by", "qty": D("800"), "base_qty": D("800"), "market_value": D("15")},
            {"name": "Husk", "role": "by", "qty": D("1300"), "base_qty": D("1300"), "market_value": D("3")},
        ]

    def test_physical_with_exact_rounding(self):
        result = costing.allocate(D("218000"), self.lines(), costing.PHYSICAL)
        # 149040.816 / 22244.898 / 17795.918 / 28918.367 -> rounding leaves +0.01, taken off rice.
        self.assertEqual(result, [D("149040.81"), D("22244.90"), D("17795.92"), D("28918.37")])
        self.assertEqual(sum(result), D("218000.00"))

    def test_sales_value(self):
        # values: 268000, 20000, 12000, 3900 = 303900
        result = costing.allocate(D("218000"), self.lines(), costing.SALES_VALUE)
        self.assertEqual(sum(result), D("218000.00"))
        self.assertEqual(result[1], D("14346.82"))        # 218000 x 20000 / 303900
        self.assertEqual(result[3], D("2797.63"))         # 218000 x 3900 / 303900

    def test_nrv(self):
        result = costing.allocate(D("218000"), self.lines(), costing.NRV)
        self.assertEqual(result[1:], [D("20000.00"), D("12000.00"), D("3900.00")])
        self.assertEqual(result[0], D("182100.00"))        # the rest to the main product
        self.assertEqual(sum(result), D("218000.00"))

    def test_nrv_by_products_worth_more_than_cost(self):
        result = costing.allocate(D("10000"), self.lines(), costing.NRV)
        self.assertEqual(result[0], D("0.00"))
        self.assertEqual(sum(result), D("10000.00"))

    def test_nrv_needs_main_and_values(self):
        lines = self.lines()
        for line in lines:
            line["role"] = "by"
        with self.assertRaises(costing.CostingError):
            costing.allocate(D("100"), lines, costing.NRV)
        lines = self.lines()
        lines[2]["market_value"] = None
        with self.assertRaises(costing.CostingError):
            costing.allocate(D("100"), lines, costing.NRV)

    def test_fixed(self):
        lines = self.lines()
        for line, percent in zip(lines, ["70", "15", "10", "5"]):
            line["fixed_percent"] = D(percent)
        self.assertEqual(costing.allocate(D("1000"), lines, costing.FIXED),
                         [D("700.00"), D("150.00"), D("100.00"), D("50.00")])
        lines[3]["fixed_percent"] = D("6")
        with self.assertRaisesMessage(costing.CostingError, "must add up to 100"):
            costing.allocate(D("1000"), lines, costing.FIXED)

    def test_rounding_three_way(self):
        lines = [{"name": n, "role": "main", "qty": D(1), "base_qty": D(1)} for n in "abc"]
        result = costing.allocate(D("100"), lines, costing.PHYSICAL)
        self.assertEqual(sum(result), D("100.00"))
        self.assertEqual(sorted(result), [D("33.33"), D("33.33"), D("33.34")])

    def test_physical_needs_comparable_units(self):
        lines = self.lines()
        lines[3]["base_qty"] = None
        with self.assertRaises(costing.CostingError):
            costing.allocate(D("100"), lines, costing.PHYSICAL)

    def test_balance(self):
        figures = costing.balance(D("10000"), [D("6700"), D("1000"), D("800"), D("1300")], D("50"))
        self.assertEqual(figures["output"], D("9800"))
        self.assertEqual(figures["loss"], D("200"))
        self.assertEqual(figures["unrecorded_loss"], D("150"))
        self.assertEqual(figures["yield_percent"], D("98.00"))
        self.assertEqual(figures["loss_percent"], D("2.00"))
        self.assertEqual(figures["output_yields"], [D("67.00"), D("10.00"), D("8.00"), D("13.00")])


# --------------------------------------------------------------------------
# A rice mill, used by the engine / screen / report tests
# --------------------------------------------------------------------------

class MillSetup:

    password = "TestPass#2026"

    def setUp(self):
        self.company, self.owner = make_company("Annapurna Rice Mill", "mill_owner")
        self.company.state = "Bihar"
        self.company.save()
        self.client.login(username="mill_owner", password=self.password)
        self.units = seed_company_catalog(self.company)
        self.kg, self.bag, self.pcs, self.qtl = (self.units["Kilogram"], self.units["Bag"], self.units["Piece"],
                                                 self.units["Quintal"])
        cat = ProductCategory.objects.create(company=self.company, name="Mill")

        def product(name, kind, unit=None, rate_unit=None, size=50, gst=0):
            return Product.objects.create(
                company=self.company, name=name, kind=kind, category=cat, unit=unit or self.bag,
                rate_unit=rate_unit or self.kg, default_pack_size=size, gst_percent=gst,
            )

        self.paddy = product("Paddy", Product.RAW)
        self.rice = product("Rice", Product.FINISHED, gst=5)
        self.broken = product("Broken rice", Product.BYPRODUCT)
        self.bran = product("Rice bran", Product.BYPRODUCT)
        self.husk = product("Husk", Product.BYPRODUCT)
        self.empty_bag = product("Empty bag 50 kg", Product.PACKAGING, unit=self.pcs, rate_unit=self.pcs, size=1)
        self.bulk_rice = product("Rice (loose)", Product.FINISHED, unit=self.kg, rate_unit=self.kg, size=1)

        self.mill = Mill.objects.create(company=self.company, mill_name="Kisan Paddy Supply", mobile="9876543210")
        self.customer = Customer.objects.create(company=self.company, customer_name="Ram Traders", state="Bihar")
        today = timezone.localdate()
        self.today = today
        self._n = 0
        # Paddy: 100 bags x 50 kg @ 20 (older), then 120 bags x 50 kg @ 22.
        self.lot1 = self.buy(self.paddy, today - timedelta(days=20), 50, 100, "20")
        self.lot2 = self.buy(self.paddy, today - timedelta(days=10), 50, 120, "22")

    def buy(self, product, when, size, packs, rate, company=None, mill=None):
        self._n += 1
        purchase = Purchase.objects.create(
            company=company or self.company, mill=mill or self.mill, invoice_no=f"P-{self._n}",
            purchase_date=when, total_amount=0, tax_type="none",
        )
        item = PurchaseItem(purchase=purchase, product=product, bag_weight=size, bag_count=packs,
                            purchase_price=D(rate))
        item.compute()
        item.save()
        purchase.goods_amount = purchase.taxable_amount = item.taxable_amount
        purchase.total_amount = item.line_total
        purchase.save()
        return item

    def milling_batch(self, method="physical", rice_qty="6700", status=ProductionBatch.DRAFT, **extra):
        batch = ProductionBatch.objects.create(
            company=self.company, batch_no=next_batch_no(self.company, self.today), date=self.today,
            allocation_method=method, status=status, created_by=self.owner, **extra,
        )
        BatchInput.objects.create(batch=batch, product=self.paddy, quantity=D("10000"), unit=self.kg)
        for product, qty, role, value in (
            (self.rice, rice_qty, "main", "40"), (self.broken, "1000", "by", "20"),
            (self.bran, "800", "by", "15"), (self.husk, "1300", "by", "3"),
        ):
            BatchOutput.objects.create(batch=batch, product=product, quantity=D(qty), unit=self.kg,
                                       role=role, pack_size=50, market_value=D(value))
        BatchExpense.objects.create(batch=batch, head="labour", amount=D("5000"))
        BatchExpense.objects.create(batch=batch, head="electricity", amount=D("3000"))
        return batch

    def stock(self, product, size=50):
        return D(product_stock(self.company).get((product.id, D(size)), 0))

    def sale_post(self, product, packs, size=50, rate="40", lot=""):
        return {
            "customer": self.customer.id, "sale_date": self.today.isoformat(), "due_date": "",
            "tax_type": "none", "broker": "", "broker_commission_type": "per_bag",
            "broker_commission_rate": "", "vehicle_number": "br01ab1234", "driver_name": "Raju",
            "driver_mobile": "", "transporter_name": "", "transport_rate_per_ton": "0",
            "transport_paid_by_dealer": "0", "transport_paid_by_customer": "0", "advance_received": "",
            "advance_mode": "", "notes": "",
            "items-TOTAL_FORMS": "1", "items-INITIAL_FORMS": "0", "items-MIN_NUM_FORMS": "0",
            "items-MAX_NUM_FORMS": "1000",
            "items-0-product": product.id, "items-0-bag_weight": str(size), "items-0-bag_count": str(packs),
            "items-0-rate_per_kg": rate, "items-0-gst_percent": "0", "items-0-purchase_item": lot,
        }

    def sell(self, product, packs, size=50, rate="40", lot=""):
        before = set(Sale.objects.values_list("id", flat=True))
        response = self.client.post(reverse("add_sale"), self.sale_post(product, packs, size, rate, lot))
        return response, Sale.objects.exclude(id__in=before).first()


class EngineTests(MillSetup, TestCase):

    def test_batch_numbers_are_yearly(self):
        first = next_batch_no(self.company, self.today)
        second = next_batch_no(self.company, self.today)
        self.assertRegex(first, r"^PRD-\d{4}-0001$")
        self.assertTrue(second.endswith("-0002"))
        other, _user = make_company("Other mill", "other_mill_no")
        self.assertTrue(next_batch_no(other, self.today).endswith("-0001"))

    def test_complete_milling_batch(self):
        batch = complete_batch(self.milling_batch(), self.owner)
        self.assertEqual(batch.status, ProductionBatch.COMPLETED)

        # FIFO: all 100 bags of lot 1 (20/kg), then 100 of lot 2's 120 (22/kg).
        rows = list(StockConsumption.objects.filter(source_id=batch.id).order_by("id"))
        self.assertEqual([(r.purchase_item_id, r.bag_count) for r in rows],
                         [(self.lot1.id, D("100")), (self.lot2.id, D("100"))])
        self.assertEqual(batch.material_cost, D("210000.00"))
        self.assertEqual(batch.expense_total, D("8000.00"))
        self.assertEqual(batch.total_cost, D("218000.00"))

        # Yield and loss.
        self.assertEqual(batch.input_qty, D("10000"))
        self.assertEqual(batch.output_qty, D("9800"))
        self.assertEqual(batch.loss_qty, D("200"))
        self.assertEqual(batch.yield_percent, D("98"))
        self.assertEqual(batch.loss_percent, D("2"))

        outputs = {o.product_id: o for o in batch.outputs.all()}
        self.assertEqual(outputs[self.rice.id].allocated_cost, D("149040.81"))
        self.assertEqual(sum(o.allocated_cost for o in outputs.values()), D("218000.00"))
        self.assertEqual(outputs[self.rice.id].packs, D("134"))
        self.assertEqual(outputs[self.husk.id].cost_per_unit, D("22.2449"))

        # Stock: paddy 20 bags left (all in lot 2); outputs are lots of their own.
        self.assertEqual(self.stock(self.paddy), D("20"))
        self.assertEqual(self.stock(self.rice), D("134"))
        self.assertEqual(self.stock(self.broken), D("20"))
        lots = {lot.id: lot.bags_left for lot in stock_lots(self.company)}
        self.assertNotIn(self.lot1.id, lots)
        self.assertEqual(lots[self.lot2.id], D("20"))
        self.assertEqual(lots[outputs[self.rice.id].lot_id], D("134"))

        # Stock report, dashboard and product stock agree.
        report = stock_report(self.company, self.today - timedelta(days=60), self.today)
        rows_by = {(r["product_id"], r["pack_size"]): r for r in report["rows"]}
        paddy = rows_by[(self.paddy.id, D(50))]
        self.assertEqual((paddy["purchased"], paddy["consumed"], paddy["closing"]), (D("220"), D("200"), D("20")))
        rice = rows_by[(self.rice.id, D(50))]
        self.assertEqual((rice["purchased"], rice["produced"], rice["closing"]), (D("0"), D("134"), D("134")))
        self.assertTrue(report["has_production"])
        self.assertEqual(rice["avg_cost"], D("22.24"))
        overview = stock_overview(self.company)
        dash = {(r["product"].id, r["bag_weight"]): r["bags"] for r in overview["rows"]}
        self.assertEqual(dash[(self.paddy.id, D(50))], D("20"))
        self.assertEqual(dash[(self.rice.id, D(50))], D("134"))
        self.assertEqual(report["totals"]["value"], overview["total_value"])

        # Audit trail.
        self.assertEqual(list(batch.events.values_list("action", flat=True)), ["completed"])

    def test_chosen_lot_and_quintal_input(self):
        batch = self.milling_batch()
        line = batch.inputs.get()
        line.quantity, line.unit, line.lot = D("100"), self.qtl, self.lot2     # 100 quintal = 10,000 kg
        line.save()
        with self.assertRaises(ProductionError):       # lot 2 has only 6,000 kg
            complete_batch(batch, self.owner)
        line.quantity = D("50")
        line.save()
        for output, qty in zip(batch.outputs.order_by("id"), ["3350", "500", "400", "650"]):
            output.quantity = D(qty)
            output.save()
        complete_batch(batch, self.owner)
        rows = list(StockConsumption.objects.filter(source_id=batch.id))
        self.assertEqual([(r.purchase_item_id, r.bag_count, r.total_kg) for r in rows],
                         [(self.lot2.id, D("100"), D("5000"))])

    def test_bags_as_input_unit(self):
        batch = self.milling_batch()
        line = batch.inputs.get()
        line.quantity, line.unit, line.pack_size = D("200"), self.bag, D("50")
        line.save()
        complete_batch(batch, self.owner)
        self.assertEqual(batch.inputs.get().rate_qty, D("10000"))

    def test_not_enough_stock_is_refused_and_nothing_changes(self):
        batch = self.milling_batch()
        line = batch.inputs.get()
        line.quantity = D("12000")
        line.save()
        with self.assertRaisesMessage(ProductionError, "only 11000"):
            complete_batch(batch, self.owner)
        batch.refresh_from_db()
        self.assertEqual(batch.status, ProductionBatch.DRAFT)
        self.assertFalse(StockConsumption.objects.exists())
        self.assertFalse(Purchase.all_objects.filter(source="production").exists())
        self.assertEqual(self.stock(self.paddy), D("220"))

    def test_over_output_refused_unless_allowed(self):
        batch = self.milling_batch(rice_qty="7000")       # 7000+1000+800+1300 = 10,100 > 10,000
        with self.assertRaisesMessage(ProductionError, "more than the input"):
            complete_batch(batch, self.owner)
        batch.wastage_qty, batch.wastage_unit = D("250"), self.kg
        batch.save()
        batch2 = self.milling_batch(rice_qty="6800", wastage_qty=D("250"), wastage_unit=self.kg)
        with self.assertRaisesMessage(ProductionError, "more than the input"):   # 9,900 + 250 wastage
            complete_batch(batch2, self.owner)
        complete_batch(batch, self.owner, allow_over_output=True)

    def test_invalid_quantities_and_units(self):
        batch = self.milling_batch()
        output = batch.outputs.first()
        output.quantity = D("0")
        output.save()
        with self.assertRaisesMessage(ProductionError, "more than zero"):
            complete_batch(batch, self.owner)
        output.quantity, output.unit = D("6700"), self.units["Litre"]
        output.save()
        with self.assertRaisesMessage(ProductionError, "measure different things"):
            complete_batch(batch, self.owner)
        output.unit, output.quantity = self.kg, D("6710")          # not whole 50 kg packs (134.2 is fine)
        output.save()
        output.pack_size = D("30")                                  # 223.666.. packs
        output.save()
        with self.assertRaisesMessage(ProductionError, "whole number"):
            complete_batch(batch, self.owner)

    def test_each_allocation_method_sums_to_total(self):
        for method, extra in (("sales_value", None), ("nrv", None), ("fixed", ["70", "10", "8", "12"])):
            StockConsumption.objects.all().delete()
            batch = self.milling_batch(method=method)
            if extra:
                for output, percent in zip(batch.outputs.order_by("id"), extra):
                    output.fixed_percent = D(percent)
                    output.save()
            complete_batch(batch, self.owner)
            self.assertEqual(sum(o.allocated_cost for o in batch.outputs.all()), D("218000.00"), method)
            cancel_batch(batch, self.owner)
        batch = self.milling_batch(method="nrv")
        complete_batch(batch, self.owner)
        outputs = {o.product_id: o.allocated_cost for o in batch.outputs.all()}
        self.assertEqual(outputs[self.broken.id], D("20000.00"))
        self.assertEqual(outputs[self.rice.id], D("182100.00"))

    def test_outputs_sell_through_existing_sale_flow_with_production_cost(self):
        batch = complete_batch(self.milling_batch(), self.owner)
        rice_lot = batch.outputs.get(product=self.rice).lot
        response, sale = self.sell(self.rice, 8)
        self.assertEqual(response.status_code, 302)
        lots = list(sale.lots.all())
        self.assertEqual([(l.purchase_item_id, l.bag_count) for l in lots], [(rice_lot.id, D("8"))])
        # 400 kg at the production cost of 22.24/kg (149040.81 / 6700, to paise).
        self.assertEqual(lots[0].cost_per_kg, D("22.24"))
        self.assertEqual(lots[0].cost_amount, D("8896.00"))
        self.assertEqual(self.stock(self.rice), D("126"))

        from core.services.sale_service import sale_profit

        profit = sale_profit(sale)
        self.assertEqual(profit["goods_cost"], D("8896.00"))
        self.assertEqual(profit["profit"], D("16000.00") - D("8896.00"))

        # By-products sell from their own lots too, and more than produced is refused.
        response, husk_sale = self.sell(self.husk, 26, rate="3")
        self.assertEqual(husk_sale.lots.get().purchase_item, batch.outputs.get(product=self.husk).lot)
        response, nothing = self.sell(self.husk, 1, rate="3")
        self.assertIsNone(nothing)
        self.assertEqual(self.stock(self.husk), D("0"))

        # Consumed paddy is not for sale any more: 20 bags left, 21 refused.
        response, none = self.sell(self.paddy, 21)
        self.assertIsNone(none)
        response, paddy_sale = self.sell(self.paddy, 20)
        self.assertEqual(paddy_sale.lots.get().purchase_item, self.lot2)

    def test_sale_cannot_take_stock_a_batch_used(self):
        # Sell 150 of 220 paddy bags first; a 10,000 kg (200 bag) batch is then short.
        self.sell(self.paddy, 150)
        with self.assertRaises(ProductionError):
            complete_batch(self.milling_batch(), self.owner)

    def test_cancel_restores_stock_and_is_refused_once_sold(self):
        batch = complete_batch(self.milling_batch(), self.owner)
        cancel_batch(batch, self.owner, "wrong entry")
        batch.refresh_from_db()
        self.assertEqual(batch.status, ProductionBatch.CANCELLED)
        self.assertEqual(self.stock(self.paddy), D("220"))
        self.assertEqual(self.stock(self.rice), D("0"))
        self.assertFalse(Purchase.all_objects.filter(source="production").exists())
        self.assertEqual(list(batch.events.values_list("action", flat=True)), ["completed", "cancelled"])
        with self.assertRaises(ProductionError):
            cancel_batch(batch, self.owner)

        batch = complete_batch(self.milling_batch(), self.owner)
        self.sell(self.rice, 1)
        with self.assertRaisesMessage(ProductionError, "already been sold"):
            cancel_batch(batch, self.owner)
        self.assertEqual(self.stock(self.paddy), D("20"))

    def test_completed_batch_cannot_complete_again(self):
        batch = complete_batch(self.milling_batch(), self.owner)
        with self.assertRaises(ProductionError):
            complete_batch(batch, self.owner)

    def test_packing_1000_kg_into_20_bags(self):
        self.buy(self.bulk_rice, self.today - timedelta(days=3), 1, 1000, "30")
        self.buy(self.empty_bag, self.today - timedelta(days=3), 1, 50, "10")
        rice50 = self.rice
        batch = ProductionBatch.objects.create(
            company=self.company, batch_no=next_batch_no(self.company), date=self.today, batch_type="packing",
        )
        BatchInput.objects.create(batch=batch, product=self.bulk_rice, quantity=D("1000"), unit=self.kg)
        BatchInput.objects.create(batch=batch, product=self.empty_bag, quantity=D("20"), unit=self.pcs)
        BatchOutput.objects.create(batch=batch, product=rice50, quantity=D("20"), unit=self.bag, pack_size=50)
        BatchExpense.objects.create(batch=batch, head="packaging", amount=D("200"))
        complete_batch(batch, self.owner)

        output = batch.outputs.get()
        self.assertEqual((output.packs, output.rate_qty), (D("20"), D("1000")))
        # 30,000 rice + 20 bags x 10 + 200 packing = 30,400 -> 1,520 a bag, 30.40 a kg.
        self.assertEqual(output.allocated_cost, D("30400.00"))
        self.assertEqual(output.cost_per_unit * 50, D("1520.0000"))
        self.assertEqual(self.stock(self.empty_bag, 1), D("30"))
        self.assertEqual(self.stock(self.bulk_rice, 1), D("0"))
        self.assertEqual(self.stock(rice50), D("20"))
        batch.refresh_from_db()
        self.assertEqual(batch.loss_qty, D("0"))         # packaging is outside the mass balance

    def test_warehouse_limits_lots(self):
        godown = Warehouse.objects.create(company=self.company, name="Godown 2")
        batch = self.milling_batch(warehouse=godown)
        with self.assertRaisesMessage(ProductionError, "in Godown 2"):
            complete_batch(batch, self.owner)
        PurchaseItem.objects.filter(pk__in=[self.lot1.pk, self.lot2.pk]).update(warehouse=godown)
        complete_batch(batch, self.owner)
        self.assertEqual(batch.outputs.first().lot.warehouse, godown)


class NotAPurchaseTests(MillSetup, TestCase):
    """Production output is stock, never a supplier purchase or a payable."""

    def setUp(self):
        super().setUp()
        self.batch = complete_batch(self.milling_batch(), self.owner)
        self.internal = Purchase.all_objects.get(source="production")

    def test_hidden_from_purchase_and_supplier_screens(self):
        self.assertEqual(Purchase.objects.for_company(self.company).count(), 2)
        self.assertFalse(Mill.objects.for_company(self.company).filter(is_internal=True).exists())
        listing = self.client.get(reverse("purchase_list"))
        self.assertNotContains(listing, self.batch.batch_no)
        self.assertEqual(self.client.get(reverse("purchase_detail", args=[self.internal.id])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("mill_list")), "Own production")
        self.assertEqual(self.client.get(reverse("mill_report_detail", args=[self.internal.mill_id])).status_code,
                         404)

    def test_not_in_payables_dashboard_or_api(self):
        from core.services.dashboard import mill_dues
        from core.services.ledger import mill_statement

        dues = mill_dues(self.company)
        self.assertNotIn(self.internal.mill_id, [row["mill"].id for row in dues["rows"]])
        statement = mill_statement(self.company, self.mill)
        self.assertEqual(len(statement["rows"]), 2)
        api = APIClient()
        api.force_authenticate(self.owner)
        purchases = api.get("/api/v1/purchases/").json()
        results = purchases["results"] if isinstance(purchases, dict) else purchases
        self.assertEqual(len(results), 2)
        suppliers = api.get("/api/v1/suppliers/").json()
        results = suppliers["results"] if isinstance(suppliers, dict) else suppliers
        self.assertNotIn("Own production", [s.get("name") for s in results])
        payables = api.get("/api/v1/reports/payables/").json()
        self.assertNotIn("Own production", str(payables))
        self.assertEqual(api.get(f"/api/v1/purchases/{self.internal.id}/").status_code, 404)

    def test_period_purchase_total_excludes_production(self):
        from core.services.dashboard import period_kpis

        kpis = period_kpis(self.company, self.today - timedelta(days=60), self.today)
        self.assertEqual(kpis["purchases_total"], D("232000.00"))
        self.assertEqual(kpis["purchases_count"], 2)


# --------------------------------------------------------------------------
# Screens, roles, isolation
# --------------------------------------------------------------------------

def formset_data(prefix, rows):
    data = {f"{prefix}-TOTAL_FORMS": str(len(rows)), f"{prefix}-INITIAL_FORMS": "0",
            f"{prefix}-MIN_NUM_FORMS": "0", f"{prefix}-MAX_NUM_FORMS": "1000"}
    for index, row in enumerate(rows):
        for key, value in row.items():
            data[f"{prefix}-{index}-{key}"] = value
    return data


class ScreenTests(MillSetup, TestCase):

    def batch_post(self, **extra):
        data = {"date": self.today.isoformat(), "batch_type": "process", "recipe": "", "warehouse": "",
                "allocation_method": "physical", "wastage_qty": "", "wastage_unit": "", "wastage_note": "",
                "notes": ""}
        data.update(formset_data("inputs", [{"product": self.paddy.id, "quantity": "100", "unit": self.qtl.id,
                                             "pack_size": "", "lot": ""}]))
        data.update(formset_data("outputs", [
            {"product": p.id, "role": role, "quantity": q, "unit": self.kg.id, "pack_size": "50",
             "market_value": "", "fixed_percent": ""}
            for p, role, q in ((self.rice, "main", "6700"), (self.broken, "by", "1000"),
                               (self.bran, "by", "800"), (self.husk, "by", "1300"))]))
        data.update(formset_data("expenses", [{"head": "labour", "amount": "5000", "note": ""},
                                              {"head": "electricity", "amount": "3000", "note": ""}]))
        data.update(extra)
        return data

    def test_create_view_and_complete_batch(self):
        for name in ("batch_list", "batch_create", "recipe_list", "recipe_create", "warehouse_list", "reports"):
            self.assertEqual(self.client.get(reverse(f"production:{name}")).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("production:batch_create") + "?type=packing").status_code, 200)

        response = self.client.post(reverse("production:batch_create"), self.batch_post())
        self.assertEqual(response.status_code, 302)
        batch = ProductionBatch.objects.get(company=self.company)
        self.assertEqual(batch.status, "draft")
        self.assertEqual(batch.inputs.count(), 1)
        detail = self.client.get(reverse("production:batch_detail", args=[batch.id]))
        self.assertContains(detail, "218000.00")         # estimated cost from FIFO lots
        self.assertContains(detail, "149040.81")

        # Edit the draft: audit trail records it.
        post = self.batch_post(notes="second shift")
        post.update({"inputs-INITIAL_FORMS": "0"})
        batch.inputs.all().delete()
        batch.outputs.all().delete()
        batch.expenses.all().delete()
        self.client.post(reverse("production:batch_edit", args=[batch.id]), post)
        batch.refresh_from_db()
        self.assertEqual(batch.notes, "second shift")
        self.assertIn("edited", list(batch.events.values_list("action", flat=True)))

        self.client.post(reverse("production:batch_start", args=[batch.id]))
        batch.refresh_from_db()
        self.assertEqual(batch.status, "in_progress")
        response = self.client.post(reverse("production:batch_complete", args=[batch.id]))
        batch.refresh_from_db()
        self.assertEqual(batch.status, "completed")
        self.assertEqual(batch.total_cost, D("218000.00"))
        self.assertContains(self.client.get(reverse("production:batch_detail", args=[batch.id])), "98.00")
        # A completed batch cannot be edited.
        self.client.post(reverse("production:batch_edit", args=[batch.id]), self.batch_post(notes="x"))
        batch.refresh_from_db()
        self.assertEqual(batch.notes, "second shift")
        self.assertContains(self.client.get(reverse("production:batch_list") + "?status=completed"), batch.batch_no)

        self.client.post(reverse("production:batch_cancel", args=[batch.id]), {"reason": "test"})
        batch.refresh_from_db()
        self.assertEqual(batch.status, "cancelled")
        self.assertEqual(self.stock(self.paddy), D("220"))

    def test_recipe_crud_and_batch_from_recipe(self):
        data = {"name": "Paddy milling", "batch_type": "process", "batch_size": "1000", "batch_unit": self.kg.id,
                "allocation_method": "physical", "description": "", "is_active": "on"}
        data.update(formset_data("inputs", [{"product": self.paddy.id, "quantity": "1000", "unit": self.kg.id,
                                             "pack_size": ""}]))
        data.update(formset_data("outputs", [
            {"product": p.id, "role": r, "yield_percent": y, "quantity": "", "unit": "", "pack_size": "50",
             "market_value": "", "fixed_percent": ""}
            for p, r, y in ((self.rice, "main", "67"), (self.broken, "by", "10"), (self.bran, "by", "8"),
                            (self.husk, "by", "13"))]))
        data.update(formset_data("expenses", [{"head": "labour", "amount": "500", "note": ""}]))
        response = self.client.post(reverse("production:recipe_create"), data)
        self.assertEqual(response.status_code, 302)
        recipe = ProductionRecipe.objects.get(company=self.company)
        self.assertEqual(recipe.outputs.count(), 4)
        page = self.client.get(reverse("production:batch_create") + f"?recipe={recipe.id}&qty=10000")
        self.assertContains(page, 'value="6700.000"')
        self.assertContains(page, 'value="5000.00"')
        # Duplicate name refused; delete removes an unused recipe.
        self.assertContains(self.client.post(reverse("production:recipe_create"), {**data, "name": "paddy MILLING"}),
                            "already exists")
        self.client.post(reverse("production:recipe_delete", args=[recipe.id]))
        self.assertFalse(ProductionRecipe.objects.exists())

    def test_warehouses(self):
        self.client.post(reverse("production:warehouse_list"), {"wh-name": "Godown 2", "wh-code": "G2",
                                                                "wh-address": ""})
        self.assertTrue(Warehouse.objects.filter(company=self.company, name="Godown 2", is_active=True).exists())
        self.assertContains(self.client.post(reverse("production:warehouse_list"), {"wh-name": "godown 2"}),
                            "already exists")

    def test_staff_can_view_and_draft_but_not_complete(self):
        staff = User.objects.create_user(username="mill_staff", password=self.password)
        UserProfile.objects.create(user=staff, company=self.company, role="staff")
        self.client.logout()
        self.client.login(username="mill_staff", password=self.password)
        self.assertEqual(self.client.post(reverse("production:batch_create"), self.batch_post()).status_code, 302)
        batch = ProductionBatch.objects.get(company=self.company)
        self.client.post(reverse("production:batch_complete", args=[batch.id]))
        self.client.post(reverse("production:batch_create"), self.batch_post(complete="1"))
        self.assertFalse(ProductionBatch.objects.filter(status="completed").exists())
        self.client.post(reverse("production:batch_cancel", args=[batch.id]))
        self.client.post(reverse("production:batch_delete", args=[batch.id]))
        batch.refresh_from_db()
        self.assertEqual(batch.status, "draft")
        self.assertEqual(self.client.get(reverse("production:recipe_create")).status_code, 302)
        self.assertEqual(self.client.get(reverse("production:reports")).status_code, 200)
        self.assertEqual(self.client.get(reverse("production:reports") + "?export=pdf").status_code, 302)
        self.client.post(reverse("production:warehouse_list"), {"wh-name": "Staff godown"})
        self.assertFalse(Warehouse.objects.filter(name="Staff godown").exists())

    def test_company_isolation(self):
        batch = self.milling_batch()
        recipe = ProductionRecipe.objects.create(company=self.company, name="Mine")
        warehouse = Warehouse.default_for(self.company)
        other, _user = make_company("Rival Mill", "rival_owner")
        seed_company_catalog(other)
        self.client.logout()
        self.client.login(username="rival_owner", password=self.password)
        for name, args in (("batch_detail", [batch.id]), ("batch_edit", [batch.id]),
                           ("recipe_edit", [recipe.id]), ("warehouse_edit", [warehouse.id])):
            self.assertEqual(self.client.get(reverse(f"production:{name}", args=args)).status_code, 404, name)
        for name in ("batch_complete", "batch_cancel", "batch_delete", "batch_start"):
            self.assertEqual(self.client.post(reverse(f"production:{name}", args=[batch.id])).status_code, 404, name)
        self.assertNotContains(self.client.get(reverse("production:batch_list")), batch.batch_no)
        self.assertNotContains(self.client.get(reverse("production:recipe_list")), "Mine")
        # The rival cannot use this company's paddy in its own batch.
        post = ScreenTests.batch_post(self)
        response = self.client.post(reverse("production:batch_create"), post)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ProductionBatch.objects.filter(company=other).exists())
        self.assertEqual(self.client.get(reverse("production:product_lots") + f"?product={self.paddy.id}").status_code,
                         404)
        complete_batch(batch, self.owner)
        report = self.client.get(reverse("production:reports") + "?report=batches")
        self.assertNotContains(report, batch.batch_no)


# --------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------

class ReportTests(MillSetup, TestCase):

    def setUp(self):
        super().setUp()
        self.batch = complete_batch(self.milling_batch(), self.owner)
        self.start = self.today - timedelta(days=60)

    def build(self, key, **options):
        from production.services.reports import build

        return build(key, self.company, self.start, self.today, **options)

    def test_period_consumption_expense_yield_reports(self):
        daily = self.build("daily")
        self.assertEqual(len(daily["rows"]), 1)
        self.assertEqual(daily["rows"][0]["cost"], D("218000.00"))
        self.assertEqual(daily["rows"][0]["yield"], D("98.00"))
        self.assertEqual(self.build("monthly")["totals"]["loss"], D("200"))
        consumption = self.build("consumption")
        self.assertEqual(consumption["rows"][0]["qty"], D("10000"))
        self.assertEqual(consumption["rows"][0]["cost"], D("210000.00"))
        expenses = self.build("expenses")
        self.assertEqual(expenses["totals"]["amount"], D("8000.00"))
        self.assertEqual(self.build("yield")["rows"][0]["loss_pct"], D("2.00"))
        batches = self.build("batches")
        self.assertEqual(batches["rows"][0]["main"], "Rice")
        comparison = self.build("comparison")
        self.assertEqual(comparison["totals"]["raw_qty"], D("10000"))
        self.assertEqual(comparison["totals"]["fg_qty"], D("6700"))
        self.assertEqual(comparison["totals"]["by_qty"], D("3100"))
        self.assertEqual(comparison["totals"]["fg_cost"] + comparison["totals"]["by_cost"], D("218000.00"))

    def test_product_pnl(self):
        self.sell(self.rice, 8, rate="40")          # 400 kg x 40 = 16,000; cost 400 x 22.24 = 8,896
        self.sell(self.husk, 10, rate="3")          # 500 kg x 3 = 1,500; cost 500 x 22.24 = 11,120 -> loss
        pnl = {r["product"]: r for r in self.build("pnl")["rows"]}
        self.assertEqual((pnl["Rice"]["revenue"], pnl["Rice"]["cogs"], pnl["Rice"]["profit"]),
                         (D("16000.00"), D("8896.00"), D("7104.00")))
        self.assertEqual(pnl["Husk"]["profit"], D("1500.00") - D("11120.00"))
        self.assertEqual(pnl["Rice"]["margin"], D("44.40"))
        only_finished = self.build("pnl", kind="finished")
        self.assertEqual([r["product"] for r in only_finished["rows"]], ["Rice"])

    def test_report_screens_and_downloads(self):
        from production.services.reports import REPORTS

        for key in REPORTS:
            url = reverse("production:reports") + f"?report={key}&from={self.start}&to={self.today}"
            self.assertEqual(self.client.get(url).status_code, 200, key)
            pdf = self.client.get(url + "&export=pdf")
            self.assertEqual(pdf["Content-Type"], "application/pdf", key)
            xlsx = self.client.get(url + "&export=xlsx")
            self.assertIn("spreadsheet", xlsx["Content-Type"], key)
        page = self.client.get(reverse("production:reports") + "?report=batches")
        self.assertContains(page, self.batch.batch_no)
        stock = self.client.get(reverse("stock_report") + "?kind=byproduct")
        self.assertContains(stock, "Husk")
        self.assertNotContains(stock, "Paddy (")
        self.assertContains(stock, "Produced")
        for fmt in ("pdf/", ):
            self.assertEqual(self.client.get(reverse("stock_report_pdf")).status_code, 200)
        self.assertEqual(self.client.get(reverse("stock_report") + "?export=xlsx").status_code, 200)


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------

class ApiTests(MillSetup, TestCase):

    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def payload(self, **extra):
        data = {
            "date": self.today.isoformat(), "batch_type": "process", "allocation_method": "physical",
            "inputs": [{"product": self.paddy.id, "quantity": "10000", "unit": self.kg.id}],
            "outputs": [{"product": p.id, "role": r, "quantity": q, "unit": self.kg.id, "pack_size": "50"}
                        for p, r, q in ((self.rice, "main", "6700"), (self.broken, "by", "1000"),
                                        (self.bran, "by", "800"), (self.husk, "by", "1300"))],
            "expenses": [{"head": "labour", "amount": "8000"}],
        }
        data.update(extra)
        return data

    def test_create_complete_list(self):
        response = self.api.post("/api/v1/production/batches/", self.payload(), format="json")
        self.assertEqual(response.status_code, 201, response.content)
        batch_id = response.json()["id"]
        self.assertTrue(response.json()["batch_no"].startswith("PRD-"))
        response = self.api.post(f"/api/v1/production/batches/{batch_id}/complete/", {}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["total_cost"], "218000.00")
        self.assertEqual(response.json()["yield_percent"], "98.00")
        listing = self.api.get("/api/v1/production/batches/?status=completed").json()
        results = listing["results"] if isinstance(listing, dict) else listing
        self.assertEqual(len(results), 1)
        again = self.api.post(f"/api/v1/production/batches/{batch_id}/complete/", {}, format="json")
        self.assertEqual(again.status_code, 400)
        ProductionRecipe.objects.create(company=self.company, name="Milling")
        recipes = self.api.get("/api/v1/production/recipes/").json()
        results = recipes["results"] if isinstance(recipes, dict) else recipes
        self.assertEqual([r["name"] for r in results], ["Milling"])
        self.assertEqual(self.api.delete(f"/api/v1/production/recipes/{results[0]['id']}/").status_code, 405)

    def test_staff_cannot_complete_and_isolation(self):
        staff = User.objects.create_user(username="api_staff", password=self.password)
        UserProfile.objects.create(user=staff, company=self.company, role="staff")
        api = APIClient()
        api.force_authenticate(staff)
        response = api.post("/api/v1/production/batches/", self.payload(), format="json")
        self.assertEqual(response.status_code, 201)
        batch_id = response.json()["id"]
        self.assertEqual(api.post(f"/api/v1/production/batches/{batch_id}/complete/").status_code, 403)

        other, rival = make_company("API Rival", "api_rival")
        rival_api = APIClient()
        rival_api.force_authenticate(rival)
        self.assertEqual(rival_api.get(f"/api/v1/production/batches/{batch_id}/").status_code, 404)
        self.assertEqual(rival_api.post(f"/api/v1/production/batches/{batch_id}/complete/").status_code, 404)
        listing = rival_api.get("/api/v1/production/batches/").json()
        results = listing["results"] if isinstance(listing, dict) else listing
        self.assertEqual(results, [])
        # Cannot reference another company's products.
        response = rival_api.post("/api/v1/production/batches/", self.payload(), format="json")
        self.assertEqual(response.status_code, 400)
