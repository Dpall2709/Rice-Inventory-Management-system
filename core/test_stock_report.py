"""
Stock report (web page, PDF, Excel, API) and units & categories driving the
workflows: required on products, filters, and not switched off while in use.
"""

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Customer, Mill, Product, ProductCategory, Purchase, PurchaseItem, Sale, SaleItem
from core.services.catalog import seed_company_catalog
from core.services.dashboard import stock_overview
from core.services.sale_service import save_sale
from core.services.stock_report import financial_year_start, stock_report
from core.tests import make_company


class StockReportTests(TestCase):

    def setUp(self):
        self.company, self.user = make_company("Ganga Rice Traders", "ganga_user")
        self.client.login(username="ganga_user", password="TestPass#2026")
        units = seed_company_catalog(self.company)
        self.bag, self.kg = units["Bag"], units["Kilogram"]
        self.rice = ProductCategory.objects.create(company=self.company, name="Rice")
        self.bran = ProductCategory.objects.create(company=self.company, name="Bran")

        self.sona = Product.objects.create(
            company=self.company, name="Sona Masoori", category=self.rice, unit=self.bag,
            rate_unit=self.kg, default_pack_size=50, gst_percent=5,
        )
        self.bran_mix = Product.objects.create(
            company=self.company, name="Bran Mix", category=self.bran, unit=self.bag,
            rate_unit=self.kg, default_pack_size=40,
        )
        self.mill = Mill.objects.create(company=self.company, mill_name="Krishna Mill", mobile="9876543210")
        self.customer = Customer.objects.create(company=self.company, customer_name="Patel Stores")

        today = timezone.localdate()
        self.today = today
        self.date_from = today - timedelta(days=60)
        self.date_to = today - timedelta(days=5)
        self._n = 0

        # Before the period: 100 x 50 kg @ 30, 40 of them sold.
        self.buy(self.sona, self.date_from - timedelta(days=10), 50, 100, "30")
        self.sell(self.sona, self.date_from - timedelta(days=8), 50, 40)
        # In the period: 50 x 50 kg @ 32 and 20 x 25 kg @ 34; 70 x 50 kg sold.
        self.buy(self.sona, self.date_from + timedelta(days=5), 50, 50, "32")
        self.buy(self.sona, self.date_from + timedelta(days=5), 25, 20, "34")
        self.sell(self.sona, self.date_from + timedelta(days=10), 50, 70)
        self.buy(self.bran_mix, self.date_from + timedelta(days=6), 40, 10, "10")
        # After the period (today): must not count for `to` = date_to.
        self.sell(self.sona, today, 50, 5)

    def buy(self, product, when, size, bags, rate):
        self._n += 1
        purchase = Purchase.objects.create(
            company=self.company, mill=self.mill, invoice_no=f"KM-{self._n}", purchase_date=when,
            total_amount=0, tax_type="none",
        )
        item = PurchaseItem(purchase=purchase, product=product, bag_weight=size, bag_count=bags,
                            purchase_price=Decimal(rate))
        item.compute()
        item.save()
        purchase.goods_amount = purchase.taxable_amount = item.taxable_amount
        purchase.total_amount = item.line_total
        purchase.save()
        return purchase

    def sell(self, product, when, size, bags, rate="40"):
        self._n += 1
        sale = Sale(
            company=self.company, invoice_no=f"S-{self._n}", customer=self.customer,
            customer_name=self.customer.customer_name, sale_date=when, tax_type="none",
            total_quantity_kg=0, taxable_amount=0, gst_amount=0, total_amount=0, balance_amount=0,
        )
        item = SaleItem(product=product, bag_weight=size, bag_count=bags, rate_per_kg=Decimal(rate))
        return save_sale(sale, [item], self.company)

    def report(self, **kwargs):
        return stock_report(self.company, self.date_from, self.date_to, **kwargs)

    def row(self, report, product, size):
        return next(r for r in report["rows"] if r["product_id"] == product.id and r["pack_size"] == size)

    # ------------------------------------------------------------------ figures

    def test_opening_purchase_sale_and_closing(self):
        report = self.report()
        fifty = self.row(report, self.sona, 50)
        self.assertEqual(fifty["opening"], Decimal("60"))
        self.assertEqual(fifty["purchased"], Decimal("50"))
        self.assertEqual(fifty["sold"], Decimal("70"))
        self.assertEqual(fifty["closing"], Decimal("40"))
        self.assertEqual(fifty["label"], "Sona Masoori (50 kg bag)")
        self.assertEqual(fifty["unit"], "bag")
        # The 40 bags left on `to` are all from the @32 lot: 40 x 50 x 32.
        self.assertEqual(fifty["value"], Decimal("64000.00"))

        twenty_five = self.row(report, self.sona, 25)
        self.assertEqual((twenty_five["opening"], twenty_five["purchased"], twenty_five["sold"],
                          twenty_five["closing"]), (0, 20, 0, 20))
        self.assertEqual(twenty_five["value"], Decimal("17000.00"))

        bran = self.row(report, self.bran_mix, 40)
        self.assertEqual(bran["value"], Decimal("4000.00"))

        totals = report["totals"]
        self.assertEqual(totals["unit"], "bag")
        self.assertEqual(totals["closing"], Decimal("70"))
        self.assertEqual(totals["value"], Decimal("85000.00"))
        # Grouped by category, Bran before Rice.
        self.assertEqual([g["category"] for g in report["groups"]], ["Bran", "Rice"])
        self.assertEqual(report["groups"][1]["value"], Decimal("81000.00"))

    def test_period_inside_the_movements(self):
        # A period after everything: the opening is the full balance.
        report = stock_report(self.company, self.date_to, self.date_to)
        fifty = self.row(report, self.sona, 50)
        self.assertEqual((fifty["opening"], fifty["purchased"], fifty["sold"], fifty["closing"]), (40, 0, 0, 40))

    def test_value_on_today_agrees_with_dashboard(self):
        report = stock_report(self.company, self.date_from, self.today)
        self.assertEqual(self.row(report, self.sona, 50)["closing"], Decimal("35"))
        self.assertEqual(report["totals"]["value"], stock_overview(self.company, self.today)["total_value"])

    def test_category_search_and_hide_zero(self):
        rows = self.report(category=self.rice)["rows"]
        self.assertEqual({r["product_id"] for r in rows}, {self.sona.id})
        rows = self.report(category=self.bran.id)["rows"]
        self.assertEqual({r["product_id"] for r in rows}, {self.bran_mix.id})
        rows = self.report(search="bran")["rows"]
        self.assertEqual({r["product_id"] for r in rows}, {self.bran_mix.id})

        Product.objects.create(company=self.company, name="Idle Rice", category=self.rice, unit=self.bag)
        self.assertIn("Idle Rice", [r["name"] for r in self.report()["rows"]])
        self.assertNotIn("Idle Rice", [r["name"] for r in self.report(hide_zero=True)["rows"]])

    def test_mixed_units_total_only_value(self):
        carton = seed_company_catalog(self.company)["Carton"]
        Product.objects.create(company=self.company, name="Rice Flakes", category=self.rice, unit=carton)
        totals = self.report()["totals"]
        self.assertIsNone(totals["unit"])
        self.assertIsNone(totals["closing"])
        self.assertEqual(totals["value"], Decimal("85000.00"))

    def test_financial_year_start(self):
        from datetime import date

        self.assertEqual(financial_year_start(date(2026, 11, 8)), date(2026, 4, 1))
        self.assertEqual(financial_year_start(date(2027, 2, 1)), date(2026, 4, 1))
        self.assertEqual(financial_year_start(date(2026, 4, 1)), date(2026, 4, 1))

    # ------------------------------------------------------------------ screens & downloads

    def query(self, **extra):
        params = {"from": self.date_from.isoformat(), "to": self.date_to.isoformat()}
        params.update(extra)
        return params

    def test_stock_page(self):
        response = self.client.get(reverse("stock_report"), self.query())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sona Masoori (50 kg bag)")
        self.assertContains(response, "Bran Mix")
        self.assertEqual(response.context["report"]["totals"]["value"], Decimal("85000.00"))

        response = self.client.get(reverse("stock_report"), self.query(category=self.rice.id))
        self.assertContains(response, "Sona Masoori")
        self.assertNotContains(response, "Bran Mix (40 kg bag)")

        # Default period: this financial year to today.
        response = self.client.get(reverse("stock_report"))
        self.assertEqual(response.context["date_from"], financial_year_start(self.today))
        self.assertEqual(response.context["date_to"], self.today)

    def test_stock_page_links(self):
        self.assertContains(self.client.get(reverse("dashboard")), reverse("stock_report"))

    def test_pdf_and_excel(self):
        response = self.client.get(reverse("stock_report_pdf"), self.query(category=self.rice.id, hide_zero="1"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))

        response = self.client.get(reverse("stock_report"), self.query(export="xlsx"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("stock_report")).status_code, 302)
        self.assertEqual(self.client.get(reverse("stock_report_pdf")).status_code, 302)

    def test_other_company_sees_nothing(self):
        make_company("Other Co", "other_user")
        self.client.login(username="other_user", password="TestPass#2026")
        response = self.client.get(reverse("stock_report"), self.query(category=self.rice.id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["report"]["rows"], [])
        self.assertIsNone(response.context["category"])

    def test_api_stock_report(self):
        client = APIClient()
        token = client.post(reverse("api:token"), {"username": "ganga_user", "password": "TestPass#2026"})
        client.credentials(HTTP_AUTHORIZATION="Bearer " + token.data["access"])
        response = client.get(reverse("api:stock_report"), self.query(category=self.rice.id))
        self.assertEqual(response.status_code, 200, response.content)
        rows = {(r["product_name"], r["pack_size"]): r for r in response.data["rows"]}
        self.assertEqual(set(rows), {("Sona Masoori", "50"), ("Sona Masoori", "25")})
        self.assertEqual(rows[("Sona Masoori", "50")]["closing"], "40")
        self.assertEqual(rows[("Sona Masoori", "50")]["value"], "64000.00")
        self.assertEqual(response.data["totals"]["value"], "81000.00")
        self.assertEqual(response.data["totals"]["closing"], "60")

    # ------------------------------------------------------------------ other screens use units & categories

    def test_product_list_shows_stock_and_filters_by_category(self):
        response = self.client.get(reverse("product_list"), {"category": self.bran.id})
        self.assertContains(response, "Bran Mix")
        self.assertNotContains(response, "Sona Masoori")
        self.assertContains(response, "10 bag")

    def test_trade_register_category_filter(self):
        response = self.client.get(reverse("trade_register"), {
            "from": (self.date_from - timedelta(days=30)).isoformat(), "to": self.today.isoformat(),
            "category": self.bran.id,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["rows"], [])
        response = self.client.get(reverse("trade_register"), {
            "from": (self.date_from - timedelta(days=30)).isoformat(), "to": self.today.isoformat(),
            "category": self.rice.id,
        })
        self.assertEqual(len(response.context["rows"]), 3)

    def test_product_report_shows_unit_and_category(self):
        response = self.client.get(reverse("product_report", args=[self.sona.id]))
        self.assertContains(response, "Rice")
        self.assertContains(response, "25 kg / bag")


class UnitsAndCategoriesRequiredTests(TestCase):

    def setUp(self):
        self.company, self.user = make_company("Shree Biscuits", "shree_user")
        self.client.login(username="shree_user", password="TestPass#2026")
        self.units = seed_company_catalog(self.company)
        self.category = ProductCategory.objects.get(company=self.company, name="General")

    def product_post(self, **overrides):
        data = {"name": "Marie 200g", "unit": self.units["Carton"].id, "rate_unit": self.units["Piece"].id,
                "category": self.category.id, "default_pack_size": "24", "gst_percent": "18", "is_active": "on"}
        data.update(overrides)
        return data

    def test_product_form_requires_category_and_unit(self):
        response = self.client.post(reverse("add_product"), self.product_post(category="", unit=""))
        self.assertEqual(response.status_code, 200)
        errors = response.context["form"].errors
        self.assertIn("category", errors)
        self.assertIn("unit", errors)
        self.assertIn("Units &amp; categories", response.content.decode())
        self.assertFalse(Product.objects.filter(company=self.company).exists())

        response = self.client.post(reverse("add_product"), self.product_post())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Product.objects.get(company=self.company).category, self.category)

    def test_new_category_typed_in_the_product_form(self):
        response = self.client.post(reverse("add_product"), self.product_post(category="", new_category="Cookies"))
        self.assertEqual(response.status_code, 302)
        product = Product.objects.get(company=self.company)
        self.assertEqual(product.category.name, "Cookies")
        self.assertEqual(product.category.company, self.company)

        # Same name again (any case) reuses the category.
        self.client.post(reverse("add_product"), self.product_post(name="Rusk", category="", new_category="cookies"))
        self.assertEqual(ProductCategory.objects.filter(company=self.company, name__iexact="cookies").count(), 1)

    def test_company_without_categories_gets_a_helpful_message(self):
        ProductCategory.objects.filter(company=self.company).delete()
        response = self.client.post(reverse("add_product"), self.product_post(category=""))
        self.assertContains(response, "no categories yet")

    def test_quick_product_requires_category(self):
        data = {"name": "Rusk 300g", "unit": self.units["Box"].id, "gst_percent": "5"}
        response = self.client.post(reverse("quick_product"), data)
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "category", status_code=400)

        response = self.client.post(reverse("quick_product"), {**data, "category": self.category.id})
        self.assertEqual(response.status_code, 201, response.content)

    def test_cannot_switch_off_a_category_or_unit_in_use(self):
        Product.objects.create(company=self.company, name="Marie", category=self.category, unit=self.units["Carton"])
        response = self.client.post(reverse("toggle_category", args=[self.category.id]), follow=True)
        self.category.refresh_from_db()
        self.assertTrue(self.category.is_active)
        self.assertContains(response, "active product")

        self.client.post(reverse("toggle_unit", args=[self.units["Carton"].id]))
        self.units["Carton"].refresh_from_db()
        self.assertTrue(self.units["Carton"].is_active)

        # Unused ones can be switched off.
        self.client.post(reverse("toggle_unit", args=[self.units["Litre"].id]))
        self.units["Litre"].refresh_from_db()
        self.assertFalse(self.units["Litre"].is_active)

        # Once the product is off, the category can go too.
        Product.objects.filter(company=self.company).update(is_active=False)
        self.client.post(reverse("toggle_category", args=[self.category.id]))
        self.category.refresh_from_db()
        self.assertFalse(self.category.is_active)

    def test_units_page_shows_usage(self):
        Product.objects.create(company=self.company, name="Marie", category=self.category, unit=self.units["Carton"])
        response = self.client.get(reverse("units_and_categories"))
        self.assertEqual(response.status_code, 200)
        carton = next(u for u in response.context["units"] if u.name == "Carton")
        self.assertEqual(carton.active_product_count, 1)
        general = next(c for c in response.context["categories"] if c.name == "General")
        self.assertEqual(general.active_product_count, 1)
