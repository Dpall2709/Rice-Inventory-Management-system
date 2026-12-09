import re
from decimal import Decimal

from django import forms
from django.contrib.auth.models import User
from django.utils import timezone
from django.utils.formats import date_format
from django.contrib.auth.password_validation import validate_password
from django.utils.translation import gettext_lazy as _

from .utils import qty_str

from .models import (
    Broker, Company, Customer, Mill, Product, ProductCategory, Purchase, PurchaseItem, Sale, SaleItem, Unit,
)



# ==========================================
# Future Public Registration (Keep It)
# ==========================================
class CompanyRegistrationForm(forms.Form):

    company_name = forms.CharField(
        max_length=200,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": _("Company Name")
        })
    )

    owner_name = forms.CharField(
        max_length=200,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": _("Owner Name")
        })
    )

    email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            "class": "form-control",
            "placeholder": _("Email Address")
        })
    )

    mobile = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": _("Mobile Number")
        })
    )

    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": _("Username")
        })
    )

    password1 = forms.CharField(
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "placeholder": _("Password")
        }),
        validators=[validate_password]
    )

    password2 = forms.CharField(
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "placeholder": _("Confirm Password")
        })
    )

    def clean_company_name(self):
        company_name = self.cleaned_data["company_name"]

        if Company.objects.filter(company_name__iexact=company_name).exists():
            raise forms.ValidationError(_("Company already exists."))

        return company_name

    def clean_username(self):
        username = self.cleaned_data["username"]

        if User.objects.filter(username=username).exists():
            raise forms.ValidationError(_("Username already taken."))

        return username

    def clean_email(self):
        email = self.cleaned_data["email"]

        if User.objects.filter(email=email).exists():
            raise forms.ValidationError(_("Email already registered."))

        return email

    def clean(self):
        cleaned_data = super().clean()

        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")

        if password1 and password2:
            if password1 != password2:
                raise forms.ValidationError(_("Passwords do not match."))

        return cleaned_data


# ==========================================
# Company Management Form (Admin)
# ==========================================
class CompanyForm(forms.ModelForm):

    class Meta:

        model = Company

        fields = [
            "company_name",
            "owner_name",
            "email",
            "mobile",
            "gst_number",
            "address",
            "city",
            "state",
            "country",
            "pincode",
            "subscription_start",
            "subscription_end",
            "logo",
            "is_active",
        ]

        widgets = {

            "company_name": forms.TextInput(attrs={
                "class": "form-control"
            }),

            "owner_name": forms.TextInput(attrs={
                "class": "form-control"
            }),

            "email": forms.EmailInput(attrs={
                "class": "form-control"
            }),

            "mobile": forms.TextInput(attrs={
                "class": "form-control"
            }),

            "gst_number": forms.TextInput(attrs={
                "class": "form-control"
            }),

            "address": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 3
            }),

            "city": forms.TextInput(attrs={
                "class": "form-control"
            }),

            "state": forms.TextInput(attrs={
                "class": "form-control"
            }),

            "country": forms.TextInput(attrs={
                "class": "form-control"
            }),

            "pincode": forms.TextInput(attrs={
                "class": "form-control"
            }),

            "subscription_start": forms.DateInput(attrs={
                "class": "form-control",
                "type": "date"
            }),

            "subscription_end": forms.DateInput(attrs={
                "class": "form-control",
                "type": "date"
            }),

            "logo": forms.ClearableFileInput(attrs={
                "class": "form-control"
            }),

            "is_active": forms.CheckboxInput(attrs={
                "class": "form-check-input"
            }),

        }

    def clean_company_name(self):

        company_name = self.cleaned_data["company_name"]

        qs = Company.objects.filter(company_name__iexact=company_name)

        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise forms.ValidationError(_("Company name already exists."))

        return company_name


class CustomerForm(forms.ModelForm):

    class Meta:
        model = Customer

        fields = [
            "customer_name",
            "mobile",
            "email",
            "gst_number",
            "billing_address",
            "shipping_address",
            "city",
            "state",
            "country",
            "pincode",
            "opening_balance",
            "default_cash_discount_percent",
        ]

        widgets = {
            "customer_name": forms.TextInput(
                attrs={
                    "class": "form-control"
                }
            ),

            "mobile": forms.TextInput(
                attrs={
                    "class": "form-control"
                }
            ),

            "email": forms.EmailInput(
                attrs={
                    "class": "form-control"
                }
            ),

            "gst_number": forms.TextInput(
                attrs={
                    "class": "form-control"
                }
            ),

            "billing_address": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3
                }
            ),
            "shipping_address": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3
                }
            ),
            "city": forms.TextInput(
                attrs={
                    "class": "form-control"
                }
            ),

            "state": forms.TextInput(
                attrs={
                    "class": "form-control"
                }
            ),

            "country": forms.TextInput(
                attrs={
                    "class": "form-control"
                }
            ),

            "pincode": forms.TextInput(
                attrs={
                    "class": "form-control"
                }
            ),

            "opening_balance": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.01"
                }
            ),
        }
        labels = {
            "customer_name": _("Customer name"),
            "mobile": _("Mobile"),
            "email": _("Email"),
            "gst_number": _("GST number"),
            "billing_address": _("Billing address"),
            "shipping_address": _("Shipping address"),
            "city": _("City"),
            "state": _("State"),
            "country": _("Country"),
            "pincode": _("Pincode"),
            "opening_balance": _("Opening balance (₹)"),
            "default_cash_discount_percent": _("Usual cash discount (CD) %"),
        }
        help_texts = {
            "opening_balance": _("Amount this customer already owed you before using this software."),
            "default_cash_discount_percent": _("Filled into every new sale for this customer; you can change it per sale."),
            "shipping_address": _("Leave empty if it is the same as the billing address."),
            "state": _("Used to choose CGST + SGST (same state) or IGST (other state) on invoices."),
        }

    def clean_customer_name(self):
        return (self.cleaned_data.get("customer_name") or "").strip()

    def clean_mobile(self):
        raw = (self.cleaned_data.get("mobile") or "").strip()
        return MillForm.clean_mobile(self) if raw else ""

    def clean_gst_number(self):
        return MillForm.clean_gst_number(self)


# ==========================================
# Mill / Supplier
# ==========================================
class MillForm(forms.ModelForm):
    """
    Add and edit a supplier.

    Replaces the old hand-read `request.POST.get(...)` code, which accepted
    letters as a phone number and crashed with a 500 when the opening balance
    was not a number.
    """

    class Meta:
        model = Mill
        fields = [
            "mill_name",
            "owner_name",
            "mobile",
            "gst_number",
            "address",
            "city",
            "state",
            "opening_balance",
            "notes",
        ]
        widgets = {
            "mill_name": forms.TextInput(attrs={
                "class": "input", "placeholder": _("e.g. Satya Rice Mill"), "autofocus": True,
            }),
            "owner_name": forms.TextInput(attrs={"class": "input", "placeholder": _("Owner's name")}),
            "mobile": forms.TextInput(attrs={
                "class": "input", "placeholder": _("10-digit mobile"), "inputmode": "numeric",
            }),
            "gst_number": forms.TextInput(attrs={
                "class": "input", "placeholder": "10ABCDE1234F1Z5", "style": "text-transform:uppercase",
            }),
            "address": forms.Textarea(attrs={"class": "textarea", "rows": 2, "placeholder": _("Street, area")}),
            "city": forms.TextInput(attrs={"class": "input", "placeholder": _("City")}),
            "state": forms.TextInput(attrs={"class": "input", "placeholder": _("State")}),
            "opening_balance": forms.NumberInput(attrs={
                "class": "input", "step": "0.01", "placeholder": "0.00",
            }),
            "notes": forms.Textarea(attrs={
                "class": "textarea", "rows": 2, "placeholder": _("Anything you want to remember about this supplier"),
            }),
        }
        labels = {
            "mill_name": _("Mill / Supplier name"),
            "mobile": _("Mobile number"),
            "gst_number": _("GST number"),
            "opening_balance": _("Opening balance (₹)"),
        }
        help_texts = {
            "opening_balance": _("Amount you already owed this mill before using this software."),
            "gst_number": _("Optional. 15 characters."),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company or getattr(self.instance, "company", None)
        self.fields["mill_name"].required = True
        self.fields["mobile"].required = True

    def clean_mill_name(self):
        name = (self.cleaned_data["mill_name"] or "").strip()

        duplicates = Mill.objects.filter(company=self.company, mill_name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)

        if duplicates.exists():
            raise forms.ValidationError(_("You already have a supplier with this name."))

        return name

    def clean_mobile(self):
        raw = (self.cleaned_data.get("mobile") or "").strip()
        digits = "".join(ch for ch in raw if ch.isdigit())

        # Accept 0XXXXXXXXXX and +91XXXXXXXXXX, store the plain 10 digits.
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        elif len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]

        if len(digits) != 10:
            raise forms.ValidationError(_("Enter a 10-digit mobile number."))

        if digits[0] not in "6789":
            raise forms.ValidationError(_("An Indian mobile number starts with 6, 7, 8 or 9."))

        return digits

    def clean_gst_number(self):
        gst = (self.cleaned_data.get("gst_number") or "").strip().upper()
        if not gst:
            return ""

        if not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z][Z][0-9A-Z]", gst):
            raise forms.ValidationError(
                _("That does not look like a GST number. Format: 22AAAAA0000A1Z5")
            )

        return gst

    def clean_opening_balance(self):
        balance = self.cleaned_data.get("opening_balance") or 0
        if balance < 0:
            raise forms.ValidationError(_("Opening balance cannot be negative."))
        return balance


# ==========================================
# Purchase (bill received from a mill)
# ==========================================
def _round_off_choice(form, cleaned):
    """
    The round-off tick box. The page sends a `round_off_shown` marker with
    it, so an unticked box means "off". A post without the marker (an older
    screen, a script) keeps the current setting, or the company default for
    a new bill.
    """
    if "round_off_enabled" not in form.fields:
        return
    if form.data.get("round_off_shown") or form.data.get(form.add_prefix("round_off_enabled")):
        return
    if form.instance.pk:
        cleaned["round_off_enabled"] = form.instance.round_off_enabled
    else:
        company = getattr(form, "company", None)
        cleaned["round_off_enabled"] = getattr(company, "default_round_off", True)


class HamaliFieldsMixin:
    """
    Hamali rule fields on a purchase or sale form: basis, rate, times (and,
    on a sale, billed to the buyer). A new bill starts from the company's
    rule. A post without these fields (old app, API) keeps what the bill
    had - or the company's rule for a new bill - so nothing is lost.
    """

    hamali_side = "purchase"
    HAMALI_FIELDS = ("hamali_basis", "hamali_rate", "hamali_times")

    def setup_hamali(self):
        from core.services.hamali import company_defaults, hamali_enabled

        defaults = company_defaults(self.company, self.hamali_side)
        # Off in the business profile: no rule fields, the amount is typed.
        self.hamali_enabled = hamali_enabled(self.company, self.hamali_side)
        if "hamali_manual" in self.fields:
            self.fields["hamali_manual"].required = False
            self.fields["hamali_manual"].widget = forms.CheckboxInput(attrs={"data-hamali": "manual"})
            self.fields["hamali_manual"].label = _("I typed the amount myself (keep it)")
            self.fields["hamali_manual"].help_text = _(
                "Ticked by itself when you change the worked-out amount. Untick to work it out again."
            )
        names = list(self.HAMALI_FIELDS) + (["hamali_billed"] if "hamali_billed" in self.fields else [])
        for name in names:
            field = self.fields[name]
            field.required = False
            if name == "hamali_basis":
                field.widget = forms.Select(attrs={"class": "select", "data-hamali": "basis"}, choices=field.choices)
            elif name == "hamali_rate":
                field.widget = forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0", "data-hamali": "rate", "placeholder": "0"})
            elif name == "hamali_times":
                field.widget = forms.Select(attrs={"class": "select", "data-hamali": "times"}, choices=field.choices)
            elif name == "hamali_billed":
                field.widget = forms.CheckboxInput(attrs={"data-hamali": "billed"})
            if not self.is_bound and not self.instance.pk:
                key = name.replace("hamali_", "")
                self.initial.setdefault(name, defaults[key])
        self.fields["hamali_basis"].label = _("Hamali charged")
        self.fields["hamali_rate"].label = _("Hamali rate (₹)")
        self.fields["hamali_times"].label = _("Handled")
        self.fields["hamali_rate"].help_text = _("Leave 0 to type the amount by hand.")
        if "hamali_billed" in self.fields:
            self.fields["hamali_billed"].label = _("Charge hamali to the buyer on the invoice")

    def clean_hamali(self, cleaned):
        from core.services.hamali import company_defaults

        defaults = company_defaults(self.company, self.hamali_side)
        posted = "hamali_rate" in self.data or self.add_prefix("hamali_rate") in self.data
        for name in self.HAMALI_FIELDS + (("hamali_billed",) if "hamali_billed" in self.fields else ()):
            key = name.replace("hamali_", "")
            if not posted:
                cleaned[name] = getattr(self.instance, name) if self.instance.pk else defaults[key]
            elif name == "hamali_billed":
                cleaned[name] = bool(cleaned.get(name))
            elif cleaned.get(name) in (None, ""):
                cleaned[name] = defaults[key] if name != "hamali_rate" else 0
        if "hamali_manual" in self.fields:
            if posted:
                cleaned["hamali_manual"] = bool(cleaned.get("hamali_manual"))
            else:
                cleaned["hamali_manual"] = bool(self.instance.pk and self.instance.hamali_manual)
        if not getattr(self, "hamali_enabled", True):
            # Hamali switched off for this side: nothing is worked out.
            cleaned["hamali_rate"] = 0
        rate = cleaned.get("hamali_rate") or 0
        if rate < 0:
            self.add_error("hamali_rate", _("Cannot be negative."))
        if rate <= 0 and "hamali_manual" in self.fields:
            cleaned["hamali_manual"] = False
        if int(cleaned.get("hamali_times") or 1) not in (1, 2):
            self.add_error("hamali_times", _("Choose once or twice."))
        return cleaned


class ManualGSTMixin:
    """
    Manual CGST / SGST / IGST on a sale or purchase form. Leave a box empty to
    use the calculated figure. Any typed figure needs a reason, which goes to
    the audit trail.
    """

    GST_FIELDS = ("manual_cgst", "manual_sgst", "manual_igst")

    def setup_manual_gst(self):
        for name in self.GST_FIELDS + ("gst_adjust_reason",):
            self.fields[name].required = False
        for name, label in (("manual_cgst", "CGST"), ("manual_sgst", "SGST"), ("manual_igst", "IGST")):
            self.fields[name].label = _("%(head)s as on the bill (₹)") % {"head": label}
            self.fields[name].widget = forms.NumberInput(attrs={
                "class": "input", "step": "0.01", "min": "0",
                "placeholder": _("auto"), "data-manual-gst": name.split("_")[1],
            })
        if "manual_taxable" in self.fields:
            self.fields["manual_taxable"].required = False
            self.fields["manual_taxable"].label = _("Taxable amount as on the bill (₹)")
            self.fields["manual_taxable"].widget = forms.NumberInput(attrs={
                "class": "input", "step": "0.01", "min": "0",
                "placeholder": _("auto"), "data-manual-taxable": "1",
            })
        self.fields["gst_adjust_reason"].label = _("Reason for the change")
        self.fields["gst_adjust_reason"].widget = forms.TextInput(attrs={
            "class": "input", "data-manual-gst-reason": "1",
            "placeholder": _("e.g. Supplier rounds GST per line"),
        })

    def clean_manual_gst(self, cleaned):
        names = [n for n in ("manual_taxable",) + self.GST_FIELDS if n in self.fields]
        typed = [cleaned.get(name) for name in names]
        for name, value in zip(names, typed):
            if value is not None and value < 0:
                self.add_error(name, _("Cannot be negative."))
        if any(v is not None for v in typed) and not (cleaned.get("gst_adjust_reason") or "").strip():
            self.add_error("gst_adjust_reason", _("Say why the figures were changed - it is kept in the audit trail."))
        return cleaned


class PurchaseForm(HamaliFieldsMixin, ManualGSTMixin, forms.ModelForm):
    """
    The header of a purchase bill: which mill, their bill number, the date,
    how tax is charged, and the bill-level charges.

    It also carries two fields that are not on the model - what you paid at the
    moment of entry - so one screen records both the bill and the payment.
    """

    amount_paid_now = forms.DecimalField(
        required=False,
        min_value=0,
        decimal_places=2,
        label=_("Paid now (₹)"),
        widget=forms.NumberInput(attrs={
            "class": "input", "step": "0.01", "placeholder": "0.00",
        }),
        help_text=_("Leave empty if you have not paid anything yet."),
    )

    # ---- transport and labour: one box each, plus who paid it ----
    # Unticked (the usual case) the money is YOUR cost and the mill's bill stays
    # pure rice. Ticked, the mill charged it on its bill, so you owe it to them.
    transport_amount = forms.DecimalField(
        required=False, min_value=0, decimal_places=2, label=_("Transport / freight (₹)"),
        widget=forms.NumberInput(attrs={"class": "input", "step": "0.01", "placeholder": "0.00", "data-charge-amount": "transport"}),
    )
    transport_by_mill = forms.BooleanField(
        required=False, label=_("Mill charged this on the bill"),
        widget=forms.CheckboxInput(attrs={"data-charge-bymill": "transport"}),
    )

    labour_amount = forms.DecimalField(
        required=False, min_value=0, decimal_places=2, label=_("Labour / hamali (₹)"),
        widget=forms.NumberInput(attrs={"class": "input", "step": "0.01", "placeholder": "0.00", "data-charge-amount": "labour"}),
    )
    labour_by_mill = forms.BooleanField(
        required=False, label=_("Mill charged this on the bill"),
        widget=forms.CheckboxInput(attrs={"data-charge-bymill": "labour"}),
    )
    # Your own labour / hamali: paid on the spot (default) or still owed.
    # Unpaid it is still part of the cost; it shows as pending until marked
    # paid (PurchaseExpense.is_paid / paid_date).
    hamali_paid_now = forms.BooleanField(
        required=False, initial=True, label=_("Hamali paid now"),
        widget=forms.CheckboxInput(attrs={"data-hamali-paid": "1"}),
        help_text=_("Untick if the labour will be paid later - it is listed as pending under Unloading / hamali charges."),
    )

    expense_other = forms.DecimalField(
        required=False, min_value=0, decimal_places=2, label=_("Other expense (₹)"),
        widget=forms.NumberInput(attrs={"class": "input", "step": "0.01", "placeholder": "0.00", "data-expense": "other"}),
    )
    expense_other_note = forms.CharField(
        required=False, max_length=150, label=_("What was it for?"),
        widget=forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. brokerage, packing")}),
    )

    margin_percent = forms.DecimalField(
        required=False, min_value=0, max_value=100, decimal_places=2,
        label=_("Your margin (%)"),
        widget=forms.NumberInput(attrs={"class": "input", "step": "0.5", "data-margin": "1"}),
        help_text=_("Used to suggest a selling price from your real cost."),
    )

    payment_mode = forms.ChoiceField(
        required=False,
        label=_("Paid by"),
        choices=[("", "—"), ("Cash", _("Cash")), ("UPI", _("UPI")), ("Bank", _("Bank transfer")), ("Cheque", _("Cheque"))],
        widget=forms.Select(attrs={"class": "select"}),
    )

    class Meta:
        model = Purchase
        fields = [
            "mill",
            "invoice_no",
            "purchase_date",
            "tax_type",
            "discount_amount",
            "manual_taxable",
            "manual_cgst",
            "manual_sgst",
            "manual_igst",
            "gst_adjust_reason",
            "round_off_enabled",
            "scheme_note",
            "scheme_discount",
            "bonus_value",
            "hamali_basis",
            "hamali_rate",
            "hamali_times",
            "hamali_manual",
            "notes",
        ]
        widgets = {
            "mill": forms.Select(attrs={"class": "select", "data-quick-kind": "supplier", "data-supplier": "1", "autofocus": True}),
            "invoice_no": forms.TextInput(attrs={
                "class": "input", "placeholder": _("Number printed on the supplier's bill"),
            }),
            "purchase_date": forms.DateInput(attrs={"class": "input", "type": "date"}),
            "tax_type": forms.Select(attrs={"class": "select", "data-tax-type": "1"}),
            "discount_amount": forms.NumberInput(attrs={"class": "input", "step": "0.01", "placeholder": "0.00", "data-charge": "discount"}),
            "round_off_enabled": forms.CheckboxInput(attrs={"data-round-off": "1"}),
            "scheme_note": forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. Buy 100 get 2 free, Diwali cashback")}),
            "scheme_discount": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0", "placeholder": "0.00", "data-scheme": "discount"}),
            "bonus_value": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0", "placeholder": "0.00", "data-scheme": "bonus"}),
            "notes": forms.Textarea(attrs={"class": "textarea", "rows": 2, "placeholder": _("Anything to remember about this bill")}),
        }
        labels = {
            "round_off_enabled": _("Round the total to whole rupees"),
            "scheme_note": _("Scheme / offer"),
            "scheme_discount": _("Scheme discount / cashback (₹)"),
            "bonus_value": _("Other bonus received (₹)"),
            "mill": _("Supplier"),
            "invoice_no": _("Supplier's bill number"),
            "purchase_date": _("Bill date"),
            "tax_type": _("GST on this bill"),
            "discount_amount": _("Discount (₹)"),
        }
        help_texts = {
            "invoice_no": _("Type the number printed on the supplier's bill. No number on the bill? Leave it empty - it is filed under our own number (PUR-2026-0001...)."),
            "tax_type": _("Choose 'No GST' for a kacha bill."),
            "scheme_discount": _("Cashback, target discount or credit note against this bill. Comes off what you owe the supplier and off your cost."),
            "bonus_value": _("A benefit not on the bill (gift, cash incentive). Lowers your cost only; the supplier's balance does not change."),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company
        for name in ("scheme_note", "scheme_discount", "bonus_value", "round_off_enabled"):
            self.fields[name].required = False
        if company is not None and not self.is_bound and not self.instance.pk:
            self.initial.setdefault("round_off_enabled", company.default_round_off)
        self.setup_hamali()

        # Only this company's active mills may be chosen.
        self.fields["mill"].queryset = Mill.objects.filter(
            company=company, is_active=True
        ).order_by("mill_name")
        self.fields["mill"].empty_label = _("Select the supplier you bought from")
        self.fields["invoice_no"].required = False
        self.setup_manual_gst()

        self.fields["discount_amount"].required = False

        if company is not None and not self.is_bound:
            self.fields["margin_percent"].initial = company.default_margin_percent

    def clean_purchase_date(self):
        purchase_date = self.cleaned_data["purchase_date"]

        if purchase_date > timezone.localdate():
            raise forms.ValidationError(_("The bill date cannot be in the future."))

        return purchase_date

    def clean_discount_amount(self):
        return self.cleaned_data.get("discount_amount") or 0

    def clean_scheme_discount(self):
        return self.cleaned_data.get("scheme_discount") or 0

    def clean_bonus_value(self):
        return self.cleaned_data.get("bonus_value") or 0

    def clean_invoice_no(self):
        # Empty is allowed: the bill is then filed under our own yearly
        # reference (PUR-2026-0001...) when it is saved.
        return (self.cleaned_data.get("invoice_no") or "").strip()

    def clean(self):
        cleaned = super().clean()

        mill = cleaned.get("mill")
        invoice_no = cleaned.get("invoice_no")

        # Entering the same mill bill twice doubles your stock and your dues,
        # which is one of the easiest mistakes to make.
        if mill and invoice_no:
            duplicates = Purchase.objects.filter(
                company=self.company, mill=mill, invoice_no__iexact=invoice_no
            )
            if self.instance.pk:
                duplicates = duplicates.exclude(pk=self.instance.pk)

            existing = duplicates.first()
            if existing:
                raise forms.ValidationError(
                    _("%(mill)s already has bill “%(bill)s” dated %(date)s. "
                      "Check before saving it again.") % {
                        "mill": mill.mill_name,
                        "bill": invoice_no,
                        "date": date_format(existing.purchase_date, "d M Y"),
                    }
                )

        paid = cleaned.get("amount_paid_now") or 0
        if paid and not cleaned.get("payment_mode"):
            self.add_error("payment_mode", _("Choose how you paid."))

        # The "Hamali paid now" box is only read when the page showed it;
        # otherwise (None) a new bill counts as paid and an edit keeps what
        # the expense had.
        if self.data.get("hamali_paid_shown"):
            cleaned["hamali_paid_now"] = bool(cleaned.get("hamali_paid_now"))
        else:
            cleaned["hamali_paid_now"] = None

        _round_off_choice(self, cleaned)
        self.clean_hamali(cleaned)
        return self.clean_manual_gst(cleaned)


class PurchaseItemForm(forms.ModelForm):
    """One product line on the bill."""

    class Meta:
        model = PurchaseItem
        fields = ["product", "bag_weight", "bag_count", "free_bags", "purchase_price", "gst_percent",
                  "lot_number", "warehouse"]
        widgets = {
            "lot_number": forms.TextInput(attrs={"class": "input input-sm", "placeholder": _("Lot / batch no. (optional)"), "maxlength": "40"}),
            "warehouse": forms.Select(attrs={"class": "select select-sm"}),
            "product": forms.Select(attrs={"class": "select", "data-product": "1", "data-quick-kind": "product"}),
            "bag_weight": forms.NumberInput(attrs={"class": "input", "min": "0.001", "step": "0.001", "inputmode": "decimal", "data-cell": "bag_weight"}),
            "bag_count": forms.NumberInput(attrs={"class": "input", "min": "0", "step": "0.001", "inputmode": "decimal", "data-cell": "bag_count"}),
            "free_bags": forms.NumberInput(attrs={"class": "input", "min": "0", "step": "0.001", "inputmode": "decimal", "data-cell": "free", "placeholder": "0"}),
            "purchase_price": forms.NumberInput(attrs={"class": "input", "min": "0", "step": "0.001", "inputmode": "decimal", "data-cell": "rate"}),
            "gst_percent": forms.NumberInput(attrs={"class": "input", "min": "0", "max": "100", "step": "0.01", "data-cell": "gst"}),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company

        self.fields["product"].queryset = Product.objects.filter(
            company=company, is_active=True
        ).order_by("name")
        self.fields["product"].empty_label = _("Select product")

        # Filled from the product's own pack size when one is chosen.
        if not self.instance.pk:
            self.fields["bag_weight"].initial = 1
        else:
            # The model keeps packs received (paid + free); the form shows
            # the paid quantity and the free quantity side by side.
            self.initial["bag_count"] = self.instance.paid_quantity

        self.fields["bag_count"].label = _("Qty (paid)")
        self.fields["free_bags"].label = _("Free qty")
        self.fields["lot_number"].label = _("Lot / batch no.")

        # Godown: only this company's active warehouses; none set up beyond
        # the default one -> the box is not shown (empty = default warehouse).
        from core.models import Warehouse

        warehouses = Warehouse.objects.for_company(company).filter(is_active=True).order_by("-is_default", "name")
        if self.instance.pk and self.instance.warehouse_id:
            warehouses = warehouses | Warehouse.objects.filter(pk=self.instance.warehouse_id)
        if warehouses.count() > 1:
            self.fields["warehouse"].queryset = warehouses
            self.fields["warehouse"].empty_label = _("Default warehouse")
            self.fields["warehouse"].label = _("Warehouse")
        else:
            del self.fields["warehouse"]

        for name in self.fields:
            self.fields[name].required = False

    def clean(self):
        cleaned = super().clean()

        if cleaned.get("DELETE"):
            return cleaned

        product = cleaned.get("product")
        bags = cleaned.get("bag_count") or 0
        free = cleaned.get("free_bags") or 0
        if free < 0:
            self.add_error("free_bags", _("Cannot be negative."))
            free = 0
        weight = cleaned.get("bag_weight") or 0
        rate = cleaned.get("purchase_price") or 0

        # A completely empty row is simply ignored.
        if not product and not bags and not rate and not free:
            return cleaned

        if not product:
            self.add_error("product", _("Choose which product this line is for."))
        # A line can be entirely free (bonus packs): then no rate is needed.
        if bags <= 0 and free <= 0:
            self.add_error("bag_count", _("Enter the quantity."))
        if weight <= 0:
            self.add_error("bag_weight", _("Enter the pack size (1 if bought per unit)."))
        if rate <= 0 and bags > 0:
            self.add_error("purchase_price", _("Enter the rate."))

        # Stored as packs received: paid + free.
        cleaned["purchase_price"] = rate
        cleaned["free_bags"] = free
        cleaned["bag_count"] = bags + free
        return cleaned


class BasePurchaseItemFormSet(forms.BaseInlineFormSet):
    """Makes sure a bill has at least one real line."""

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        filled = 0
        for form in self.forms:
            if self.can_delete and self._should_delete_form(form):
                continue
            data = form.cleaned_data
            if data.get("product") and (data.get("bag_count") or 0) > 0:
                filled += 1

        if filled == 0:
            raise forms.ValidationError(_("Add at least one product line to this bill."))


PurchaseItemFormSet = forms.inlineformset_factory(
    Purchase,
    PurchaseItem,
    form=PurchaseItemForm,
    formset=BasePurchaseItemFormSet,
    extra=1,
    can_delete=True,
)


# ==========================================
# Broker
# ==========================================
class BrokerForm(forms.ModelForm):
    """Add and edit a broker, with his usual commission."""

    class Meta:
        model = Broker
        fields = [
            "broker_name",
            "mobile",
            "city",
            "address",
            "gst_number",
            "commission_type",
            "commission_rate",
            "default_cash_discount_type",
            "default_cash_discount_percent",
            "show_cd_on_invoice",
            "show_brokerage_on_invoice",
            "opening_balance",
            "notes",
        ]
        widgets = {
            "broker_name": forms.TextInput(attrs={"class": "input", "autofocus": True}),
            "mobile": forms.TextInput(attrs={"class": "input", "inputmode": "numeric", "placeholder": _("10-digit mobile")}),
            "city": forms.TextInput(attrs={"class": "input"}),
            "address": forms.Textarea(attrs={"class": "textarea", "rows": 2}),
            "gst_number": forms.TextInput(attrs={"class": "input", "style": "text-transform:uppercase"}),
            "commission_type": forms.Select(attrs={"class": "select"}),
            "commission_rate": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0"}),
            "default_cash_discount_percent": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0"}),
            "opening_balance": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0"}),
            "notes": forms.Textarea(attrs={"class": "textarea", "rows": 2}),
        }
        labels = {
            "broker_name": _("Broker name"),
            "mobile": _("Mobile number"),
            "city": _("City"),
            "address": _("Address"),
            "gst_number": _("GST number"),
            "commission_type": _("Commission is charged"),
            "commission_rate": _("Commission rate"),
            "default_cash_discount_percent": _("Cash discount (CD) rate on his sales"),
            "default_cash_discount_type": _("His CD is"),
            "show_cd_on_invoice": _("Print CD on the invoice"),
            "show_brokerage_on_invoice": _("Print brokerage on the invoice"),
            "opening_balance": _("Opening balance (₹)"),
            "notes": _("Notes"),
        }
        help_texts = {
            "commission_rate": _("His usual rate, e.g. 0.10 per kg. You can change it on each sale."),
            "default_cash_discount_percent": _("Filled into each sale he brings, e.g. 1.5 (%), 500 (₹) or 20 (₹ per ton)."),
            "show_cd_on_invoice": _("Shown below the invoice total as “Less: Cash discount”. Each sale can change it."),
            "show_brokerage_on_invoice": _("Shown below the invoice total as “Less: Brokerage” when the party pays the broker. Each sale can change it."),
            "opening_balance": _("Commission you already owed him before using this software."),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company or getattr(self.instance, "company", None)
        self.fields["mobile"].required = False
        self.fields["default_cash_discount_type"] = forms.ChoiceField(
            choices=Sale.CD_TYPES, required=False, label=self.Meta.labels["default_cash_discount_type"],
            widget=forms.Select(attrs={"class": "select"}),
            initial=self.instance.default_cash_discount_type or Sale.CD_PERCENT,
        )
        for name in ("show_cd_on_invoice", "show_brokerage_on_invoice"):
            widget = forms.NullBooleanSelect(attrs={"class": "select"})
            widget.choices = [("unknown", _("As in the business profile")), ("true", _("Yes, print it")), ("false", _("No"))]
            self.fields[name] = forms.NullBooleanField(
                required=False, widget=widget, label=self.Meta.labels[name], help_text=self.Meta.help_texts[name],
            )
        self.fields["default_cash_discount_percent"].required = False

    def _kept(self, name, value):
        """A setting the page did not send keeps what the broker had."""
        if self.add_prefix(name) not in self.data and self.instance.pk:
            return getattr(self.instance, name)
        return value

    def clean_default_cash_discount_type(self):
        value = self._kept("default_cash_discount_type", self.cleaned_data.get("default_cash_discount_type"))
        return value or Sale.CD_PERCENT

    def clean_show_cd_on_invoice(self):
        return self._kept("show_cd_on_invoice", self.cleaned_data.get("show_cd_on_invoice"))

    def clean_show_brokerage_on_invoice(self):
        return self._kept("show_brokerage_on_invoice", self.cleaned_data.get("show_brokerage_on_invoice"))

    def clean(self):
        cleaned = super().clean()
        cd = cleaned.get("default_cash_discount_percent")
        if cd is None:
            cleaned["default_cash_discount_percent"] = 0
        elif cd < 0:
            self.add_error("default_cash_discount_percent", _("Cannot be negative."))
        elif cleaned.get("default_cash_discount_type", Sale.CD_PERCENT) == Sale.CD_PERCENT and cd > 100:
            self.add_error("default_cash_discount_percent", _("Cannot be more than 100%."))
        return cleaned

    def clean_broker_name(self):
        name = (self.cleaned_data["broker_name"] or "").strip()
        duplicates = Broker.objects.filter(company=self.company, broker_name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError(_("You already have a broker with this name."))
        return name

    def clean_mobile(self):
        raw = (self.cleaned_data.get("mobile") or "").strip()
        if not raw:
            return ""
        return MillForm.clean_mobile(self)

    def clean_gst_number(self):
        return MillForm.clean_gst_number(self)

    def clean_opening_balance(self):
        balance = self.cleaned_data.get("opening_balance") or 0
        if balance < 0:
            raise forms.ValidationError(_("Opening balance cannot be negative."))
        return balance

    def clean_commission_rate(self):
        rate = self.cleaned_data.get("commission_rate") or 0
        if rate < 0:
            raise forms.ValidationError(_("Commission cannot be negative."))
        return rate


# ==========================================
# Sale (invoice to a customer)
# ==========================================
PAYMENT_MODE_CHOICES = [
    ("", "—"),
    ("Cash", _("Cash")),
    ("UPI", _("UPI")),
    ("Bank", _("Bank transfer")),
    ("Cheque", _("Cheque")),
]


class SaleForm(HamaliFieldsMixin, ManualGSTMixin, forms.ModelForm):
    hamali_side = "sale"

    """
    The header of a sale invoice: who is buying, through which broker, the
    truck, transport, and money received on the spot.
    """

    class Meta:
        model = Sale
        fields = [
            "customer",
            "sale_date",
            "due_date",
            "order_id",
            "tax_type",
            "broker",
            "collect_from",
            "broker_commission_type",
            "broker_commission_rate",
            "vehicle_number",
            "driver_name",
            "driver_mobile",
            "transporter_name",
            "freight_borne_by",
            "freight_amount",
            "freight_customer_share",
            "freight_advance_recover",
            "transport_rate_per_ton",
            "transport_paid_by_dealer",
            "transport_paid_by_customer",
            "loading_weight_kg",
            "loading_charge",
            "hamali_basis",
            "hamali_rate",
            "hamali_times",
            "hamali_manual",
            "hamali_billed",
            "freight_rate_basis",
            "freight_basis_qty",
            "show_cd_on_invoice",
            "show_brokerage_on_invoice",
            "broker_paid_by",
            "cash_discount_type",
            "cash_discount_percent",
            "round_off_enabled",
            "advance_received",
            "advance_mode",
            "manual_cgst",
            "manual_sgst",
            "manual_igst",
            "gst_adjust_reason",
            "notes",
        ]
        widgets = {
            "customer": forms.Select(attrs={"class": "select", "data-customer": "1", "data-quick-kind": "customer", "autofocus": True}),
            "sale_date": forms.DateInput(attrs={"class": "input", "type": "date"}, format="%Y-%m-%d"),
            "due_date": forms.DateInput(attrs={"class": "input", "type": "date"}, format="%Y-%m-%d"),
            "order_id": forms.TextInput(attrs={"class": "input", "maxlength": "50", "placeholder": "PO-1234"}),
            "tax_type": forms.Select(attrs={"class": "select", "data-tax-type": "1"}),
            "broker": forms.Select(attrs={"class": "select", "data-broker": "1"}),
            "broker_commission_type": forms.Select(attrs={"class": "select", "data-commission-type": "1"}),
            "broker_commission_rate": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0", "data-commission-rate": "1"}),
            "vehicle_number": forms.TextInput(attrs={"class": "input", "placeholder": "BR 01 AB 1234", "style": "text-transform:uppercase"}),
            "driver_name": forms.TextInput(attrs={"class": "input"}),
            "driver_mobile": forms.TextInput(attrs={"class": "input", "inputmode": "numeric"}),
            "transporter_name": forms.TextInput(attrs={"class": "input"}),
            "transport_rate_per_ton": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0", "data-transport": "rate"}),
            "freight_amount": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0", "data-transport": "amount"}),
            "freight_customer_share": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0", "data-transport": "share"}),
            "transport_paid_by_dealer": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0", "data-transport": "dealer"}),
            "transport_paid_by_customer": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0", "data-transport": "customer"}),
            "freight_borne_by": forms.Select(attrs={"class": "select", "data-freight-by": "1"}),
            "loading_charge": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0", "data-loading": "1"}),
            "loading_weight_kg": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0", "data-loading-weight": "1"}),
            "collect_from": forms.Select(attrs={"class": "select", "data-collect-from": "1"}),
            "broker_paid_by": forms.Select(attrs={"class": "select", "data-broker-paid-by": "1"}),
            "cash_discount_type": forms.Select(attrs={"class": "select", "data-cd-type": "1"}),
            "cash_discount_percent": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0", "data-cd": "1"}),
            "round_off_enabled": forms.CheckboxInput(attrs={"data-round-off": "1"}),
            "freight_advance_recover": forms.CheckboxInput(attrs={"data-advance-recover": "1"}),
            "freight_rate_basis": forms.Select(attrs={"class": "select", "data-transport": "basis"}),
            "freight_basis_qty": forms.HiddenInput(attrs={"data-transport": "basis-qty"}),
            "show_cd_on_invoice": forms.CheckboxInput(attrs={"data-show-on-invoice": "cd"}),
            "show_brokerage_on_invoice": forms.CheckboxInput(attrs={"data-show-on-invoice": "brokerage"}),
            "advance_received": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0", "data-advance": "1"}),
            "advance_mode": forms.Select(attrs={"class": "select"}, choices=PAYMENT_MODE_CHOICES),
            "notes": forms.Textarea(attrs={"class": "textarea", "rows": 2, "placeholder": _("Anything to remember about this sale")}),
        }
        labels = {
            "customer": _("Customer"),
            "sale_date": _("Invoice date"),
            "due_date": _("Payment due by"),
            "order_id": _("Order ID"),
            "tax_type": _("GST on this invoice"),
            "broker": _("Broker"),
            "broker_commission_type": _("Commission"),
            "broker_commission_rate": _("Commission rate"),
            "vehicle_number": _("Vehicle number"),
            "driver_name": _("Driver name"),
            "driver_mobile": _("Driver mobile"),
            "transporter_name": _("Transporter"),
            "transport_rate_per_ton": _("Freight rate (₹)"),
            "freight_rate_basis": _("Rate is"),
            "freight_amount": _("Total freight (₹)"),
            "freight_customer_share": _("Buyer's share of freight (₹)"),
            "transport_paid_by_dealer": _("Freight / advance paid by you to the transporter (₹)"),
            "transport_paid_by_customer": _("Freight the buyer paid the transporter (₹)"),
            "freight_borne_by": _("Freight arrangement"),
            "show_cd_on_invoice": _("Show CD on invoice"),
            "show_brokerage_on_invoice": _("Show brokerage on invoice"),
            "loading_charge": _("Loading / handling charge (₹)"),
            "loading_weight_kg": _("Weighbridge weight at loading (kg)"),
            "collect_from": _("Who pays us"),
            "broker_paid_by": _("Who pays the broker"),
            "cash_discount_type": _("Cash discount (CD) is"),
            "cash_discount_percent": _("CD rate"),
            "round_off_enabled": _("Round the total to whole rupees"),
            "freight_advance_recover": _("Recover our advance from the buyer"),
            "advance_received": _("Received now (₹)"),
            "advance_mode": _("Received by"),
            "notes": _("Notes"),
        }
        help_texts = {
            "due_date": _("Optional. Unpaid invoices past this date are shown as overdue."),
            "order_id": _("Optional - the buyer's order / PO number. Printed on the invoice."),
            "tax_type": _("Filled from the customer's state. Choose 'No GST' for a bill of supply."),
            "broker": _("Optional. The invoice still goes to the customer. His usual CD and brokerage fill in below - change them for this truck if the deal is different."),
            "broker_commission_rate": _("For this truck. Can be changed again at unloading."),
            "advance_received": _("Money the customer paid at the time of sale. Later payments are added from the invoice page."),
            "loading_charge": _("What you pay the labour for loading this truck - counted in profit. With a hamali rate it is worked out as quantity × rate × times."),
            "loading_weight_kg": _("Leave empty if it equals quantity × pack size."),
            "freight_amount": _("Leave empty to use quantity × rate. A total typed here is re-worked in proportion when the quantity changes, and its rate per unit is kept."),
            "show_cd_on_invoice": _("Printed below the total as “Less: Cash discount” and “Net payable”. GST and the invoice total do not change."),
            "show_brokerage_on_invoice": _("Printed below the total as “Less: Brokerage” when the party pays the broker."),
            "freight_customer_share": _("Only for shared freight: the part the buyer pays. It is added to the invoice."),
            "transport_paid_by_customer": _("Money the buyer paid the transporter on your behalf - cut from what they owe you."),
            "collect_from": _("Through a broker, he usually collects from the party, keeps his brokerage, cuts the CD and pays you the rest."),
            "cash_discount_percent": _("% (e.g. 1.5), rupees, or rupees per ton - as chosen above. Never printed on the invoice."),
            "freight_advance_recover": _("Ticked: all freight is the buyer's, so the advance you paid is added to what they owe. Unticked: the advance is your share."),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company

        customers = Customer.objects.filter(company=company, is_active=True)
        brokers = Broker.objects.filter(company=company, is_active=True)
        # On edit, keep a since-deactivated customer or broker selectable.
        if self.instance.pk:
            if self.instance.customer_id:
                customers = customers | Customer.objects.filter(pk=self.instance.customer_id)
            if self.instance.broker_id:
                brokers = brokers | Broker.objects.filter(pk=self.instance.broker_id)

        self.fields["customer"].queryset = customers.order_by("customer_name")
        self.fields["customer"].empty_label = _("Select the customer")
        self.fields["customer"].required = True

        self.fields["broker"].queryset = brokers.order_by("broker_name")
        self.fields["broker"].empty_label = _("Direct sale (no broker)")

        self.fields["broker_commission_type"].choices = Broker.COMMISSION_TYPES
        self.fields["broker_commission_type"].required = False
        self.fields["advance_mode"].required = False

        for name in ("transport_rate_per_ton", "transport_paid_by_dealer",
                     "transport_paid_by_customer", "advance_received", "broker_commission_rate",
                     "loading_charge", "cash_discount_percent", "freight_borne_by", "broker_paid_by",
                     "collect_from", "loading_weight_kg", "freight_amount", "freight_customer_share",
                     "cash_discount_type", "round_off_enabled", "freight_advance_recover",
                     "freight_rate_basis", "freight_basis_qty", "show_cd_on_invoice",
                     "show_brokerage_on_invoice"):
            self.fields[name].required = False

        # Who pays the transporter, grouped so the choice reads clearly.
        self.fields["freight_borne_by"].choices = freight_choices_grouped()

        if company is not None and not self.is_bound and not self.instance.pk:
            from core.services.sale_service import invoice_print_defaults

            self.initial.setdefault("round_off_enabled", company.default_round_off)
            printing = invoice_print_defaults(company)
            self.initial.setdefault("show_cd_on_invoice", printing["cd"])
            self.initial.setdefault("show_brokerage_on_invoice", printing["brokerage"])

        self.setup_hamali()
        self.setup_manual_gst()

    def clean_freight_borne_by(self):
        return self.cleaned_data.get("freight_borne_by") or Sale.FREIGHT_US

    def clean_freight_rate_basis(self):
        return (self.cleaned_data.get("freight_rate_basis")
                or (self.instance.freight_rate_basis if self.instance.pk else "")
                or Sale.FREIGHT_RATE_TON)

    def _blank(self, name):
        """True when the page sent nothing (or an empty box) for this field."""
        raw = self.data.get(self.add_prefix(name))
        return raw is None or str(raw).strip() == ""

    def clean_cash_discount_type(self):
        return self.cleaned_data.get("cash_discount_type") or Sale.CD_PERCENT

    def clean_broker_paid_by(self):
        return self.cleaned_data.get("broker_paid_by") or Sale.BROKER_PAID_BY_US

    def clean_sale_date(self):
        sale_date = self.cleaned_data["sale_date"]
        if sale_date > timezone.localdate():
            raise forms.ValidationError(_("The invoice date cannot be in the future."))
        return sale_date

    def clean_vehicle_number(self):
        return (self.cleaned_data.get("vehicle_number") or "").strip().upper()

    def clean_order_id(self):
        return " ".join((self.cleaned_data.get("order_id") or "").split())

    def clean_driver_mobile(self):
        raw = (self.cleaned_data.get("driver_mobile") or "").strip()
        digits = "".join(ch for ch in raw if ch.isdigit())
        if raw and len(digits) < 10:
            raise forms.ValidationError(_("Enter a 10-digit mobile number."))
        return digits[-10:] if digits else ""

    def clean(self):
        cleaned = super().clean()

        for name in ("transport_rate_per_ton", "transport_paid_by_dealer",
                     "transport_paid_by_customer", "advance_received", "broker_commission_rate",
                     "loading_charge", "cash_discount_percent", "freight_amount", "freight_customer_share"):
            value = cleaned.get(name)
            if value is None:
                cleaned[name] = 0
            elif value < 0:
                self.add_error(name, _("Cannot be negative."))

        if (cleaned.get("advance_received") or 0) > 0 and not cleaned.get("advance_mode"):
            self.add_error("advance_mode", _("Choose how the money was received."))

        sale_date = cleaned.get("sale_date")
        due_date = cleaned.get("due_date")
        if sale_date and due_date and due_date < sale_date:
            self.add_error("due_date", _("The due date cannot be before the invoice date."))

        if cleaned.get("cash_discount_type") == Sale.CD_PERCENT and (cleaned.get("cash_discount_percent") or 0) > 100:
            self.add_error("cash_discount_percent", _("Cannot be more than 100%."))

        # Only a broker can collect; a direct sale is always paid by the customer.
        if not cleaned.get("broker"):
            cleaned["collect_from"] = Sale.COLLECT_FROM_CUSTOMER
        elif not cleaned.get("collect_from"):
            cleaned["collect_from"] = Sale.COLLECT_FROM_BROKER

        weight = cleaned.get("loading_weight_kg")
        if weight is not None and weight <= 0:
            cleaned["loading_weight_kg"] = None

        broker = cleaned.get("broker")
        if broker and not cleaned.get("broker_commission_type"):
            cleaned["broker_commission_type"] = broker.commission_type
        # The broker's usual deal fills whatever was left empty - nobody has
        # to type his commission or CD twice.
        if broker:
            if self._blank("broker_commission_rate"):
                cleaned["broker_commission_rate"] = broker.commission_rate
                if self._blank("broker_commission_type"):
                    cleaned["broker_commission_type"] = broker.commission_type
            if self._blank("cash_discount_percent"):
                cleaned["cash_discount_type"] = broker.default_cash_discount_type or Sale.CD_PERCENT
                cleaned["cash_discount_percent"] = broker.default_cash_discount_percent or 0

        # Print CD / brokerage below the invoice total: read from the page
        # when it showed the boxes, else kept (edit) or the broker's /
        # business default (new sale).
        if not self.data.get("invoice_lines_shown"):
            if self.instance.pk:
                cleaned["show_cd_on_invoice"] = self.instance.show_cd_on_invoice
                cleaned["show_brokerage_on_invoice"] = self.instance.show_brokerage_on_invoice
            else:
                from core.services.sale_service import invoice_print_defaults

                printing = invoice_print_defaults(self.company, broker)
                cleaned["show_cd_on_invoice"] = printing["cd"]
                cleaned["show_brokerage_on_invoice"] = printing["brokerage"]

        if cleaned.get("freight_borne_by") != Sale.FREIGHT_SHARED:
            cleaned["freight_customer_share"] = 0

        # The rate per unit is the source of truth: on an edit where only
        # the rate was changed, the old typed total gives way to it.
        if self.instance.pk:
            amount = cleaned.get("freight_amount") or 0
            rate = cleaned.get("transport_rate_per_ton") or 0
            if (amount > 0 and amount == self.instance.freight_amount and rate > 0
                    and rate != self.instance.transport_rate_per_ton):
                cleaned["freight_amount"] = 0
                cleaned["freight_basis_qty"] = None

        _round_off_choice(self, cleaned)
        self.clean_hamali(cleaned)
        return self.clean_manual_gst(cleaned)


def freight_choices_grouped():
    """The freight arrangements, grouped by who pays the transporter."""
    from core.services.sale_service import FREIGHT_RESPONSIBILITY

    labels = dict(Sale.FREIGHT_CHOICES)
    groups = [
        ("company", _("Paid by us (company)")),
        ("split", _("Split between us and the customer")),
        ("customer", _("Paid by the customer")),
        ("supplier", _("Paid by the supplier")),
    ]
    return [
        (title, [(value, labels[value]) for value, _label in Sale.FREIGHT_CHOICES
                 if FREIGHT_RESPONSIBILITY.get(value) == key])
        for key, title in groups
    ]


class SaleItemForm(forms.ModelForm):
    """One product line on the customer's invoice."""

    class Meta:
        model = SaleItem
        fields = ["product", "bag_weight", "bag_count", "rate_per_kg", "gst_percent", "purchase_item"]
        widgets = {
            "product": forms.Select(attrs={"class": "select", "data-product": "1", "data-quick-kind": "product"}),
            "bag_weight": forms.NumberInput(attrs={"class": "input", "min": "0.001", "step": "0.001", "inputmode": "decimal", "data-cell": "bag_weight"}),
            "bag_count": forms.NumberInput(attrs={"class": "input", "min": "0", "step": "0.001", "inputmode": "decimal", "data-cell": "bag_count"}),
            "rate_per_kg": forms.NumberInput(attrs={"class": "input", "min": "0", "step": "0.001", "inputmode": "decimal", "data-cell": "rate"}),
            "gst_percent": forms.NumberInput(attrs={"class": "input", "min": "0", "max": "100", "step": "0.01", "data-cell": "gst"}),
            "purchase_item": forms.Select(attrs={"class": "select", "data-lot": "1"}),
        }

    def __init__(self, *args, company=None, lots=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company

        self.fields["product"].queryset = Product.objects.filter(
            company=company, is_active=True
        ).order_by("name") | Product.objects.filter(
            pk=getattr(self.instance, "product_id", None) or 0
        )
        self.fields["product"].empty_label = _("Select product")

        self.fields["purchase_item"].queryset = (
            PurchaseItem.objects.for_company(company).exclude(purchase__status="cancelled")
            .select_related("purchase", "purchase__mill")
        )
        self.fields["purchase_item"].empty_label = _("Oldest stock first (auto)")
        self.fields["purchase_item"].label_from_instance = lambda lot: (
            f"{lot.purchase.invoice_no} · {lot.purchase.mill.mill_name} · "
            f"pack {qty_str(lot.bag_weight)} · ₹{qty_str(lot.purchase_price)}"
        )

        if not self.instance.pk:
            self.fields["bag_weight"].initial = 1

        for name in self.fields:
            self.fields[name].required = False

    def clean(self):
        cleaned = super().clean()

        if cleaned.get("DELETE"):
            return cleaned

        product = cleaned.get("product")
        bags = cleaned.get("bag_count") or 0
        weight = cleaned.get("bag_weight") or 0
        rate = cleaned.get("rate_per_kg") or 0

        if not product and not bags and not rate:
            return cleaned

        if not product:
            self.add_error("product", _("Choose which product this line is for."))
        if bags <= 0:
            self.add_error("bag_count", _("Enter the quantity."))
        if weight <= 0:
            self.add_error("bag_weight", _("Enter the pack size (1 if sold per unit)."))
        if rate <= 0:
            self.add_error("rate_per_kg", _("Enter the selling rate."))
        if (cleaned.get("gst_percent") or 0) < 0:
            self.add_error("gst_percent", _("Cannot be negative."))

        return cleaned


class BaseSaleItemFormSet(forms.BaseInlineFormSet):
    """An invoice needs at least one real line."""

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        filled = 0
        for form in self.forms:
            if self.can_delete and self._should_delete_form(form):
                continue
            data = form.cleaned_data
            if data.get("product") and (data.get("bag_count") or 0) > 0:
                filled += 1

        if filled == 0:
            raise forms.ValidationError(_("Add at least one product line to this invoice."))

    def filled_items(self):
        """Unsaved SaleItem objects for every real, non-deleted line."""
        items = []
        for form in self.forms:
            if self.can_delete and self._should_delete_form(form):
                continue
            data = form.cleaned_data
            if not data.get("product") or not (data.get("bag_count") or 0):
                continue
            items.append(SaleItem(
                product=data["product"],
                bag_weight=data.get("bag_weight") or 0,
                bag_count=data.get("bag_count") or 0,
                rate_per_kg=data.get("rate_per_kg") or 0,
                gst_percent=data.get("gst_percent") or 0,
                purchase_item=data.get("purchase_item"),
            ))
        return items


SaleItemFormSet = forms.inlineformset_factory(
    Sale,
    SaleItem,
    form=SaleItemForm,
    formset=BaseSaleItemFormSet,
    fields=["product", "bag_weight", "bag_count", "rate_per_kg", "gst_percent", "purchase_item"],
    extra=1,
    can_delete=True,
)


class SettlementForm(forms.ModelForm):
    """
    After the truck is unloaded: the weight the party received, their cash
    discount, freight they paid the driver, and any other cut. This turns the
    invoice into what the party really owes.
    """

    class Meta:
        model = Sale
        fields = [
            "unload_date",
            "received_weight_kg",
            "cash_discount_type",
            "cash_discount_percent",
            "broker_commission_type",
            "broker_commission_rate",
            "broker_paid_by",
            "transport_paid_by_customer",
            "other_deductions",
            "other_deductions_note",
            "received_bags",
            "freight_on_received",
            "transport_deduction",
            "transport_deduction_note",
        ]
        widgets = {
            "received_bags": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0", "data-received-bags": "1"}),
            "freight_on_received": forms.CheckboxInput(attrs={"data-freight-received": "1"}),
            "transport_deduction": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0"}),
            "transport_deduction_note": forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. 2 bags short, late by a day")}),
            "broker_commission_type": forms.Select(attrs={"class": "select"}),
            "broker_commission_rate": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0"}),
            "unload_date": forms.DateInput(attrs={"class": "input", "type": "date"}, format="%Y-%m-%d"),
            "received_weight_kg": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0", "data-received": "1"}),
            "cash_discount_type": forms.Select(attrs={"class": "select", "data-cd-type": "1"}),
            "cash_discount_percent": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0", "data-cd": "1"}),
            "broker_paid_by": forms.Select(attrs={"class": "select"}),
            "transport_paid_by_customer": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0"}),
            "other_deductions": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0"}),
            "other_deductions_note": forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. moisture, quality claim")}),
        }
        labels = {
            "unload_date": _("Unloaded on"),
            "received_weight_kg": _("Weight the party received (kg)"),
            "cash_discount_type": _("Cash discount (CD) is"),
            "cash_discount_percent": _("CD rate"),
            "broker_commission_type": _("Brokerage charged"),
            "broker_commission_rate": _("Brokerage rate"),
            "broker_paid_by": _("Who pays the broker"),
            "transport_paid_by_customer": _("Freight the party paid the driver (₹)"),
            "other_deductions": _("Other deductions (₹)"),
            "other_deductions_note": _("Reason"),
            "received_bags": _("Bags / packs the party received"),
            "freight_on_received": _("Pay freight on the quantity received"),
            "transport_deduction": _("Deduction from the transporter (₹)"),
            "transport_deduction_note": _("Reason for the deduction"),
        }
        help_texts = {
            "received_weight_kg": _("From the party's weighbridge slip. The shortage in transit is your loss."),
            "transport_paid_by_customer": _("The balance fare the party paid on unloading and will cut from your payment."),
            "cash_discount_percent": _("As agreed for this truck - it can differ from the usual rate."),
            "broker_commission_rate": _("As charged on this truck, e.g. 0.10 per kg."),
            "received_bags": _("Leave empty if every bag arrived."),
            "freight_on_received": _("Ticked: the freight is worked out again on the weight (or bags) received, at the same rate."),
            "transport_deduction": _("Shortage, damage or late delivery cut from the transporter's fare. Lowers your freight cost; the party's bill does not change."),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unload_date"].required = True
        self.fields["received_weight_kg"].required = True
        self.fields["broker_commission_type"].choices = Broker.COMMISSION_TYPES
        for name in ("cash_discount_percent", "transport_paid_by_customer", "other_deductions",
                     "broker_commission_type", "broker_commission_rate", "broker_paid_by",
                     "cash_discount_type", "received_bags", "freight_on_received",
                     "transport_deduction", "transport_deduction_note"):
            self.fields[name].required = False
        if not self.instance.broker_id:
            for name in ("broker_commission_type", "broker_commission_rate", "broker_paid_by"):
                self.fields.pop(name)

    def clean(self):
        cleaned = super().clean()
        # A brokerage field that was not sent at all keeps the sale's value.
        for name in ("broker_commission_type", "broker_commission_rate", "broker_paid_by"):
            if name in self.fields and name not in self.data:
                cleaned[name] = getattr(self.instance, name)

        for name in ("cash_discount_percent", "transport_paid_by_customer", "other_deductions", "broker_commission_rate",
                     "transport_deduction"):
            if name not in self.fields:
                continue
            value = cleaned.get(name)
            if value is None:
                cleaned[name] = 0
            elif value < 0:
                self.add_error(name, _("Cannot be negative."))

        if not cleaned.get("cash_discount_type"):
            cleaned["cash_discount_type"] = self.instance.cash_discount_type or Sale.CD_PERCENT
        if cleaned["cash_discount_type"] == Sale.CD_PERCENT and (cleaned.get("cash_discount_percent") or 0) > 100:
            self.add_error("cash_discount_percent", _("Cannot be more than 100%."))
        if "broker_commission_type" in self.fields and not cleaned.get("broker_commission_type"):
            cleaned["broker_commission_type"] = self.instance.broker_commission_type or Broker.PER_KG
        if "broker_paid_by" in self.fields and not cleaned.get("broker_paid_by"):
            cleaned["broker_paid_by"] = self.instance.broker_paid_by

        unload = cleaned.get("unload_date")
        if unload:
            if unload > timezone.localdate():
                self.add_error("unload_date", _("The unloading date cannot be in the future."))
            elif self.instance.sale_date and unload < self.instance.sale_date:
                self.add_error("unload_date", _("The truck cannot be unloaded before it was sent."))

        # The freight-on-received box is only read when the page showed it.
        if not self.data.get("freight_received_shown"):
            cleaned["freight_on_received"] = self.instance.freight_on_received
        bags = cleaned.get("received_bags")
        if bags is not None:
            if bags < 0:
                self.add_error("received_bags", _("Cannot be negative."))
            elif self.instance.total_bags and bags > self.instance.total_bags:
                self.add_error("received_bags", _("More than the %(qty)s sent.") % {"qty": qty_str(self.instance.total_bags)})

        received = cleaned.get("received_weight_kg")
        dispatched = self.instance.total_quantity_kg or 0
        if received is not None:
            if received <= 0:
                self.add_error("received_weight_kg", _("Enter the weight the party received."))
            elif dispatched and received > dispatched * Decimal("1.05"):
                self.add_error(
                    "received_weight_kg",
                    _("That is more than 5%% over the %(kg)s kg sent - check the slip.") % {"kg": dispatched},
                )
        return cleaned


class ReceiptForm(forms.Form):
    """Money received from a customer, or commission paid to a broker."""

    amount = forms.DecimalField(
        min_value=Decimal("0.01"), decimal_places=2, label=_("Amount (₹)"),
        widget=forms.NumberInput(attrs={"class": "input", "step": "0.01", "autofocus": True}),
    )
    payment_mode = forms.ChoiceField(
        choices=PAYMENT_MODE_CHOICES[1:], label=_("Mode"),
        widget=forms.Select(attrs={"class": "select"}),
    )
    payment_date = forms.DateField(
        label=_("Date"),
        widget=forms.DateInput(attrs={"class": "input", "type": "date"}, format="%Y-%m-%d"),
    )
    notes = forms.CharField(
        required=False, max_length=500, label=_("Notes"),
        widget=forms.TextInput(attrs={"class": "input", "placeholder": _("Cheque no., UTR, who paid…")}),
    )

    def clean_payment_date(self):
        value = self.cleaned_data["payment_date"]
        if value > timezone.localdate():
            raise forms.ValidationError(_("A payment cannot be dated in the future."))
        return value


class TransportPaymentForm(ReceiptForm):
    """Money paid to the transporter for one trip, after the sale was entered."""

    notes = forms.CharField(
        required=False, max_length=200, label=_("Notes"),
        widget=forms.TextInput(attrs={"class": "input", "placeholder": _("Balance fare, UTR, who was paid…")}),
    )


# ==========================================
# Products, units and categories
# ==========================================
class ProductForm(forms.ModelForm):
    """
    Any product - rice in 50 kg bags priced per kg, biscuits in cartons of 24
    priced per packet, cement in bags priced per bag. Used on the products
    page and in the quick "Add product" pop-up on sale and purchase screens.

    Every product needs a pack unit and a category: the Stock report, the
    product list and the reports group and total by them. A category can be
    picked from the list or typed in `new_category`, which creates it (handy
    for a company that has no categories yet).
    """

    new_category = forms.CharField(
        required=False, max_length=80, label=_("…or a new category"),
        widget=forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. Biscuits, Cement, Rice")}),
        help_text=_("Type a name to create a category here. Categories are managed in Products → Units & categories."),
    )

    class Meta:
        model = Product
        fields = [
            "name", "sku", "category", "kind", "unit", "rate_unit", "default_pack_size",
            "hsn_code", "gst_percent", "description", "is_active",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. Parle-G 100 g, IR-64 rice, OPC cement"), "autofocus": True}),
            "sku": forms.TextInput(attrs={"class": "input", "placeholder": _("Optional code")}),
            "category": forms.Select(attrs={"class": "select"}),
            "kind": forms.Select(attrs={"class": "select"}),
            "unit": forms.Select(attrs={"class": "select"}),
            "rate_unit": forms.Select(attrs={"class": "select"}),
            "default_pack_size": forms.NumberInput(attrs={"class": "input", "step": "0.001", "min": "0.001"}),
            "hsn_code": forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. 1905")}),
            "gst_percent": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0", "max": "100"}),
            "description": forms.Textarea(attrs={"class": "textarea", "rows": 2}),
        }
        labels = {
            "name": _("Product name"),
            "sku": _("SKU / item code"),
            "category": _("Category"),
            "kind": _("Product type"),
            "unit": _("Counted in (pack unit)"),
            "rate_unit": _("Priced per (rate unit)"),
            "default_pack_size": _("Rate units in one pack"),
            "hsn_code": _("HSN / SAC code"),
            "gst_percent": _("GST %"),
            "description": _("Description"),
            "is_active": _("Active"),
        }
        help_texts = {
            "kind": _("Trading goods are bought and sold as they are. Raw material, finished goods, by-products and packaging take part in production."),
            "unit": _("What you count when goods come in and go out: bag, box, carton, piece."),
            "rate_unit": _("What the price is quoted per. Same as the pack unit if you sell per box."),
            "default_pack_size": _("50 for a 50 kg bag priced per kg · 24 for a carton of 24 priced per piece · 1 when both units are the same."),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company or getattr(self.instance, "company", None)

        units = Unit.objects.filter(company=self.company, is_active=True)
        categories = ProductCategory.objects.filter(company=self.company, is_active=True)
        # Keep a since-deactivated unit or category visible on edit.
        for field, model, queryset in (("unit", Unit, units), ("rate_unit", Unit, units),
                                       ("category", ProductCategory, categories)):
            current = getattr(self.instance, f"{field}_id", None)
            if current:
                queryset = queryset | model.objects.filter(pk=current)
            self.fields[field].queryset = queryset.order_by("name")

        self.fields["default_pack_size"].required = False
        self.fields["gst_percent"].required = False
        # Category: required, but may come from the list or from new_category.
        self.fields["category"].required = False
        self.fields["category"].empty_label = _("Choose")
        self.fields["unit"].required = True
        self.fields["unit"].error_messages["required"] = _("Choose the unit you count this product in.")
        self.fields["unit"].empty_label = _("Choose")
        self.fields["rate_unit"].empty_label = _("Same as pack unit")
        # Quick-create pop-ups post without a type: keep the product's own.
        self.fields["kind"].required = False
        if not self.instance.pk:
            self.fields["is_active"].initial = True
        self.order_fields(["name", "sku", "category", "new_category"])

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        duplicates = Product.objects.filter(company=self.company, name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError(_("A product with this name already exists."))
        return name

    def clean_default_pack_size(self):
        size = self.cleaned_data.get("default_pack_size")
        if size is None:
            return Decimal("1")
        if size <= 0:
            raise forms.ValidationError(_("Must be more than zero."))
        return size

    def clean_gst_percent(self):
        gst = self.cleaned_data.get("gst_percent") or 0
        if gst < 0 or gst > 100:
            raise forms.ValidationError(_("Enter a GST rate between 0 and 100."))
        return gst

    def clean_kind(self):
        return self.cleaned_data.get("kind") or self.instance.kind or Product.TRADING

    def clean(self):
        cleaned = super().clean()
        # No separate rate unit = priced per pack, so one pack is one rate unit.
        if cleaned.get("unit") and not cleaned.get("rate_unit"):
            cleaned["rate_unit"] = cleaned["unit"]
            if "default_pack_size" not in self.errors:
                cleaned["default_pack_size"] = Decimal("1")

        new_category = (cleaned.get("new_category") or "").strip()
        cleaned["new_category"] = new_category
        if "category" in self.fields and not cleaned.get("category"):
            if new_category:
                # An existing category with that name (even switched off) is reused.
                existing = ProductCategory.objects.filter(company=self.company, name__iexact=new_category).first()
                if existing is not None:
                    cleaned["category"] = existing
            elif "category" not in self.errors:
                if ProductCategory.objects.filter(company=self.company, is_active=True).exists():
                    message = _("Choose a category, or type a new one. Categories are managed in "
                                "Products → Units & categories.")
                else:
                    message = _("You have no categories yet. Type one in “new category”, or add them in "
                                "Products → Units & categories.")
                self.add_error("category", message)
        return cleaned

    def save(self, commit=True):
        product = super().save(commit=False)
        new_category = self.cleaned_data.get("new_category")
        if new_category and not product.category_id:
            product.category, _created = ProductCategory.objects.get_or_create(
                company=self.company, name=new_category,
            )
        if product.category_id and not product.category.is_active:
            # Typed the name of a switched-off category: switch it back on.
            if new_category and product.category.name.lower() == new_category.lower():
                product.category.is_active = True
                product.category.save(update_fields=["is_active"])
        if commit:
            product.save()
            self.save_m2m()
        return product


from .models import UnitCategory  # noqa: E402  (kept beside the unit forms that use it)


class UnitForm(forms.ModelForm):
    """
    A unit and where it sits in its unit category:

        Quintal · qtl · Weight · factor 100   (1 quintal = 100 kg, the base)

    Rules, per company and case-insensitive: no two units share a name or a
    short form; the factor is more than zero; a measure category has exactly
    one base unit (factor 1); every pack unit (bag, box) has factor 1.
    """

    class Meta:
        model = Unit
        fields = ["name", "symbol", "category", "factor", "allow_decimal", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. Dozen, Roll, Sheet")}),
            "symbol": forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. dz")}),
            "category": forms.Select(attrs={"class": "select"}),
            "factor": forms.NumberInput(attrs={"class": "input", "step": "0.000001", "min": "0.000001"}),
        }
        labels = {
            "name": _("Unit name"),
            "symbol": _("Short form"),
            "category": _("Unit category"),
            "factor": _("Base units in one of this unit"),
            "allow_decimal": _("Allow decimals (12.345)"),
            "is_active": _("Active"),
        }
        help_texts = {
            "factor": _("Kg is the base of Weight, so quintal = 100, ton = 1000, gram = 0.001. "
                        "The base unit itself is 1. Packs (bag, box) are always 1."),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company or getattr(self.instance, "company", None)
        categories = UnitCategory.objects.filter(company=self.company, is_active=True)
        current = getattr(self.instance, "category_id", None)
        if current:
            categories = categories | UnitCategory.objects.filter(pk=current)
        self.fields["category"].queryset = categories.order_by("name")
        self.fields["category"].empty_label = _("No category (cannot be converted)")
        self.fields["category"].required = False
        self.fields["factor"].required = False
        self.fields["is_active"].required = False
        if not self.instance.pk:
            self.fields["is_active"].initial = True

    def _posted(self, name):
        return self.add_prefix(name) in self.data

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if not name:
            raise forms.ValidationError(_("Enter a name."))
        duplicates = Unit.objects.filter(company=self.company, name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError(_("This unit already exists."))
        return name

    def clean_symbol(self):
        symbol = (self.cleaned_data.get("symbol") or "").strip()
        if not symbol:
            raise forms.ValidationError(_("Enter a short form."))
        duplicates = Unit.objects.filter(company=self.company, symbol__iexact=symbol)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError(
                _("“%(symbol)s” is already the short form of %(unit)s.")
                % {"symbol": symbol, "unit": duplicates.first().name}
            )
        return symbol

    def clean_factor(self):
        factor = self.cleaned_data.get("factor")
        if factor is None:
            return self.instance.factor if self.instance.pk else Decimal("1")
        if factor <= 0:
            raise forms.ValidationError(_("The factor must be more than zero."))
        return factor

    def clean_is_active(self):
        # The quick "add unit" form has no Active box: a new unit starts on.
        if not self.instance.pk and not self._posted("is_active"):
            return True
        return self.cleaned_data.get("is_active")

    def clean(self):
        cleaned = super().clean()
        category = cleaned.get("category")
        factor = cleaned.get("factor")
        if category is None or factor is None:
            return cleaned
        if category.company_id != getattr(self.company, "pk", None):
            self.add_error("category", _("Choose one of your unit categories."))
            return cleaned

        siblings = Unit.objects.filter(category=category)
        if self.instance.pk:
            siblings = siblings.exclude(pk=self.instance.pk)

        if category.kind == "pack":
            if factor != 1:
                self.add_error("factor", _("Pack units (bag, box, carton) always have factor 1 - "
                                           "what they hold is the product's pack size."))
            return cleaned

        base = siblings.filter(factor=1).first()
        if factor == 1 and base is not None:
            self.add_error("factor", _(
                "%(base)s is already the base unit (factor 1) of %(category)s. A category has exactly one "
                "base unit - give this unit its size in %(base)s instead."
            ) % {"base": base.name, "category": category.name})
        elif factor != 1 and base is None:
            if self.instance.pk and self.instance.category_id == category.id and self.instance.factor == 1:
                message = _("%(unit)s is the base unit of %(category)s, so its factor must stay 1.")
            else:
                message = _("%(category)s has no base unit yet. Add its base unit first (factor 1), "
                            "then the other units as multiples of it.")
            self.add_error("factor", message % {"unit": cleaned.get("name") or self.instance.name,
                                                "category": category.name})
        return cleaned

    def save(self, commit=True):
        from .services.units import sync_base_unit

        old_category = None
        if self.instance.pk:
            old_category = Unit.objects.filter(pk=self.instance.pk).values_list("category_id", flat=True).first()
        unit = super().save(commit=False)
        if self.company is not None:
            unit.company = self.company
        if not unit.category_id:
            unit.factor = Decimal("1")
        if commit:
            unit.save()
            for category_id in {old_category, unit.category_id} - {None}:
                sync_base_unit(UnitCategory.objects.get(pk=category_id))
        return unit


class UnitCategoryForm(forms.ModelForm):
    """A unit category: Weight, Volume, Count, Length, Pack, or your own."""

    class Meta:
        model = UnitCategory
        fields = ["name", "kind", "description", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. Weight, Volume, Area")}),
            "kind": forms.Select(attrs={"class": "select"}),
            "description": forms.TextInput(attrs={"class": "input", "placeholder": _("Optional")}),
        }
        labels = {
            "name": _("Category name"),
            "kind": _("Type"),
            "description": _("Description"),
            "is_active": _("Active"),
        }

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company or getattr(self.instance, "company", None)
        self.fields["is_active"].required = False
        if not self.instance.pk:
            self.fields["is_active"].initial = True

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if not name:
            raise forms.ValidationError(_("Enter a name."))
        duplicates = self._meta.model.objects.filter(company=self.company, name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError(_("This unit category already exists."))
        return name

    def clean_is_active(self):
        if not self.instance.pk and self.add_prefix("is_active") not in self.data:
            return True
        return self.cleaned_data.get("is_active")

    def clean_kind(self):
        kind = self.cleaned_data.get("kind")
        if self.instance.pk and kind != self.instance.kind:
            units = self.instance.units.all()
            if kind == "pack" and units.exclude(factor=1).exists():
                raise forms.ValidationError(_("Some units of this category have a factor other than 1, "
                                              "so it cannot become a pack category."))
            if kind == "measure" and units.filter(factor=1).count() > 1:
                raise forms.ValidationError(_("More than one unit here has factor 1; a measure category "
                                              "has exactly one base unit. Fix the factors first."))
        return kind

    def save(self, commit=True):
        category = super().save(commit=False)
        if self.company is not None:
            category.company = self.company
        if commit:
            category.save()
            from .services.units import sync_base_unit

            sync_base_unit(category)
        return category


class ProductCategoryForm(forms.ModelForm):
    class Meta:
        model = ProductCategory
        fields = ["name"]
        widgets = {"name": forms.TextInput(attrs={"class": "input", "placeholder": _("e.g. Biscuits, Cement, Rice")})}
        labels = {"name": _("Category name")}

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.company = company or getattr(self.instance, "company", None)

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        duplicates = ProductCategory.objects.filter(company=self.company, name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError(_("This category already exists."))
        return name
