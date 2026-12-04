"""
Unit categories and units: conversions, the Units & categories screens
(create, edit, view, delete), validation, roles and company isolation.
"""

from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from core.models import Product, ProductCategory, Unit, UnitCategory, Warehouse
from core.services.catalog import seed_company_catalog, seed_unit_categories
from core.services.units import UnitConversionError, best_unit, convert, to_base, to_rate_units
from core.tests import make_company


class ConversionTests(TestCase):

    def setUp(self):
        self.company, _user = make_company("Unit Co", "unit_owner")
        self.units = seed_company_catalog(self.company)

    def u(self, name):
        return Unit.objects.get(company=self.company, name=name)

    def test_defaults_are_placed_in_categories(self):
        names = set(UnitCategory.objects.for_company(self.company).values_list("name", flat=True))
        self.assertEqual(names, {"Weight", "Volume", "Count", "Length", "Pack"})
        weight = UnitCategory.objects.get(company=self.company, name="Weight")
        self.assertEqual(weight.base_unit, self.u("Kilogram"))
        self.assertEqual(self.u("Quintal").factor, Decimal("100"))
        self.assertEqual(self.u("Ton").factor, Decimal("1000"))
        self.assertEqual(self.u("Gram").factor, Decimal("0.001"))
        self.assertEqual(self.u("Bag").category.kind, "pack")
        self.assertTrue(Warehouse.objects.filter(company=self.company, is_default=True, name="Main").exists())

    def test_weight(self):
        kg, qtl, ton, g = self.u("Kilogram"), self.u("Quintal"), self.u("Ton"), self.u("Gram")
        self.assertEqual(convert(5, qtl, kg), Decimal("500"))
        self.assertEqual(convert(2500, kg, ton), Decimal("2.5"))
        self.assertEqual(convert(3, ton, qtl), Decimal("30"))
        self.assertEqual(convert(250, g, kg), Decimal("0.25"))
        self.assertEqual(convert(1, ton, g), Decimal("1000000"))
        self.assertEqual(to_base(7, qtl), (Decimal("700"), kg))

    def test_volume_and_count(self):
        self.assertEqual(convert(2, self.u("Litre"), self.u("Millilitre")), Decimal("2000"))
        self.assertEqual(convert(750, self.u("Millilitre"), self.u("Litre")), Decimal("0.75"))
        self.assertEqual(convert(3, self.u("Dozen"), self.u("Piece")), Decimal("36"))
        self.assertEqual(convert(30, self.u("Piece"), self.u("Dozen")), Decimal("2.5"))

    def test_cross_category_and_pack_errors(self):
        with self.assertRaisesMessage(UnitConversionError, "measure different things"):
            convert(1, self.u("Kilogram"), self.u("Litre"))
        with self.assertRaises(UnitConversionError):
            convert(1, self.u("Bag"), self.u("Box"))
        loose = Unit.objects.create(company=self.company, name="Bundle X", symbol="bx")
        with self.assertRaisesMessage(UnitConversionError, "no unit category"):
            convert(1, loose, self.u("Kilogram"))
        self.assertEqual(convert(4, loose, loose), Decimal("4"))

    def test_product_quantities_in_rate_units(self):
        rice = Product.objects.create(company=self.company, name="Rice", unit=self.u("Bag"),
                                      rate_unit=self.u("Kilogram"), default_pack_size=50)
        self.assertEqual(to_rate_units(rice, 3, self.u("Bag")), Decimal("150"))
        self.assertEqual(to_rate_units(rice, 3, self.u("Bag"), pack_size=25), Decimal("75"))
        self.assertEqual(to_rate_units(rice, 2, self.u("Quintal")), Decimal("200"))
        self.assertEqual(to_rate_units(rice, 2, None), Decimal("2"))
        with self.assertRaises(UnitConversionError):
            to_rate_units(rice, 2, self.u("Litre"))

    def test_best_unit(self):
        value, unit = best_unit(Decimal("12500"), self.u("Kilogram"))
        self.assertEqual((value, unit.name), (Decimal("12.5"), "Ton"))

    def test_seed_is_idempotent_and_places_custom_units(self):
        Unit.objects.create(company=self.company, name="Kilolitre", symbol="kl")
        seed_unit_categories(self.company, Unit, UnitCategory)
        seed_company_catalog(self.company)
        kl = Unit.objects.get(company=self.company, name="Kilolitre")
        self.assertEqual((kl.category.name, kl.factor), ("Volume", Decimal("1000")))
        self.assertEqual(UnitCategory.objects.filter(company=self.company).count(), 5)
        for category in UnitCategory.objects.filter(company=self.company, kind="measure"):
            self.assertEqual(category.units.filter(factor=1).count(), 1, category.name)


class UnitScreenTests(TestCase):

    def setUp(self):
        self.company, self.owner = make_company("Unit Screens", "us_owner")
        self.units = seed_company_catalog(self.company)
        self.client.login(username="us_owner", password="TestPass#2026")
        self.weight = UnitCategory.objects.get(company=self.company, name="Weight")
        self.url = reverse("units_and_categories")

    def add_unit(self, **data):
        post = {"add_unit": "1", "unit-name": "", "unit-symbol": "", "unit-category": "", "unit-factor": "",
                "unit-allow_decimal": "on"}
        post.update({f"unit-{k}": v for k, v in data.items()})
        return self.client.post(self.url, post)

    def test_page_lists_categories_and_units(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Weight")
        self.assertContains(response, "Quintal")
        self.assertContains(response, reverse("unit_category_detail", args=[self.weight.id]))
        detail = self.client.get(reverse("unit_category_detail", args=[self.weight.id]))
        self.assertContains(detail, "1 qtl = 100 kg")

    def test_create_unit_category_and_its_units(self):
        response = self.client.post(self.url, {"add_unit_category": "1", "ucat-name": "Area",
                                               "ucat-kind": "measure", "ucat-description": ""})
        self.assertEqual(response.status_code, 302)
        area = UnitCategory.objects.get(company=self.company, name="Area")
        self.assertTrue(area.is_active)

        # Not the base first: refused.
        response = self.add_unit(name="Acre", symbol="ac", category=area.id, factor="4046.86")
        self.assertContains(response, "has no base unit yet")
        self.assertEqual(self.add_unit(name="Square metre", symbol="sqm", category=area.id, factor="1").status_code, 302)
        self.assertEqual(self.add_unit(name="Acre", symbol="ac", category=area.id, factor="4046.86").status_code, 302)
        area.refresh_from_db()
        self.assertEqual(area.base_unit.name, "Square metre")
        acre = Unit.objects.get(company=self.company, name="Acre")
        self.assertEqual(convert(2, acre, area.base_unit), Decimal("8093.72"))

        # Duplicate category name, any case.
        response = self.client.post(self.url, {"add_unit_category": "1", "ucat-name": "aREA", "ucat-kind": "measure"})
        self.assertContains(response, "already exists")

    def test_unit_validation(self):
        self.assertContains(self.add_unit(name="kilogram", symbol="kgx", category=self.weight.id, factor="1"),
                            "already exists")
        self.assertContains(self.add_unit(name="Kilo two", symbol="KG", category=self.weight.id, factor="1"),
                            "already the short form")
        self.assertContains(self.add_unit(name="Maund", symbol="md", category=self.weight.id, factor="0"),
                            "more than zero")
        self.assertContains(self.add_unit(name="Maund", symbol="md", category=self.weight.id, factor="-2"),
                            "more than zero")
        # A second base unit (factor 1) in Weight.
        self.assertContains(self.add_unit(name="Kilo", symbol="kilo", category=self.weight.id, factor="1"),
                            "already the base unit")
        pack = UnitCategory.objects.get(company=self.company, name="Pack")
        self.assertContains(self.add_unit(name="Sack", symbol="sk", category=pack.id, factor="50"), "always have factor 1")
        # A good one.
        self.assertEqual(self.add_unit(name="Maund", symbol="md", category=self.weight.id, factor="37.324").status_code, 302)
        maund = Unit.objects.get(company=self.company, name="Maund")
        self.assertEqual(convert(1, maund, self.units["Kilogram"]), Decimal("37.324"))

    def test_edit_unit_and_base_rules(self):
        quintal = self.units["Quintal"]
        response = self.client.post(reverse("edit_unit", args=[quintal.id]), {
            "name": "Quintal", "symbol": "qtl", "category": self.weight.id, "factor": "100.5",
            "allow_decimal": "on", "is_active": "on"})
        self.assertEqual(response.status_code, 302)
        quintal.refresh_from_db()
        self.assertEqual(quintal.factor, Decimal("100.5"))

        kg = self.units["Kilogram"]
        response = self.client.post(reverse("edit_unit", args=[kg.id]), {
            "name": "Kilogram", "symbol": "kg", "category": self.weight.id, "factor": "2",
            "allow_decimal": "on", "is_active": "on"})
        self.assertContains(response, "must stay 1")

        category_edit = self.client.post(reverse("edit_unit_category", args=[self.weight.id]), {
            "name": "Mass", "kind": "measure", "description": "", "is_active": "on"})
        self.assertEqual(category_edit.status_code, 302)
        self.weight.refresh_from_db()
        self.assertEqual(self.weight.name, "Mass")

    def test_delete_rules(self):
        # Unused unit: deleted.
        self.add_unit(name="Maund", symbol="md", category=self.weight.id, factor="37.324")
        maund = Unit.objects.get(company=self.company, name="Maund")
        self.client.post(reverse("delete_unit", args=[maund.id]))
        self.assertFalse(Unit.objects.filter(pk=maund.id).exists())

        # Used by an active product: kept, error.
        category = ProductCategory.objects.create(company=self.company, name="Rice")
        product = Product.objects.create(company=self.company, name="Rice", category=category,
                                         unit=self.units["Bag"], rate_unit=self.units["Quintal"])
        self.client.post(reverse("delete_unit", args=[self.units["Quintal"].id]))
        self.assertTrue(Unit.objects.get(pk=self.units["Quintal"].id).is_active)

        # Used by an inactive product only: switched off instead of deleted.
        product.is_active = False
        product.save()
        self.client.post(reverse("delete_unit", args=[self.units["Quintal"].id]))
        self.assertFalse(Unit.objects.get(pk=self.units["Quintal"].id).is_active)

        # The base unit cannot go while other units of the category remain.
        self.client.post(reverse("delete_unit", args=[self.units["Kilogram"].id]))
        self.assertTrue(Unit.objects.filter(pk=self.units["Kilogram"].id).exists())

        # A category with units is not deleted; an empty one is.
        self.client.post(reverse("delete_unit_category", args=[self.weight.id]))
        self.assertTrue(UnitCategory.objects.filter(pk=self.weight.id).exists())
        empty = UnitCategory.objects.create(company=self.company, name="Empty")
        self.client.post(reverse("delete_unit_category", args=[empty.id]))
        self.assertFalse(UnitCategory.objects.filter(pk=empty.id).exists())

    def test_staff_can_view_but_not_change(self):
        _company, _staff = make_company("Other", "us_staff_owner")
        from django.contrib.auth.models import User

        from core.models import UserProfile

        staff = User.objects.create_user(username="us_staff", password="TestPass#2026")
        UserProfile.objects.create(user=staff, company=self.company, role="staff")
        self.client.logout()
        self.client.login(username="us_staff", password="TestPass#2026")

        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.get(reverse("unit_category_detail", args=[self.weight.id])).status_code, 200)
        self.add_unit(name="Maund", symbol="md", category=self.weight.id, factor="37.324")
        self.assertFalse(Unit.objects.filter(company=self.company, name="Maund").exists())
        response = self.client.post(reverse("edit_unit", args=[self.units["Quintal"].id]), {
            "name": "Q", "symbol": "q", "category": self.weight.id, "factor": "100"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Unit.objects.get(pk=self.units["Quintal"].id).name, "Quintal")
        self.client.post(reverse("delete_unit", args=[self.units["Gram"].id]))
        self.assertTrue(Unit.objects.filter(pk=self.units["Gram"].id).exists())

    def test_company_isolation(self):
        other, _user = make_company("Other Units", "other_units")
        other_units = seed_company_catalog(other)
        other_weight = UnitCategory.objects.get(company=other, name="Weight")
        for name, args in (("edit_unit", [other_units["Quintal"].id]), ("unit_category_detail", [other_weight.id]),
                           ("edit_unit_category", [other_weight.id])):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 404, name)
        self.assertEqual(self.client.post(reverse("delete_unit", args=[other_units["Gram"].id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("delete_unit_category", args=[other_weight.id])).status_code, 404)
        # Another company's category cannot be chosen for a unit.
        response = self.add_unit(name="Maund", symbol="md", category=other_weight.id, factor="37.324")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Unit.objects.filter(name="Maund").exists())
        # Same names are fine across companies.
        self.assertEqual(Unit.objects.filter(name="Quintal").count(), 2)
        page = self.client.get(self.url)
        self.assertNotContains(page, reverse("unit_category_detail", args=[other_weight.id]))

    def test_product_form_still_offers_units_and_kind(self):
        response = self.client.get(reverse("add_product"))
        self.assertContains(response, f'value="{self.units["Bag"].id}"')
        self.assertContains(response, f'value="{self.units["Kilogram"].id}"')
        self.assertContains(response, 'name="kind"')
        category = ProductCategory.objects.create(company=self.company, name="Grain")
        response = self.client.post(reverse("add_product"), {
            "name": "Paddy", "category": category.id, "kind": "raw", "unit": self.units["Bag"].id,
            "rate_unit": self.units["Kilogram"].id, "default_pack_size": "50", "gst_percent": "0",
            "is_active": "on"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Product.objects.get(company=self.company, name="Paddy").kind, "raw")
        listing = self.client.get(reverse("product_list") + "?kind=raw")
        self.assertContains(listing, "Paddy")
        self.assertNotContains(self.client.get(reverse("product_list") + "?kind=finished"), "Paddy")

    def test_converter(self):
        url = reverse("unit_converter")
        response = self.client.get(url, {"qty": "5", "from": self.units["Quintal"].id,
                                         "to": self.units["Kilogram"].id, "format": "json"})
        self.assertEqual(response.json()["result"]["value"], "500")
        response = self.client.get(url, {"qty": "5", "from": self.units["Litre"].id,
                                         "to": self.units["Kilogram"].id, "format": "json"})
        self.assertEqual(response.status_code, 400)
