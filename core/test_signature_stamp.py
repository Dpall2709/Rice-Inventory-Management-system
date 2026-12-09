"""Digital signature and company stamp on the sales invoice PDF."""

import shutil
import tempfile
from io import BytesIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image as PILImage

from core.function import sale_invoice_pdf as pdf
from core.models import Company
from core.test_hamali_sync_numbering import _Base

MEDIA = tempfile.mkdtemp(prefix="lekha-test-media-")


def png(name, size=(120, 40), color=(20, 40, 160)):
    out = BytesIO()
    PILImage.new("RGB", size, color).save(out, format="PNG")
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA)
class SignatureStampTests(_Base):

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def upload(self):
        self.company.signature_image.save("sign.png", png("sign.png"), save=False)
        self.company.stamp_image.save("stamp.png", png("stamp.png", (80, 80), (200, 30, 30)), save=False)
        self.company.save()

    def images_in(self, company, **kwargs):
        """Images drawn in the signature area of the invoice."""
        drawn = []
        real = pdf._scaled_image

        def recording(field, max_w, max_h):
            image = real(field, max_w, max_h)
            if image is not None:
                drawn.append(field.name)
            return image

        sale = self.make_sale()
        with mock.patch.object(pdf, "_scaled_image", side_effect=recording):
            data = pdf.build_invoice_pdf(Company.objects.get(pk=company.pk), sale, **kwargs)
        self.assertTrue(data.startswith(b"%PDF"))
        return drawn

    def test_no_upload_prints_blank_space_to_sign(self):
        self.assertEqual(self.images_in(self.company), [])

    def test_uploaded_signature_and_stamp_appear_automatically(self):
        self.upload()
        drawn = self.images_in(self.company)
        self.assertEqual(len(drawn), 2)
        self.assertTrue(any("company_signature/" in name for name in drawn))
        self.assertTrue(any("company_stamp/" in name for name in drawn))

    def test_company_setting_hides_them(self):
        self.upload()
        self.company.show_stamp_on_invoice = False
        self.company.save()
        drawn = self.images_in(self.company)
        self.assertEqual(len(drawn), 1)
        self.assertIn("company_signature/", drawn[0])

    def test_choice_when_printing_overrides_setting(self):
        self.upload()
        self.assertEqual(self.images_in(self.company, show_signature=False, show_stamp=False), [])
        self.company.show_signature_on_invoice = False
        self.company.save()
        self.assertEqual(len(self.images_in(self.company, show_signature=True)), 2)

    def test_pdf_view_reads_print_choice(self):
        self.upload()
        sale = self.make_sale()
        with mock.patch.object(pdf, "build_invoice_pdf", return_value=b"%PDF-1.4") as build:
            self.client.get(reverse("sale_invoice_pdf", args=[sale.id]) + "?signature=0&stamp=1")
            self.assertEqual(build.call_args.kwargs, {"show_signature": False, "show_stamp": True})
            self.client.get(reverse("sale_invoice_pdf", args=[sale.id]))
            self.assertEqual(build.call_args.kwargs, {"show_signature": None, "show_stamp": None})
        page = self.client.get(reverse("sale_print", args=[sale.id]))
        self.assertContains(page, 'data-opt="signature"')
        self.assertContains(page, 'data-opt="stamp"')

    def test_upload_from_business_profile(self):
        page = self.client.get(reverse("accounts:business_profile"))
        self.assertEqual(page.status_code, 200)
        form = page.context["form"]
        data = {}
        for name, field in form.fields.items():
            value = form.initial.get(name, field.initial)
            if name in ("signature_image", "stamp_image", "logo") or value is None:
                continue
            if isinstance(value, bool):
                if value:
                    data[name] = "on"
                continue
            data[name] = value
        data["show_signature_on_invoice"] = "on"
        data.pop("show_stamp_on_invoice", None)                # unticked
        data["signature_image"] = png("mysign.png")
        data["stamp_image"] = SimpleUploadedFile("stamp.txt", b"not an image", content_type="text/plain")
        response = self.client.post(reverse("accounts:business_profile"), data)
        self.assertEqual(response.status_code, 200)            # stamp refused
        self.assertIn("stamp_image", response.context["form"].errors)

        data["signature_image"] = png("mysign.png")
        data["stamp_image"] = png("mystamp.png", (60, 60))
        response = self.client.post(reverse("accounts:business_profile"), data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["form"].errors)
        self.company.refresh_from_db()
        self.assertTrue(self.company.signature_image.name.startswith("company_signature/"))
        self.assertTrue(self.company.stamp_image.name.startswith("company_stamp/"))
        self.assertTrue(self.company.show_signature_on_invoice)
        self.assertFalse(self.company.show_stamp_on_invoice)
