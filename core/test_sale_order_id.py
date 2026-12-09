"""Order ID on the sale invoice, and the sale note printed in bold."""

from unittest import mock

from django.urls import reverse

from core.function import sale_invoice_pdf as pdf
from core.test_hamali_sync_numbering import _Base


class OrderIdAndNoteTests(_Base):

    def printed(self, sale):
        """(text, style name) of every paragraph on the invoice PDF."""
        out = []
        real_p = pdf._p

        def recording(text, style):
            out.append((str(text), style.name))
            return real_p(text, style)

        with mock.patch.object(pdf, "_p", side_effect=recording):
            data = pdf.build_invoice_pdf(self.company, sale)
        self.assertTrue(data.startswith(b"%PDF"))
        return out

    def test_order_id_saved_and_printed(self):
        sale = self.make_sale(order_id="  PO-7781 / A  ")
        self.assertEqual(sale.order_id, "PO-7781 / A")
        printed = self.printed(sale)
        texts = [t for t, _s in printed]
        self.assertIn("Order ID", texts)
        self.assertIn("PO-7781 / A", texts)

        page = self.client.get(reverse("sale_detail", args=[sale.id]))
        self.assertContains(page, "PO-7781 / A")
        listing = self.client.get(reverse("sale_list"), {"q": "PO-7781"})
        self.assertContains(listing, sale.invoice_no)
        form = self.client.get(reverse("edit_sale", args=[sale.id]))
        self.assertContains(form, 'name="order_id"')
        self.assertContains(form, 'value="PO-7781 / A"')

    def test_no_order_id_prints_no_row(self):
        sale = self.make_sale()
        self.assertNotIn("Order ID", [t for t, _s in self.printed(sale)])

    def test_note_is_bold_on_the_invoice(self):
        sale = self.make_sale(notes="Deliver to the back gate")
        notes = [(t, s) for t, s in self.printed(sale) if "Deliver to the back gate" in t]
        self.assertEqual(notes, [("Note: Deliver to the back gate", "bold")])

    def test_order_id_in_the_api(self):
        from api.serializers import SaleSerializer

        from django.test import RequestFactory

        sale = self.make_sale(order_id="PO-9")
        request = RequestFactory().get("/")
        request.user = self.user
        request.company = self.company
        self.assertEqual(SaleSerializer(sale, context={"request": request}).data["order_id"], "PO-9")
