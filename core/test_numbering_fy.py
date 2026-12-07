"""
Financial-year invoice numbers (SAL-2026-27-0001) and skipping numbers
with a reason and a log.
"""

from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import InvoiceSequence, Sale, SkippedInvoiceNumber, UserProfile
from core.services.invoice_number import (
    NumberingError, is_skipped, next_number, next_sale_invoice_no, peek_number, set_next_number,
    year_label,
)
from core.test_hamali_sync_numbering import _Base
from core.test_search_exports import make_sale
from core.tests import make_company


class FinancialYearFormatTests(TestCase):

    def setUp(self):
        self.company, self.owner = make_company("Format Rice", "formatrice")

    def test_financial_year_is_written_2026_27(self):
        self.assertEqual(year_label(self.company, date(2026, 4, 1)), "2026-27")
        self.assertEqual(year_label(self.company, date(2027, 3, 31)), "2026-27")
        self.assertEqual(year_label(self.company, date(2099, 6, 1)), "2099-00")
        self.assertEqual(next_sale_invoice_no(self.company, date(2026, 5, 2)), "SAL-2026-27-0001")
        self.assertEqual(next_number(self.company, "PUR", date(2026, 5, 2)), "PUR-2026-27-0001")
        self.assertEqual(next_number(self.company, "TRN", date(2027, 1, 9)), "TRN-2026-27-0001")

    def test_calendar_year_stays_single_year(self):
        self.company.numbering_year = "calendar"
        self.company.save()
        self.assertEqual(next_sale_invoice_no(self.company, date(2026, 5, 2)), "SAL-2026-0001")

    def test_new_format_continues_after_old_format_numbers_of_the_same_year(self):
        # Bills made before the change were SAL-2026-0001 ... SAL-2026-0053.
        InvoiceSequence.objects.create(company=self.company, key="SAL-2026", last_number=53)
        self.assertEqual(peek_number(self.company, "SAL", date(2026, 12, 7)), "SAL-2026-27-0054")
        self.assertEqual(next_sale_invoice_no(self.company, date(2026, 12, 7)), "SAL-2026-27-0054")
        self.assertEqual(next_sale_invoice_no(self.company, date(2026, 12, 8)), "SAL-2026-27-0055")
        # The next financial year starts again at 1 in the new format.
        self.assertEqual(next_sale_invoice_no(self.company, date(2027, 4, 1)), "SAL-2027-28-0001")

    def test_old_format_numbers_count_as_used(self):
        make_sale(self.company, "SAL-2026-0053", when=date(2026, 6, 1))
        with self.assertRaises(NumberingError):
            set_next_number(self.company, "SAL", 53, on_date=date(2026, 6, 2))
        change = set_next_number(self.company, "SAL", 54, on_date=date(2026, 6, 2))
        self.assertEqual(change.key, "SAL-2026-27")


class SkipNumberTests(_Base):

    def setUp(self):
        _Base.setUp(self)
        self.year = year_label(self.company, timezone.localdate())
        self.key = f"SAL-{self.year}"
        set_next_number(self.company, "SAL", 53)          # continuing from old books: not a skip
        self.make_sale()                                  # SAL-...-0053

    def test_starting_a_fresh_series_is_not_a_skip(self):
        self.assertFalse(SkippedInvoiceNumber.objects.exists())

    def test_skip_54_needs_a_reason_and_is_logged(self):
        with self.assertRaises(NumberingError) as caught:
            set_next_number(self.company, "SAL", 55, user=self.user)
        self.assertIn(f"{self.key}-0054", str(caught.exception))

        set_next_number(self.company, "SAL", 55, user=self.user, reason="Pad torn, number 54 not used")
        skip = SkippedInvoiceNumber.objects.get(company=self.company)
        self.assertEqual((skip.key, skip.from_number, skip.to_number, skip.count), (self.key, 54, 54, 1))
        self.assertEqual(skip.user, self.user)
        self.assertEqual(skip.reason, "Pad torn, number 54 not used")
        self.assertTrue(is_skipped(self.company, f"{self.key}-0054"))
        self.assertFalse(is_skipped(self.company, f"{self.key}-0053"))

        self.assertEqual(self.make_sale().invoice_no, f"{self.key}-0055")

    def test_skipped_number_is_never_handed_out_again(self):
        set_next_number(self.company, "SAL", 60, reason="Skipped on purpose")   # 54-59
        self.assertEqual(SkippedInvoiceNumber.objects.get().count, 6)
        for back in (54, 57, 59):
            with self.assertRaises(NumberingError):
                set_next_number(self.company, "SAL", back, reason="go back")
        set_next_number(self.company, "SAL", 61, reason="one more")              # skips 60
        self.assertEqual(SkippedInvoiceNumber.objects.count(), 2)

    def test_numbering_page_skips_and_lists_the_log(self):
        response = self.client.post(reverse("numbering_settings"), {"series": "sale", "next_number": "55"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Write why")
        self.assertFalse(SkippedInvoiceNumber.objects.exists())

        response = self.client.post(reverse("numbering_settings"), {
            "series": "sale", "next_number": "55", "reason": "Cancelled on paper"})
        self.assertRedirects(response, reverse("numbering_settings"))
        page = self.client.get(reverse("numbering_settings"))
        self.assertContains(page, "Skipped numbers")
        self.assertContains(page, f"{self.key}-0054")
        self.assertContains(page, "Cancelled on paper")
        self.assertContains(page, f"{self.key}-0055")

    def test_only_owner_can_skip(self):
        UserProfile.objects.filter(user=self.user).update(role="manager")
        response = self.client.post(reverse("numbering_settings"), {
            "series": "sale", "next_number": "55", "reason": "try"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(SkippedInvoiceNumber.objects.exists())

    def test_skips_are_per_company(self):
        set_next_number(self.company, "SAL", 55, reason="mine")
        other, _owner = make_company("Other Rice", "otherrice")
        self.assertFalse(is_skipped(other, f"{self.key}-0054"))
        self.assertEqual(next_sale_invoice_no(other), f"{self.key}-0001")
