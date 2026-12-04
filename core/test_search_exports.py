"""
Live search (suggest endpoint + list filters) and the Suppliers / Customers /
Brokers list exports.
"""

from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from core.models import Broker, Customer, Mill, Payment, Product, Purchase, Sale
from core.services.customer_ledger import broker_statement, customer_statement
from core.services.party_balances import broker_totals, customer_totals
from core.services.search import clean_query, text_filter
from core.tests import make_company

PASSWORD = "TestPass#2026"


def make_sale(company, invoice_no, customer=None, total="1000", net=None, advance="0", broker=None,
              collect_from="customer", commission="0", broker_paid_by="us", when=None, customer_name=None):
    total = Decimal(total)
    return Sale.objects.create(
        company=company, invoice_no=invoice_no, customer=customer,
        customer_name=customer_name or (customer.customer_name if customer else "Walk-in"),
        sale_date=when or timezone.localdate(), tax_type="none",
        total_quantity_kg=0, taxable_amount=total, gst_amount=0, total_amount=total,
        balance_amount=0, net_receivable=Decimal(net) if net is not None else total,
        advance_received=Decimal(advance), broker=broker, collect_from=collect_from,
        broker_commission=Decimal(commission), broker_paid_by=broker_paid_by,
    )


def xlsx_rows(response):
    workbook = load_workbook(BytesIO(response.content))
    sheet = workbook.active
    return sheet, [[cell.value for cell in row] for row in sheet.iter_rows()]


class SearchBase(TestCase):

    def setUp(self):
        self.company, self.user = make_company("Lekha Traders", "lekha_user")
        self.other, _other_user = make_company("Other Co", "other_user")
        self.client.login(username="lekha_user", password=PASSWORD)

        self.sri = Mill.objects.create(company=self.company, mill_name="Sri Vardhman Industries",
                                       mobile="9800000001", gst_number="22AAAAA0000A1Z5", city="Raipur")
        self.shree = Mill.objects.create(company=self.company, mill_name="Om Sri Rice Mill",
                                         mobile="9800000002", city="Durg")
        self.goyal = Mill.objects.create(company=self.company, mill_name="Goyal Agro", mobile="9800000003",
                                         city="Srinagar")
        # Another company's supplier with the same name must never show up.
        self.foreign = Mill.objects.create(company=self.other, mill_name="Sri Foreign Mills", mobile="9700000000")

        self.cust = Customer.objects.create(company=self.company, customer_name="Sri Balaji Stores",
                                            mobile="9811111111", gst_number="27BBBBB1111B1Z5", city="Nagpur")
        self.cust2 = Customer.objects.create(company=self.company, customer_name="Gupta Kirana", city="Bhilai")
        Customer.objects.create(company=self.other, customer_name="Sri Other Customer")

        self.broker = Broker.objects.create(company=self.company, broker_name="Sriram Brokers", mobile="9822222222")
        Broker.objects.create(company=self.other, broker_name="Sri Other Broker")

        self.product = Product.objects.create(company=self.company, name="Sona Masoori", sku="SM-25", hsn_code="1006")
        Product.objects.create(company=self.other, name="Sona Foreign")

        today = timezone.localdate()
        self.purchase = Purchase.objects.create(company=self.company, mill=self.sri, invoice_no="SV-778",
                                                purchase_ref="PUR-2026-0001", purchase_date=today,
                                                total_amount=Decimal("5000"))
        Purchase.objects.create(company=self.other, mill=self.foreign, invoice_no="SV-999",
                                purchase_date=today, total_amount=Decimal("1"))
        self.sale = make_sale(self.company, "SAL-2026-0042", self.cust, total="12000")
        make_sale(self.other, "SAL-2026-0043", None, customer_name="Sri Other Customer")

    def suggest(self, kind, q, **extra):
        params = {"kind": kind, "q": q}
        params.update(extra)
        return self.client.get(reverse("search_suggest"), params)


class SuggestTests(SearchBase):

    def labels(self, kind, q):
        response = self.suggest(kind, q)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        return [r["label"] for r in response.json()["results"]]

    def test_partial_prefix_and_middle_of_word(self):
        self.assertIn("Sri Vardhman Industries", self.labels("supplier", "Sri"))
        self.assertIn("Sri Vardhman Industries", self.labels("supplier", "vard"))
        self.assertIn("Sri Vardhman Industries", self.labels("supplier", "ARDH"))   # inside a word
        self.assertIn("Sri Vardhman Industries", self.labels("supplier", "sri ind"))  # words in any field
        self.assertEqual(self.labels("supplier", "sri cement"), [])

    def test_ranking_starts_with_first_then_word_then_contains_then_other_fields(self):
        labels = self.labels("supplier", "sri")
        # "Sri Vardhman" starts with it, "Om Sri" has a word starting with it,
        # "Goyal Agro" only matches on the city (Srinagar).
        self.assertEqual(labels, ["Sri Vardhman Industries", "Om Sri Rice Mill", "Goyal Agro"])

    def test_matches_mobile_gstin_and_city(self):
        self.assertEqual(self.labels("supplier", "98000000"), sorted(self.labels("supplier", "98000000")))
        self.assertIn("Sri Vardhman Industries", self.labels("supplier", "22aaaaa"))
        self.assertIn("Sri Balaji Stores", self.labels("customer", "nagpur"))
        self.assertIn("Sri Balaji Stores", self.labels("customer", "9811111"))

    def test_every_kind(self):
        self.assertEqual(self.labels("customer", "bal"), ["Sri Balaji Stores"])
        self.assertEqual(self.labels("broker", "ram"), ["Sriram Brokers"])
        self.assertEqual(self.labels("product", "sm-2"), ["Sona Masoori"])
        self.assertEqual(self.labels("product", "1006"), ["Sona Masoori"])
        sale = self.suggest("sale", "0042").json()["results"]
        self.assertEqual([r["id"] for r in sale], [self.sale.id])
        self.assertEqual(sale[0]["url"], reverse("sale_detail", args=[self.sale.id]))
        self.assertIn("12,000.00", sale[0]["sub"])
        self.assertEqual([r["id"] for r in self.suggest("sale", "balaji").json()["results"]], [self.sale.id])
        purchases = self.suggest("purchase", "PUR-2026").json()["results"]
        self.assertEqual([r["id"] for r in purchases], [self.purchase.id])
        self.assertEqual([r["id"] for r in self.suggest("purchase", "sv-77").json()["results"]], [self.purchase.id])
        self.assertEqual([r["id"] for r in self.suggest("purchase", "vardhman").json()["results"]],
                         [self.purchase.id])

    def test_result_shape(self):
        result = self.suggest("supplier", "vard").json()["results"][0]
        self.assertEqual(set(result), {"id", "kind", "label", "sub", "url"})
        self.assertEqual(result["kind"], "supplier")
        self.assertEqual(result["url"], reverse("mill_report_detail", args=[self.sri.id]))
        self.assertIn("9800000001", result["sub"])
        self.assertIn("Raipur", result["sub"])

    def test_all_kinds_grouped(self):
        data = self.suggest("all", "sri").json()
        kinds = [r["kind"] for r in data["results"]]
        self.assertEqual(set(kinds), {"supplier", "customer", "broker", "sale", "purchase"})
        # grouped: every kind appears in one run
        runs = [k for i, k in enumerate(kinds) if i == 0 or kinds[i - 1] != k]
        self.assertEqual(len(runs), len(set(runs)))
        self.assertIn("supplier", data["groups"])

    def test_company_isolation(self):
        for kind in ("all", "supplier", "customer", "broker", "product", "sale", "purchase"):
            for q in ("sri", "foreign", "other", "sona", "SV-999", "0043"):
                body = str(self.suggest(kind, q).json()["results"])
                self.assertNotIn("Foreign", body)
                self.assertNotIn("Other", body)
                self.assertNotIn("SV-999", body)
                self.assertNotIn("0043", body)

    def test_blank_and_whitespace_queries_return_nothing(self):
        self.assertEqual(self.suggest("all", "").json()["results"], [])
        self.assertEqual(self.suggest("all", "   ").json()["results"], [])
        self.assertEqual(clean_query("  sri   vard "), "sri vard")
        # one character is enough
        self.assertIn("Sri Vardhman Industries", self.labels("supplier", "s"))

    def test_limit_and_unknown_kind(self):
        for n in range(15):
            Customer.objects.create(company=self.company, customer_name=f"Sri Extra {n:02d}")
        self.assertEqual(len(self.suggest("customer", "sri").json()["results"]), 10)
        self.assertEqual(len(self.suggest("customer", "sri", limit=3).json()["results"]), 3)
        self.assertEqual(self.suggest("nonsense", "sri").status_code, 400)

    def test_query_count_is_fixed(self):
        for n in range(30):
            Customer.objects.create(company=self.company, customer_name=f"Sri Extra {n:02d}")
        with CaptureQueriesContext(connection) as ctx:
            self.suggest("all", "sri")
        # ~10 for session, user, company, subscription + one query per kind
        self.assertLessEqual(len(ctx.captured_queries), 20)

    def test_login_required(self):
        self.client.logout()
        response = self.suggest("all", "sri")
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_global_search_box_on_every_page(self):
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, 'data-live-search="all"')
        self.assertContains(page, "live_search.js")
        self.assertContains(page, "searchable_select.js")
        self.assertContains(page, 'id="live-search-config"')


class ListFilterTests(SearchBase):

    def test_supplier_list_partial_match(self):
        for q, expected in (("vard", {self.sri.id}), ("ARDH", {self.sri.id}), ("sri ind", {self.sri.id}),
                            ("raipur", {self.sri.id}), ("22aaaaa", {self.sri.id}),
                            ("sri", {self.sri.id, self.shree.id, self.goyal.id})):
            response = self.client.get(reverse("mill_list"), {"q": q})
            self.assertEqual({m.id for m in response.context["mills"]}, expected, q)

    def test_customer_broker_product_sale_purchase_lists_partial_match(self):
        page = self.client.get(reverse("customer_list"), {"q": "agpu"})       # city Nagpur
        self.assertEqual([c.id for c in page.context["customers"]], [self.cust.id])
        page = self.client.get(reverse("customer_list"), {"q": "alaj"})
        self.assertEqual([c.id for c in page.context["customers"]], [self.cust.id])
        page = self.client.get(reverse("broker_list"), {"q": "ram bro"})
        self.assertEqual([b.id for b in page.context["brokers"]], [self.broker.id])
        page = self.client.get(reverse("product_list"), {"q": "masoo"})
        self.assertEqual([p.id for p in page.context["products"]], [self.product.id])
        page = self.client.get(reverse("sale_list"), {"q": "balaji"})
        self.assertEqual([s.id for s in page.context["sales"]], [self.sale.id])
        page = self.client.get(reverse("purchase_list"), {"q": "vardh"})
        self.assertEqual([p.id for p in page.context["purchases"]], [self.purchase.id])

    def test_lists_never_show_another_company(self):
        page = self.client.get(reverse("mill_list"), {"q": "sri", "status": "all"})
        self.assertNotContains(page, "Sri Foreign Mills")
        page = self.client.get(reverse("customer_list"), {"q": "sri"})
        self.assertNotContains(page, "Sri Other Customer")

    def test_list_forms_are_marked_for_live_filtering(self):
        for name in ("mill_list", "customer_list", "broker_list", "product_list", "sale_list", "purchase_list"):
            self.assertContains(self.client.get(reverse(name)), "data-filter-form", msg_prefix=name)

    def test_text_filter_ignores_whitespace(self):
        qs = Mill.objects.for_company(self.company)
        self.assertEqual(text_filter(qs, "   ", ("mill_name",)).count(), qs.count())


class BalanceAgreementTests(TestCase):
    """The batched balances used by the lists and exports equal the one-party ledgers."""

    def setUp(self):
        self.company, _user = make_company("Ledger Co", "ledger_user")
        self.client.login(username="ledger_user", password=PASSWORD)
        c = lambda **kw: Customer.objects.create(company=self.company, **kw)  # noqa: E731
        self.a = c(customer_name="A", opening_balance=Decimal("500"))
        self.b = c(customer_name="B", opening_balance=Decimal("-300"))
        self.c = c(customer_name="C")
        self.broker = Broker.objects.create(company=self.company, broker_name="Broker X",
                                            opening_balance=Decimal("100"))
        self.broker2 = Broker.objects.create(company=self.company, broker_name="Broker Y")
        today = timezone.localdate()
        s1 = make_sale(self.company, "S1", self.a, total="1000", advance="200", when=today - timedelta(days=3))
        make_sale(self.company, "S2", self.a, total="800", net="750", broker=self.broker, commission="40")
        s3 = make_sale(self.company, "S3", self.a, total="600", broker=self.broker, collect_from="broker",
                       commission="30")
        make_sale(self.company, "S4", self.b, total="400", broker=self.broker, commission="20",
                  broker_paid_by="customer")
        s5 = make_sale(self.company, "S5", self.c, total="300")
        pay = lambda **kw: Payment.objects.create(company=self.company, payment_mode="Cash",  # noqa: E731
                                                  payment_date=today, **kw)
        pay(related_type="sale", sale=s1, customer=self.a, amount=Decimal("900"))     # overpays S1
        pay(related_type="sale", customer=self.a, amount=Decimal("250"))              # on account
        pay(related_type="sale", sale=s5, amount=Decimal("100"))                      # old style: sale only
        pay(related_type="sale", customer=self.b, amount=Decimal("1000"))             # advance
        pay(related_type="sale", sale=s3, broker=self.broker, amount=Decimal("200"))  # broker collects
        pay(related_type="broker", broker=self.broker, amount=Decimal("50"))          # commission paid

    def test_customers(self):
        customers = [self.a, self.b, self.c]
        totals = customer_totals(self.company, customers)
        for customer in customers:
            statement = customer_statement(self.company, customer)
            self.assertEqual(totals[customer.id]["due"], statement["total_due"], customer.customer_name)
            self.assertEqual(totals[customer.id]["billed"], statement["total_sold"], customer.customer_name)
            self.assertEqual(totals[customer.id]["received"], statement["total_received"], customer.customer_name)
            self.assertEqual(totals[customer.id]["advance"], statement["advance"], customer.customer_name)

    def test_brokers(self):
        totals = broker_totals(self.company, [self.broker, self.broker2])
        for broker in (self.broker, self.broker2):
            statement = broker_statement(self.company, broker)
            figures = totals[broker.id]
            self.assertEqual(figures["earned"], statement["earned"])
            self.assertEqual(figures["paid"], statement["paid"])
            self.assertEqual(figures["owed"], statement["owed"])
            self.assertEqual(figures["advance"], statement["advance"])
            self.assertEqual(figures["owes_us"], statement["broker_owes_us"])
            self.assertEqual(figures["total_bags"], statement["total_bags"])

    def test_list_pages_show_the_same_numbers(self):
        page = self.client.get(reverse("customer_list"))
        shown = {c.id: c.balance_due for c in page.context["customers"]}
        for customer in (self.a, self.b, self.c):
            self.assertEqual(shown[customer.id], customer_statement(self.company, customer)["total_due"])
        page = self.client.get(reverse("broker_list"))
        broker = next(b for b in page.context["brokers"] if b.id == self.broker.id)
        statement = broker_statement(self.company, self.broker)
        self.assertEqual((broker.owed, broker.owes_us, broker.sale_count), (statement["owed"],
                         statement["broker_owes_us"], 3))


class ExportTests(SearchBase):

    def export(self, name, fmt, **params):
        return self.client.get(reverse(name, args=[fmt]), params)

    def test_buttons_on_the_lists_carry_the_filter(self):
        page = self.client.get(reverse("mill_list"), {"q": "sri", "status": "all"})
        self.assertContains(page, reverse("supplier_list_export", args=["pdf"]) + "?q=sri&amp;status=all")
        self.assertContains(page, reverse("supplier_list_export", args=["xlsx"]) + "?q=sri&amp;status=all")
        self.assertContains(self.client.get(reverse("customer_list")), reverse("customer_list_export", args=["xlsx"]))
        self.assertContains(self.client.get(reverse("broker_list")), reverse("broker_list_export", args=["pdf"]))

    def test_supplier_excel(self):
        Payment.objects.create(company=self.company, related_type="purchase", mill=self.sri,
                               amount=Decimal("1200"), payment_mode="Cash", payment_date=timezone.localdate())
        response = self.export("supplier_list_export", "xlsx", q="vard")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"],
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn("attachment;", response["Content-Disposition"])
        sheet, rows = xlsx_rows(response)
        self.assertEqual(rows[0][0], "Lekha Traders")
        self.assertIn("vard", rows[2][0])                       # filters applied
        header = rows[5]
        self.assertEqual(header[0], "Supplier")
        data = rows[6:-1]
        self.assertEqual([r[0] for r in data], ["Sri Vardhman Industries"])
        row = dict(zip(header, data[0]))
        self.assertEqual(row["GSTIN"], "22AAAAA0000A1Z5")
        self.assertEqual(row["Total purchased"], 5000)
        self.assertEqual(row["Total paid"], 1200)
        self.assertEqual(row["Outstanding (you owe)"], 3800)
        self.assertEqual(row["Status"], "Active")
        self.assertTrue(str(rows[-1][0]).startswith("Total"))
        self.assertEqual(sheet.freeze_panes, "B7")
        self.assertTrue(sheet.auto_filter.ref.startswith("A6:"))
        self.assertEqual(sheet.cell(row=7, column=9).number_format, "#,##,##0.00")

    def test_supplier_excel_matches_the_screen_for_each_filter(self):
        Purchase.objects.create(company=self.company, mill=self.goyal, invoice_no="G-1",
                                purchase_date=timezone.localdate(), total_amount=Decimal("700"))
        for params in ({}, {"balance": "owe"}, {"balance": "settled"}, {"status": "all", "sort": "-balance"}):
            screen = self.client.get(reverse("mill_list"), params).context["mills"]
            _sheet, rows = xlsx_rows(self.export("supplier_list_export", "xlsx", **params))
            self.assertEqual([r[0] for r in rows[6:-1]], [m.mill_name for m in screen], params)
            self.assertNotIn("Sri Foreign Mills", [r[0] for r in rows])

    def test_customer_excel_and_pdf(self):
        Payment.objects.create(company=self.company, related_type="sale", customer=self.cust,
                               amount=Decimal("2000"), payment_mode="UPI", payment_date=timezone.localdate())
        _sheet, rows = xlsx_rows(self.export("customer_list_export", "xlsx"))
        header = rows[5]
        data = {r[0]: dict(zip(header, r)) for r in rows[6:-1]}
        self.assertEqual(set(data), {"Sri Balaji Stores", "Gupta Kirana"})
        self.assertEqual(data["Sri Balaji Stores"]["Total billed"], 12000)
        self.assertEqual(data["Sri Balaji Stores"]["Received"], 2000)
        self.assertEqual(data["Sri Balaji Stores"]["Outstanding"], 10000)
        self.assertEqual(rows[-1][header.index("Outstanding")], 10000)          # totals row

        _sheet, rows = xlsx_rows(self.export("customer_list_export", "xlsx", q="gupta"))
        self.assertEqual([r[0] for r in rows[6:-1]], ["Gupta Kirana"])

        pdf = self.export("customer_list_export", "pdf", q="sri")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_broker_excel_and_pdf(self):
        make_sale(self.company, "SAL-B1", self.cust, total="5000", broker=self.broker, commission="150")
        Payment.objects.create(company=self.company, related_type="broker", broker=self.broker,
                               amount=Decimal("100"), payment_mode="Cash", payment_date=timezone.localdate())
        _sheet, rows = xlsx_rows(self.export("broker_list_export", "xlsx"))
        header = rows[5]
        row = dict(zip(header, rows[6]))
        self.assertEqual(row["Broker"], "Sriram Brokers")
        self.assertEqual(row["Commission earned"], 150)
        self.assertEqual(row["Commission paid"], 100)
        self.assertEqual(row["Commission you owe"], 50)
        self.assertEqual(len(rows), 8)                                        # one broker + totals

        pdf = self.export("broker_list_export", "pdf")
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_supplier_pdf(self):
        response = self.export("supplier_list_export", "pdf", status="all")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_unknown_format_and_login(self):
        self.assertEqual(self.export("supplier_list_export", "csv").status_code, 404)
        self.client.logout()
        self.assertEqual(self.export("customer_list_export", "pdf").status_code, 302)

    def test_any_role_can_export(self):
        from django.contrib.auth.models import User
        from core.models import UserProfile

        staff = User.objects.create_user(username="lekha_staff", password=PASSWORD)
        UserProfile.objects.create(user=staff, company=self.company, role="staff")
        self.client.login(username="lekha_staff", password=PASSWORD)
        for name in ("supplier_list_export", "customer_list_export", "broker_list_export"):
            self.assertEqual(self.export(name, "xlsx").status_code, 200, name)

    def test_other_company_sees_only_its_rows(self):
        self.client.login(username="other_user", password=PASSWORD)
        _sheet, rows = xlsx_rows(self.export("supplier_list_export", "xlsx", status="all"))
        self.assertEqual([r[0] for r in rows[6:-1]], ["Sri Foreign Mills"])
        _sheet, rows = xlsx_rows(self.export("customer_list_export", "xlsx"))
        self.assertEqual([r[0] for r in rows[6:-1]], ["Sri Other Customer"])


class LargeExportTests(TestCase):

    def setUp(self):
        self.company, _user = make_company("Big Co", "big_user")
        self.client.login(username="big_user", password=PASSWORD)
        Customer.objects.bulk_create([
            Customer(company=self.company, customer_name=f"Customer {n:03d}", mobile=f"9{n:09d}", city="Raipur")
            for n in range(300)
        ])
        Mill.objects.bulk_create([
            Mill(company=self.company, mill_name=f"Mill {n:03d}", mobile=f"8{n:09d}") for n in range(300)
        ])
        Broker.objects.bulk_create([
            Broker(company=self.company, broker_name=f"Broker {n:03d}") for n in range(300)
        ])
        customers = list(Customer.objects.for_company(self.company)[:50])
        for n, customer in enumerate(customers):
            make_sale(self.company, f"BIG-{n}", customer, total="1000")

    def count_queries(self, url):
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response, len(ctx.captured_queries)

    def test_exports_use_a_fixed_number_of_queries(self):
        for name in ("customer_list_export", "supplier_list_export", "broker_list_export"):
            response, queries = self.count_queries(reverse(name, args=["xlsx"]))
            self.assertLessEqual(queries, 20, name)    # ~10 are login/session/subscription
            _sheet, rows = xlsx_rows(response)
            self.assertEqual(len(rows) - 7, 300, name)        # 6 header lines + totals
        _response, queries = self.count_queries(reverse("customer_list_export", args=["pdf"]))
        self.assertLessEqual(queries, 20)

    def test_customer_and_broker_lists_no_longer_query_per_row(self):
        _response, queries = self.count_queries(reverse("customer_list"))
        self.assertLessEqual(queries, 30)
        _response, queries = self.count_queries(reverse("broker_list"))
        self.assertLessEqual(queries, 30)
