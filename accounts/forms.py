import re
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.utils.translation import gettext_lazy as _

from core.models import Company

from . import services
from .models import CompanySecurity, UserPin
from .validators import (
    GSTIN_RE,
    IFSC_RE,
    INDIAN_STATES,
    INVOICE_PREFIX_RE,
    PAN_RE,
    PINCODE_RE,
    UPI_RE,
    USERNAME_MAX,
    USERNAME_RULES,
    gstin_problem,
    mobile_problem,
    normalize_mobile,
    normalize_username,
    pan_from_gstin,
    state_from_gstin,
    username_problem,
)

User = get_user_model()

LOGO_MAX_BYTES = 2 * 1024 * 1024
LOGO_FORMATS = {"PNG", "JPEG", "WEBP"}


# ==========================================================================
# Sign-up step 1
# ==========================================================================

class SignupForm(forms.Form):
    company_name = forms.CharField(
        label=_("Business name"),
        max_length=200,
        widget=forms.TextInput(attrs={
            "placeholder": _("e.g. Sharma Rice Traders"),
            "autocomplete": "organization",
        }),
    )
    owner_name = forms.CharField(
        label=_("Owner name"),
        max_length=150,
        widget=forms.TextInput(attrs={
            "placeholder": _("Your full name"),
            "autocomplete": "name",
        }),
    )
    email = forms.EmailField(
        label=_("Email"),
        max_length=254,
        help_text=_("We'll send a 6-digit code here to confirm it's yours."),
        widget=forms.EmailInput(attrs={
            "placeholder": _("you@example.com"),
            "autocomplete": "email",
            "autocapitalize": "none",
            "data-check": "email",
        }),
    )
    mobile = forms.CharField(
        label=_("Mobile"),
        max_length=20,
        help_text=_("10-digit Indian mobile number."),
        widget=forms.TextInput(attrs={
            "placeholder": _("98765 43210"),
            "autocomplete": "tel-national",
            "inputmode": "tel",
            "data-check": "mobile",
        }),
    )
    username = forms.CharField(
        label=_("Username"),
        max_length=40,
        help_text=USERNAME_RULES,
        widget=forms.TextInput(attrs={
            "placeholder": _("e.g. sharma.rice"),
            "autocomplete": "username",
            "autocapitalize": "none",
            "autocorrect": "off",
            "spellcheck": "false",
            "maxlength": USERNAME_MAX,
            "data-check": "username",
        }),
    )
    password1 = forms.CharField(
        label=_("Password"),
        strip=False,
        widget=forms.PasswordInput(attrs={
            "autocomplete": "new-password",
            "placeholder": _("At least 8 characters"),
            "data-strength": "1",
        }),
    )
    password2 = forms.CharField(
        label=_("Confirm password"),
        strip=False,
        widget=forms.PasswordInput(attrs={
            "autocomplete": "new-password",
            "placeholder": _("Type it again"),
        }),
    )

    def clean_company_name(self):
        name = re.sub(r"\s+", " ", self.cleaned_data["company_name"]).strip()
        if len(name) < 3:
            raise forms.ValidationError(_("Business name is too short."))
        if not re.search(r"[A-Za-zऀ-ॿ]", name):
            raise forms.ValidationError(_("Business name must contain letters."))
        if services.company_name_taken(name):
            raise forms.ValidationError(_("A business with this name is already registered."))
        return name

    def clean_owner_name(self):
        name = re.sub(r"\s+", " ", self.cleaned_data["owner_name"]).strip()
        if len(name) < 2 or not re.search(r"[A-Za-zऀ-ॿ]", name):
            raise forms.ValidationError(_("Enter the owner's name."))
        return name

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        # Lowercase the domain; keep the local part as typed.
        local, _sep, domain = email.rpartition("@")
        email = f"{local}@{domain.lower()}"
        if services.email_taken(email):
            raise forms.ValidationError(
                _("This email is already registered. Log in or reset your password instead.")
            )
        return email

    def clean_mobile(self):
        digits = normalize_mobile(self.cleaned_data["mobile"])
        problem = mobile_problem(digits)
        if problem:
            raise forms.ValidationError(problem)
        if services.mobile_taken(digits):
            raise forms.ValidationError(_("This mobile number is already registered."))
        return digits

    def clean_username(self):
        username = normalize_username(self.cleaned_data["username"])
        problem = username_problem(username)
        if problem:
            raise forms.ValidationError(problem)
        if services.username_taken(username):
            raise forms.ValidationError(_("This username is taken."))
        return username

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")

        if password1 and password2 and password1 != password2:
            self.add_error("password2", _("Passwords do not match."))

        if password1:
            probe = User(
                username=cleaned.get("username") or "",
                email=cleaned.get("email") or "",
                first_name=cleaned.get("owner_name") or "",
            )
            try:
                validate_password(password1, probe)
            except forms.ValidationError as error:
                self.add_error("password1", error)

        return cleaned


class OTPForm(forms.Form):
    code = forms.CharField(
        label=_("6-digit code"),
        max_length=12,
        widget=forms.TextInput(attrs={
            "inputmode": "numeric",
            "autocomplete": "one-time-code",
            "pattern": "[0-9 ]*",
            "maxlength": "7",
            "placeholder": "••••••",
            "autofocus": True,
        }),
    )

    def clean_code(self):
        code = re.sub(r"\D", "", self.cleaned_data["code"])
        if len(code) != 6:
            raise forms.ValidationError(_("Enter the 6-digit code from the email."))
        return code


# ==========================================================================
# Login
# ==========================================================================

class LoginForm(forms.Form):
    # Named "username" so older links / tests posting `username` keep working.
    username = forms.CharField(label=_("Username, email or mobile"), max_length=254)
    password = forms.CharField(label=_("Password"), strip=False, widget=forms.PasswordInput)
    remember = forms.BooleanField(label=_("Keep me signed in"), required=False)


# ==========================================================================
# Business profile
# ==========================================================================

class BusinessProfileForm(forms.ModelForm):
    state = forms.ChoiceField(label=_("State"), required=False)

    bank_account_no_confirm = forms.CharField(
        label=_("Confirm account number"),
        required=False,
        max_length=30,
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )

    class Meta:
        model = Company
        fields = [
            "company_name", "owner_name", "email", "mobile",
            "address", "city", "state", "pincode",
            "gst_number", "pan_number",
            "logo",
            "signature_image", "stamp_image", "show_signature_on_invoice", "show_stamp_on_invoice",
            "bank_account_name", "bank_account_no", "bank_ifsc", "bank_name",
            "bank_branch", "upi_id",
            "invoice_prefix", "invoice_terms", "default_margin_percent",
            "purchase_hamali_basis", "purchase_hamali_rate", "purchase_hamali_times", "sale_hamali_basis", "sale_hamali_rate", "sale_hamali_times", "sale_hamali_billed",
            "industry", "default_freight_mode", "numbering_year", "default_round_off",
            "purchase_hamali_enabled", "sale_hamali_enabled", "show_cd_on_invoice", "show_brokerage_on_invoice",
        ]
        labels = {
            "company_name": _("Business name"),
            "owner_name": _("Owner name"),
            "email": _("Business email"),
            "mobile": _("Mobile"),
            "address": _("Address"),
            "city": _("City / town"),
            "pincode": _("PIN code"),
            "gst_number": _("GSTIN"),
            "pan_number": _("PAN"),
            "logo": _("Logo"),
            "signature_image": _("Authorised signature"),
            "stamp_image": _("Company stamp / seal"),
            "show_signature_on_invoice": _("Print the signature on sales invoices"),
            "show_stamp_on_invoice": _("Print the stamp on sales invoices"),
            "bank_account_name": _("Account holder name"),
            "bank_account_no": _("Account number"),
            "bank_ifsc": _("IFSC code"),
            "bank_name": _("Bank name"),
            "bank_branch": _("Branch"),
            "upi_id": _("UPI ID"),
            "invoice_prefix": _("Invoice number prefix"),
            "invoice_terms": _("Terms printed on invoice"),
            "default_margin_percent": _("Default margin %"),
            "purchase_hamali_basis": _("Purchase hamali charged"),
            "purchase_hamali_rate": _("Purchase hamali rate (₹)"),
            "purchase_hamali_times": _("Purchase goods handled"),
            "sale_hamali_basis": _("Sale hamali charged"),
            "sale_hamali_rate": _("Sale hamali rate (₹)"),
            "sale_hamali_times": _("Sale goods handled"),
            "sale_hamali_billed": _("Charge sale hamali to the buyer on the invoice"),
            "industry": _("Type of business"),
            "default_freight_mode": _("Usual freight arrangement"),
            "numbering_year": _("Invoice numbers restart every"),
            "default_round_off": _("Round invoice and bill totals to whole rupees"),
            "purchase_hamali_enabled": _("Apply hamali on purchases"),
            "sale_hamali_enabled": _("Apply hamali on sales"),
            "show_cd_on_invoice": _("Print cash discount (CD) on invoices"),
            "show_brokerage_on_invoice": _("Print brokerage on invoices"),
        }
        help_texts = {
            "gst_number": _("Optional. Filling it sets your state and PAN automatically."),
            "pan_number": _("Optional. Format: ABCDE1234F"),
            "logo": _("PNG, JPG or WEBP, up to 2 MB."),
            "signature_image": _("Sign on white paper and take a photo, or upload a PNG with a clear background. Up to 2 MB."),
            "stamp_image": _("A photo or scan of your rubber stamp. PNG with a clear background looks best. Up to 2 MB."),
            "show_signature_on_invoice": _("Printed above \"Authorised Signatory\". You can still print without it from the sale page."),
            "show_stamp_on_invoice": _("Printed next to the signature. You can still print without it from the sale page."),
            "upi_id": _("Optional, e.g. sharmarice@okicici. Printed with a QR on invoices."),
            "invoice_prefix": _("2-6 capital letters or digits, e.g. SRT gives SRT-2026-27-0001."),
            "invoice_terms": _("For example: Goods once sold will not be taken back."),
            "default_margin_percent": _("Used to suggest a selling price from your cost."),
            "purchase_hamali_rate": _("e.g. 3 per bag or 0.10 per kg. Each purchase's labour is worked out as quantity × rate × times. 0 = type it on each bill."),
            "sale_hamali_rate": _("Each sale's loading charge is worked out as quantity × rate × times. 0 = type it on each sale."),
            "sale_hamali_billed": _("Off: hamali is your cost. On: it is added to the invoice and the buyer pays it. Can be changed on each sale."),
            "industry": _("Only used to suggest starting categories. Every feature works for every business."),
            "default_freight_mode": _("New sales start with this; it can be changed on each sale."),
            "numbering_year": _("Financial year: SAL-2026-27-0001, PUR-2026-27-0001 (April to March). Calendar year: SAL-2026-0001."),
            "default_round_off": _("New sales and purchases start with this; switch it off on any one bill."),
            "purchase_hamali_enabled": _("Off: no automatic hamali on purchase bills - the labour amount is typed by hand."),
            "sale_hamali_enabled": _("Off: no automatic hamali on sales - the loading charge is typed by hand."),
            "show_cd_on_invoice": _("Off keeps the invoice clean. On: “Less: Cash discount” and “Net payable” are printed below the total. A broker or a sale can change it."),
            "show_brokerage_on_invoice": _("On: “Less: Brokerage” is printed below the total when the party pays the broker. A broker or a sale can change it."),
            "bank_ifsc": _("11 characters, e.g. SBIN0001234. Printed on the invoice."),
        }
        widgets = {
            "company_name": forms.TextInput(attrs={"autocomplete": "organization"}),
            "owner_name": forms.TextInput(attrs={"autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "mobile": forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel-national"}),
            "address": forms.Textarea(attrs={"rows": 2, "autocomplete": "street-address"}),
            "city": forms.TextInput(attrs={"autocomplete": "address-level2"}),
            "pincode": forms.TextInput(attrs={"inputmode": "numeric", "maxlength": "6", "autocomplete": "postal-code"}),
            "gst_number": forms.TextInput(attrs={"maxlength": "15", "style": "text-transform:uppercase", "placeholder": "22AAAAA0000A1Z5"}),
            "pan_number": forms.TextInput(attrs={"maxlength": "10", "style": "text-transform:uppercase", "placeholder": "ABCDE1234F"}),
            "logo": forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
            "signature_image": forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
            "stamp_image": forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
            "bank_account_no": forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
            "bank_ifsc": forms.TextInput(attrs={"maxlength": "11", "style": "text-transform:uppercase", "placeholder": "SBIN0001234"}),
            "upi_id": forms.TextInput(attrs={"autocapitalize": "none", "placeholder": "name@bank"}),
            "invoice_prefix": forms.TextInput(attrs={"maxlength": "6", "style": "text-transform:uppercase"}),
            "invoice_terms": forms.Textarea(attrs={"rows": 3}),
            "default_margin_percent": forms.NumberInput(attrs={"step": "0.5", "min": "0", "max": "100", "inputmode": "decimal"}),
            "purchase_hamali_rate": forms.NumberInput(attrs={"step": "0.001", "min": "0", "inputmode": "decimal"}),
            "sale_hamali_rate": forms.NumberInput(attrs={"step": "0.001", "min": "0", "inputmode": "decimal"}),
        }

    def __init__(self, *args, read_only=False, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [("", _("Select state"))] + list(INDIAN_STATES)
        current = (self.instance.state or "").strip()
        if current and current not in {value for value, _label in INDIAN_STATES}:
            # Keep older free-text values selectable instead of losing them.
            choices.append((current, current))
        self.fields["state"].choices = choices
        self.fields["state"].initial = current

        if self.instance.pk and self.instance.bank_account_no:
            self.fields["bank_account_no_confirm"].help_text = _(
                "Only needed when you change the account number."
            )

        for name in ("purchase_hamali_basis", "purchase_hamali_rate", "purchase_hamali_times", "sale_hamali_basis", "sale_hamali_rate", "sale_hamali_times", "sale_hamali_billed"):
            self.fields[name].required = False

        from core.models import Sale

        self.fields["default_freight_mode"] = forms.ChoiceField(
            choices=Sale.FREIGHT_CHOICES, required=False,
            label=self.Meta.labels["default_freight_mode"],
            help_text=self.Meta.help_texts["default_freight_mode"],
            initial=self.instance.default_freight_mode,
        )
        self.fields["industry"].required = False
        self.fields["numbering_year"].required = False
        self.fields["default_round_off"].required = False
        self.fields["show_signature_on_invoice"].required = False
        self.fields["show_stamp_on_invoice"].required = False
        for name in ("purchase_hamali_enabled", "sale_hamali_enabled", "show_cd_on_invoice", "show_brokerage_on_invoice"):
            self.fields[name].required = False

        if read_only:
            for field in self.fields.values():
                field.disabled = True

    # ----- simple fields -------------------------------------------------

    def clean_company_name(self):
        name = re.sub(r"\s+", " ", self.cleaned_data["company_name"]).strip()
        if len(name) < 3:
            raise forms.ValidationError(_("Business name is too short."))
        if services.company_name_taken(name, exclude_company=self.instance):
            raise forms.ValidationError(_("Another business already uses this name."))
        return name

    def clean_owner_name(self):
        return re.sub(r"\s+", " ", self.cleaned_data["owner_name"]).strip()

    def clean_mobile(self):
        digits = normalize_mobile(self.cleaned_data.get("mobile"))
        problem = mobile_problem(digits)
        if problem:
            raise forms.ValidationError(problem)
        if services.mobile_taken(digits, exclude_company=self.instance):
            raise forms.ValidationError(_("This mobile number is registered to another business."))
        return digits

    def clean_city(self):
        return re.sub(r"\s+", " ", self.cleaned_data.get("city") or "").strip()

    def clean_pincode(self):
        pin = re.sub(r"\s", "", self.cleaned_data.get("pincode") or "")
        if pin and not PINCODE_RE.match(pin):
            raise forms.ValidationError(_("A PIN code has 6 digits and doesn't start with 0."))
        return pin

    def clean_gst_number(self):
        gstin = re.sub(r"\s", "", self.cleaned_data.get("gst_number") or "").upper()
        if not gstin:
            return ""
        problem = gstin_problem(gstin)
        if problem:
            raise forms.ValidationError(problem)
        return gstin

    def clean_pan_number(self):
        pan = re.sub(r"\s", "", self.cleaned_data.get("pan_number") or "").upper()
        if pan and not PAN_RE.match(pan):
            raise forms.ValidationError(_("PAN format is ABCDE1234F (5 letters, 4 digits, 1 letter)."))
        return pan

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        # Untouched existing file, or cleared: nothing to check.
        if not logo or not hasattr(logo, "content_type"):
            return logo
        if logo.size > LOGO_MAX_BYTES:
            raise forms.ValidationError(_("The logo is too large - keep it under 2 MB."))
        image = getattr(logo, "image", None)
        fmt = (getattr(image, "format", "") or "").upper()
        if fmt not in LOGO_FORMATS:
            raise forms.ValidationError(_("Upload a PNG, JPG or WEBP image."))
        return logo

    def _clean_image(self, name):
        upload = self.cleaned_data.get(name)
        if not upload or not hasattr(upload, "content_type"):
            return upload
        if upload.size > LOGO_MAX_BYTES:
            raise forms.ValidationError(_("The image is too large - keep it under 2 MB."))
        fmt = (getattr(getattr(upload, "image", None), "format", "") or "").upper()
        if fmt not in LOGO_FORMATS:
            raise forms.ValidationError(_("Upload a PNG, JPG or WEBP image."))
        return upload

    def clean_signature_image(self):
        return self._clean_image("signature_image")

    def clean_stamp_image(self):
        return self._clean_image("stamp_image")

    def clean_bank_account_no(self):
        number = re.sub(r"[\s-]", "", self.cleaned_data.get("bank_account_no") or "")
        if number and not re.fullmatch(r"[0-9]{9,18}", number):
            raise forms.ValidationError(_("A bank account number has 9 to 18 digits."))
        return number

    def clean_bank_ifsc(self):
        ifsc = re.sub(r"\s", "", self.cleaned_data.get("bank_ifsc") or "").upper()
        if ifsc and not IFSC_RE.match(ifsc):
            raise forms.ValidationError(
                _("IFSC is 11 characters: 4 letters, a zero, then 6 letters/digits (e.g. SBIN0001234).")
            )
        return ifsc

    def clean_upi_id(self):
        upi = (self.cleaned_data.get("upi_id") or "").strip()
        if upi and not UPI_RE.match(upi):
            raise forms.ValidationError(_("A UPI ID looks like name@bank."))
        return upi

    def clean_invoice_prefix(self):
        prefix = (self.cleaned_data.get("invoice_prefix") or "").strip().upper()
        if not INVOICE_PREFIX_RE.match(prefix):
            raise forms.ValidationError(_("Use 2 to 6 capital letters or digits."))
        return prefix

    def _hamali_value(self, name):
        """A hamali setting, or what the company already had when it is not posted."""
        if name not in self.data:
            return getattr(self.instance, name)
        return self.cleaned_data.get(name)

    def clean_purchase_hamali_basis(self):
        return self._hamali_value("purchase_hamali_basis") or "qty"

    def clean_sale_hamali_basis(self):
        return self._hamali_value("sale_hamali_basis") or "qty"

    def clean_purchase_hamali_times(self):
        return self._hamali_value("purchase_hamali_times") or 1

    def clean_sale_hamali_times(self):
        return self._hamali_value("sale_hamali_times") or 1

    def clean_sale_hamali_billed(self):
        if "sale_hamali_rate" not in self.data:
            return self.instance.sale_hamali_billed
        return bool(self.cleaned_data.get("sale_hamali_billed"))

    def _clean_hamali_rate(self, name):
        rate = self._hamali_value(name)
        if rate is None:
            return Decimal("0")
        if rate < 0 or rate > 100000:
            raise forms.ValidationError(_("Enter a rate between 0 and 1,00,000."))
        return rate

    def clean_purchase_hamali_rate(self):
        return self._clean_hamali_rate("purchase_hamali_rate")

    def clean_sale_hamali_rate(self):
        return self._clean_hamali_rate("sale_hamali_rate")

    def clean_default_margin_percent(self):
        margin = self.cleaned_data.get("default_margin_percent")
        if margin is None:
            return Decimal("0")
        if margin < 0 or margin > 100:
            raise forms.ValidationError(_("Margin must be between 0 and 100."))
        return margin

    # ----- cross-field rules ---------------------------------------------

    def clean(self):
        cleaned = super().clean()

        # GSTIN carries the state code (chars 1-2) and the PAN (chars 3-12).
        gstin = cleaned.get("gst_number")
        if gstin:
            cleaned["state"] = state_from_gstin(gstin)
            cleaned["pan_number"] = pan_from_gstin(gstin)
            self.errors.pop("pan_number", None)
            self.errors.pop("state", None)

        number = cleaned.get("bank_account_no")
        confirm = re.sub(r"[\s-]", "", cleaned.get("bank_account_no_confirm") or "")
        changed = number and number != (self.instance.bank_account_no or "")
        if changed and confirm != number:
            self.add_error(
                "bank_account_no_confirm",
                _("Account numbers don't match. Type the same number in both boxes."),
            )
        elif number and confirm and confirm != number:
            self.add_error(
                "bank_account_no_confirm",
                _("Account numbers don't match. Type the same number in both boxes."),
            )

        return cleaned

    def _post_clean(self):
        # The model field is a plain CharField; push the auto-filled values in.
        super()._post_clean()
        if "state" in self.cleaned_data:
            self.instance.state = self.cleaned_data["state"] or ""
        if "pan_number" in self.cleaned_data:
            self.instance.pan_number = self.cleaned_data["pan_number"] or ""

    # Switches are only read when the page showed them (a marker field is
    # posted with each group); any other post keeps what the business had.
    def _switch(self, name, marker):
        if not self.data.get(marker):
            return getattr(self.instance, name)
        return bool(self.cleaned_data.get(name))

    def clean_purchase_hamali_enabled(self):
        return self._switch("purchase_hamali_enabled", "hamali_switches_shown")

    def clean_sale_hamali_enabled(self):
        return self._switch("sale_hamali_enabled", "hamali_switches_shown")

    def clean_show_cd_on_invoice(self):
        return self._switch("show_cd_on_invoice", "invoice_lines_shown")

    def clean_show_brokerage_on_invoice(self):
        return self._switch("show_brokerage_on_invoice", "invoice_lines_shown")

    def clean_default_freight_mode(self):
        return self.cleaned_data.get("default_freight_mode") or "us"

    def clean_numbering_year(self):
        return self.cleaned_data.get("numbering_year") or self.instance.numbering_year or "fy"

    def clean_industry(self):
        return self.cleaned_data.get("industry") or self.instance.industry or "general"


# ==========================================================================
# Security PIN
# ==========================================================================

PIN_RE = re.compile(r"^[0-9]{4}$")


def _pin_widget(autofocus=False):
    attrs = {
        "class": "input pin-input",
        "inputmode": "numeric",
        "pattern": "[0-9]{4}",
        "maxlength": "4",
        "minlength": "4",
        "autocomplete": "off",
        "placeholder": "••••",
    }
    if autofocus:
        attrs["autofocus"] = True
    return forms.PasswordInput(attrs=attrs)


def clean_pin_value(value):
    value = (value or "").strip()
    if not PIN_RE.match(value):
        raise forms.ValidationError(_("The PIN must be exactly 4 digits."))
    return value


class PinUnlockForm(forms.Form):
    pin = forms.CharField(label=_("PIN"), widget=_pin_widget(autofocus=True))

    def clean_pin(self):
        return clean_pin_value(self.cleaned_data.get("pin"))


class PinSetupForm(forms.Form):
    pin = forms.CharField(label=_("New 4-digit PIN"), widget=_pin_widget(autofocus=True))
    pin_confirm = forms.CharField(label=_("Enter the PIN again"), widget=_pin_widget())

    def clean_pin(self):
        return clean_pin_value(self.cleaned_data.get("pin"))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("pin") and cleaned.get("pin_confirm") != cleaned.get("pin"):
            self.add_error("pin_confirm", _("The two PINs do not match."))
        return cleaned


class PinChangeForm(PinSetupForm):
    """A new PIN, proven with the current PIN or the account password."""

    current = forms.CharField(
        label=_("Current PIN or password"),
        widget=forms.PasswordInput(attrs={"class": "input", "autocomplete": "current-password"}),
    )

    field_order = ["current", "pin", "pin_confirm"]

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        # Widgets are shared between instances: copy before changing them.
        self.fields["pin"].widget = _pin_widget()
        self.fields["current"].widget.attrs = dict(self.fields["current"].widget.attrs, autofocus=True)

    def clean_current(self):
        from django.contrib.auth.hashers import check_password

        value = self.cleaned_data.get("current") or ""
        record = UserPin.objects.filter(user=self.user).first()
        if record is not None and PIN_RE.match(value) and check_password(value, record.pin_hash):
            return value
        if self.user is not None and self.user.check_password(value):
            return value
        raise forms.ValidationError(_("That is not your current PIN or password."))


class CompanySecurityForm(forms.ModelForm):
    class Meta:
        model = CompanySecurity
        fields = ["pin_lock_enabled", "idle_lock_minutes"]
        help_texts = {
            "pin_lock_enabled": _("Ask for the PIN when the app is reopened, after inactivity and on Lock."),
            "idle_lock_minutes": _("Lock the screen after this many minutes without activity. 0 = never."),
        }
        widgets = {
            "idle_lock_minutes": forms.NumberInput(
                attrs={"class": "input", "min": 0, "max": 1440, "inputmode": "numeric"}
            ),
        }

    def clean_idle_lock_minutes(self):
        value = self.cleaned_data.get("idle_lock_minutes") or 0
        if value > 1440:
            raise forms.ValidationError(_("Choose at most 1440 minutes (24 hours)."))
        return value
