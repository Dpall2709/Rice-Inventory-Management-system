import re
from datetime import timedelta
from io import BytesIO

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from billing.models import Plan
from billing.services import start_trial
from core.models import Company, UserProfile

from . import pin, services
from .forms import BusinessProfileForm, SignupForm
from .models import AccountSecurity, EmailOTP, PendingSignup, UserPin
from .validators import gstin_check_digit, normalize_username, username_problem

PASSWORD = "TestPass#2026"

LOCMEM_EMAIL = "django.core.mail.backends.locmem.EmailBackend"


def make_company(name, username, role="owner", mobile="9000000001", email=None, **extra):
    company = Company.objects.create(
        company_name=name,
        owner_name=f"{name} Owner",
        email=email or f"{username}@example.com",
        mobile=mobile,
        subscription_start=timezone.localdate(),
        subscription_end=timezone.localdate(),
        **extra,
    )
    user = User.objects.create_user(
        username=username, password=PASSWORD, email=email or f"{username}@example.com"
    )
    UserProfile.objects.create(user=user, company=company, role=role, phone=mobile)
    start_trial(company)
    return company, user


def valid_gstin(state="10", pan="AABCS1234K"):
    first14 = f"{state}{pan}1Z"
    return first14 + gstin_check_digit(first14)


COMPLETE_PROFILE = {
    "address": "Naya Bazar",
    "city": "Lakhisarai",
    "state": "Bihar",
    "pincode": "811311",
    "bank_account_no": "123456789012",
    "bank_ifsc": "SBIN0001234",
    "bank_name": "State Bank of India",
}


SIGNUP_POST = {
    "company_name": "Sharma Rice Traders",
    "owner_name": "Rajesh Sharma",
    "email": "Rajesh@Example.com",
    "mobile": "+91 98765 43210",
    "username": "Sharma.Rice",
    "password1": "Basmati#Grain42",
    "password2": "Basmati#Grain42",
}


class CacheClearingTestCase(TestCase):
    def setUp(self):
        cache.clear()
        super().setUp()


# ==========================================================================
# Username rules
# ==========================================================================

class UsernameRuleTests(TestCase):

    def test_good_usernames(self):
        for name in ["sharma.rice", "raj_k2", "abcd", "a1b2c3", "rice.mill_24", "mahavir.traders"]:
            with self.subTest(name=name):
                self.assertIsNone(username_problem(name))

    def test_bad_usernames(self):
        bad = [
            "", "abc", "a" * 21,           # length
            "1rice", "_rice", ".rice",     # must start with a letter
            "rice..mill", "rice._mill",    # two symbols in a row
            "rice.", "rice_",              # ends with a symbol
            "rice-mill", "rice mill", "राइस",  # bad characters
            "admin", "root", "support", "billing", "staff", "system", "api", "www", "test",
            "ad.min", "admin1", "test123",   # still just a reserved word
        ]
        for name in bad:
            with self.subTest(name=name):
                self.assertIsNotNone(username_problem(name))

    def test_uppercase_is_normalised(self):
        self.assertEqual(normalize_username("  Sharma.Rice "), "sharma.rice")
        self.assertIsNone(username_problem(normalize_username("Sharma.Rice")))


# ==========================================================================
# Sign-up form uniqueness
# ==========================================================================

class SignupFormTests(CacheClearingTestCase):

    def setUp(self):
        super().setUp()
        make_company("Existing Rice", "existing.user", mobile="9123456780", email="Taken@Example.com")

    def form(self, **overrides):
        data = dict(SIGNUP_POST)
        data.update(overrides)
        return SignupForm(data)

    def test_valid_form_normalises(self):
        form = self.form()
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["username"], "sharma.rice")
        self.assertEqual(form.cleaned_data["mobile"], "9876543210")
        self.assertEqual(form.cleaned_data["email"], "Rajesh@example.com")

    def test_duplicate_username_any_case(self):
        form = self.form(username="EXISTING.User")
        self.assertFalse(form.is_valid())
        self.assertIn("username", form.errors)

    def test_duplicate_email_any_case(self):
        form = self.form(email="taken@EXAMPLE.com")
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_duplicate_mobile_any_format(self):
        for mobile in ["9123456780", "+91 91234 56780", "09123456780"]:
            with self.subTest(mobile=mobile):
                form = self.form(mobile=mobile)
                self.assertFalse(form.is_valid())
                self.assertIn("mobile", form.errors)

    def test_duplicate_business_name_any_case(self):
        form = self.form(company_name="existing RICE")
        self.assertFalse(form.is_valid())
        self.assertIn("company_name", form.errors)

    def test_bad_mobile_and_weak_password(self):
        form = self.form(mobile="12345", password1="12345678", password2="12345678")
        self.assertFalse(form.is_valid())
        self.assertIn("mobile", form.errors)
        self.assertIn("password1", form.errors)

    def test_password_mismatch(self):
        form = self.form(password2="Different#Pass99")
        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)


# ==========================================================================
# Live availability endpoint
# ==========================================================================

class AvailabilityTests(CacheClearingTestCase):

    def setUp(self):
        super().setUp()
        make_company("Sharma Rice Traders", "sharmarice", mobile="9123456780", email="owner@sharma.in")
        self.url = reverse("accounts:check")

    def check(self, field, value, **extra):
        return self.client.get(self.url, {"field": field, "value": value, **extra}).json()

    def test_username_available(self):
        data = self.check("username", "new.trader")
        self.assertTrue(data["available"])

    def test_username_taken_case_insensitive_with_suggestions(self):
        data = self.check("username", "SharmaRice", company_name="Sharma Rice Traders", owner_name="Rajesh Sharma")
        self.assertFalse(data["available"])
        self.assertEqual(len(data["suggestions"]), 3)
        for suggestion in data["suggestions"]:
            self.assertIsNone(username_problem(suggestion))
            self.assertFalse(User.objects.filter(username__iexact=suggestion).exists())

    def test_username_rule_hint(self):
        data = self.check("username", "1x")
        self.assertIsNone(data["available"])
        self.assertTrue(data["message"])

    def test_email(self):
        self.assertFalse(self.check("email", "OWNER@sharma.in")["available"])
        self.assertTrue(self.check("email", "new@sharma.in")["available"])
        self.assertIsNone(self.check("email", "not-an-email")["available"])

    def test_mobile(self):
        self.assertFalse(self.check("mobile", "+91-91234-56780")["available"])
        self.assertTrue(self.check("mobile", "9988776655")["available"])
        self.assertIsNone(self.check("mobile", "12345")["available"])

    def test_unknown_field(self):
        response = self.client.get(self.url, {"field": "password", "value": "x"})
        self.assertEqual(response.status_code, 400)


# ==========================================================================
# Full sign-up with the emailed code
# ==========================================================================

@override_settings(EMAIL_VERIFICATION_ENABLED=True)
@override_settings(EMAIL_BACKEND=LOCMEM_EMAIL)
class SignupFlowTests(CacheClearingTestCase):

    def start(self, **overrides):
        data = dict(SIGNUP_POST)
        data.update(overrides)
        return self.client.post(reverse("accounts:signup"), data)

    def code_from_mail(self, index=-1):
        return re.search(r"\b(\d{6})\b", mail.outbox[index].body).group(1)

    def test_full_signup(self):
        response = self.start()
        self.assertRedirects(response, reverse("accounts:verify"))

        # Nothing real exists yet.
        self.assertFalse(User.objects.filter(username="sharma.rice").exists())
        self.assertFalse(Company.objects.filter(company_name="Sharma Rice Traders").exists())
        pending = PendingSignup.objects.get()
        self.assertTrue(pending.password_hash.startswith("pbkdf2_") or "$" in pending.password_hash)
        self.assertNotIn("Basmati", pending.password_hash)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["Rajesh@example.com"])
        code = self.code_from_mail()
        self.assertNotEqual(EmailOTP.objects.get().code_hash, code)

        # The locmem backend is not the console one: no development box.
        page = self.client.get(reverse("accounts:verify"))
        self.assertNotContains(page, "Development mode")
        self.assertContains(page, 'autocomplete="one-time-code"')

        response = self.client.post(reverse("accounts:verify"), {"code": code})
        self.assertRedirects(response, reverse("accounts:business_profile"), fetch_redirect_response=False)

        user = User.objects.get(username="sharma.rice")
        self.assertTrue(user.check_password("Basmati#Grain42"))
        self.assertEqual(user.email, "Rajesh@example.com")
        profile = user.userprofile
        self.assertEqual(profile.role, "owner")
        self.assertEqual(profile.phone, "9876543210")
        self.assertEqual(profile.company.company_name, "Sharma Rice Traders")
        self.assertEqual(profile.company.mobile, "9876543210")
        self.assertTrue(profile.company.subscription.in_trial)
        self.assertTrue(AccountSecurity.objects.get(user=user).email_verified)

        # Logged in, with the welcome message.
        page = self.client.get(reverse("accounts:business_profile"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "every feature is free")

    def test_wrong_code_limit(self):
        self.start()
        code = self.code_from_mail()
        wrong = "000000" if code != "000000" else "111111"
        for attempt in range(5):
            response = self.client.post(reverse("accounts:verify"), {"code": wrong})
            self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Too many wrong attempts")

        # The right code is dead now.
        response = self.client.post(reverse("accounts:verify"), {"code": code})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="sharma.rice").exists())

    def test_expired_code(self):
        self.start()
        code = self.code_from_mail()
        EmailOTP.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        response = self.client.post(reverse("accounts:verify"), {"code": code})
        self.assertContains(response, "expired")
        self.assertFalse(User.objects.filter(username="sharma.rice").exists())

    def test_expired_pending_signup(self):
        self.start()
        code = self.code_from_mail()
        PendingSignup.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        response = self.client.post(reverse("accounts:verify"), {"code": code})
        self.assertRedirects(response, reverse("accounts:signup"))
        self.assertFalse(User.objects.filter(username="sharma.rice").exists())

    def test_resend_cooldown_and_hourly_cap(self):
        self.start()
        self.assertEqual(len(mail.outbox), 1)

        # Too soon.
        self.client.post(reverse("accounts:resend"))
        self.assertEqual(len(mail.outbox), 1)

        # After the cooldown a new code goes out and the old one stops working.
        old_code = self.code_from_mail()
        EmailOTP.objects.update(created_at=timezone.now() - timedelta(seconds=61))
        self.client.post(reverse("accounts:resend"))
        self.assertEqual(len(mail.outbox), 2)
        new_code = self.code_from_mail()
        if old_code != new_code:
            response = self.client.post(reverse("accounts:verify"), {"code": old_code})
            self.assertEqual(response.status_code, 200)
            self.assertFalse(User.objects.filter(username="sharma.rice").exists())

        # Hourly cap: 5 codes per email per hour.
        for _ in range(5):
            EmailOTP.objects.update(created_at=timezone.now() - timedelta(seconds=61))
            self.client.post(reverse("accounts:resend"))
        self.assertEqual(len(mail.outbox), 5)
        self.assertGreater(services.resend_wait_seconds("Rajesh@example.com"), 0)

        response = self.client.post(reverse("accounts:verify"), {"code": self.code_from_mail()})
        self.assertRedirects(response, reverse("accounts:business_profile"))

    def test_someone_took_the_username_meanwhile(self):
        self.start()
        code = self.code_from_mail()
        make_company("Other Co", "sharma.rice", mobile="9000000009")
        response = self.client.post(reverse("accounts:verify"), {"code": code})
        self.assertRedirects(response, reverse("accounts:signup") + "?edit=1", fetch_redirect_response=False)
        self.assertEqual(Company.objects.filter(company_name="Sharma Rice Traders").count(), 0)

    def test_change_email_prefills_the_form(self):
        self.start()
        page = self.client.get(reverse("accounts:signup_edit"), follow=True)
        self.assertContains(page, 'value="sharma.rice"')
        self.assertContains(page, 'value="Rajesh@example.com"')

    def test_old_register_url_shows_new_signup(self):
        page = self.client.get(reverse("register"))
        self.assertContains(page, 'data-check-url="%s"' % reverse("accounts:check"))

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
    def test_console_backend_shows_dev_code(self):
        import io
        from contextlib import redirect_stdout

        with redirect_stdout(io.StringIO()) as out:
            self.start()
        code = re.search(r"verification code is: (\d{6})", out.getvalue()).group(1)
        page = self.client.get(reverse("accounts:verify"))
        self.assertContains(page, "Development mode")
        self.assertContains(page, code)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    def test_smtp_backend_never_shows_code(self):
        from unittest import mock

        with mock.patch("accounts.services.send_mail", return_value=1):
            self.start()
        page = self.client.get(reverse("accounts:verify"))
        self.assertNotContains(page, "Development mode")


# ==========================================================================
# Login
# ==========================================================================

class LoginTests(CacheClearingTestCase):

    def setUp(self):
        super().setUp()
        self.company, self.user = make_company(
            "Login Rice", "login.user", mobile="9811122233", email="Login@Example.com"
        )
        self.url = reverse("accounts:login")

    def login(self, identifier, password=PASSWORD, **extra):
        return self.client.post(self.url, {"username": identifier, "password": password, **extra})

    def test_login_by_username_any_case(self):
        self.assertRedirects(self.login("LOGIN.user"), reverse("dashboard"), fetch_redirect_response=False)

    def test_login_by_email(self):
        self.assertRedirects(self.login("login@example.COM"), reverse("dashboard"), fetch_redirect_response=False)

    def test_login_by_mobile(self):
        for mobile in ["9811122233", "+91 98111 22233", "09811122233"]:
            with self.subTest(mobile=mobile):
                self.client.logout()
                self.assertRedirects(self.login(mobile), reverse("dashboard"), fetch_redirect_response=False)

    def test_old_user_without_verification_row_can_log_in(self):
        self.assertFalse(AccountSecurity.objects.filter(user=self.user).exists())
        self.assertEqual(self.login("login.user").status_code, 302)

    def test_remember_me(self):
        self.login("login.user")
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.client.logout()
        self.login("login.user", remember="on")
        self.assertFalse(self.client.session.get_expire_at_browser_close())

    def test_wrong_password(self):
        response = self.login("login.user", "nope")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="login.user"')
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_throttle_by_identifier(self):
        for _ in range(5):
            self.login("login.user", "wrong")
        response = self.login("login.user")  # right password, but blocked
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Too many failed attempts", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_throttle_by_ip(self):
        for index in range(5):
            self.login(f"nobody{index}", "wrong")
        response = self.login("login.user")
        self.assertEqual(response.status_code, 429)

    def test_block_expires(self):
        for _ in range(5):
            self.login("login.user", "wrong")
        cache.clear()  # what the 15-minute timeout does
        self.assertEqual(self.login("login.user").status_code, 302)

    def test_inactive_profile_and_company(self):
        UserProfile.objects.filter(user=self.user).update(is_active=False)
        self.assertContains(self.login("login.user"), "deactivated")
        UserProfile.objects.filter(user=self.user).update(is_active=True)
        Company.objects.filter(pk=self.company.pk).update(is_active=False)
        self.assertContains(self.login("login.user"), "inactive")

    def test_old_login_url_form_posts_to_accounts(self):
        page = self.client.get(reverse("login"))
        self.assertContains(page, 'action="%s"' % self.url)
        self.assertContains(page, "Keep me signed in")


# ==========================================================================
# Business profile
# ==========================================================================

class BusinessProfileTests(CacheClearingTestCase):

    def setUp(self):
        super().setUp()
        self.company, self.owner = make_company("Profile Rice", "profile.owner", mobile="9822233344")
        self.other, _other_user = make_company("Other Rice", "other.owner", mobile="9833344455")
        self.url = reverse("accounts:business_profile")
        self.client.login(username="profile.owner", password=PASSWORD)

    def post_data(self, **overrides):
        data = {
            "company_name": "Profile Rice",
            "owner_name": "Mr Profile",
            "email": "shop@profile.in",
            "mobile": "9822233344",
            "invoice_prefix": "PRF",
            "default_margin_percent": "8",
            **COMPLETE_PROFILE,
            "bank_account_no_confirm": COMPLETE_PROFILE["bank_account_no"],
        }
        data.update(overrides)
        return data

    def form(self, **overrides):
        return BusinessProfileForm(self.post_data(**overrides), instance=self.company)

    def test_gstin_fills_state_and_pan(self):
        gstin = valid_gstin("27", "AAPFU0939F")
        form = self.form(gst_number=gstin.lower(), state="Bihar", pan_number="")
        self.assertTrue(form.is_valid(), form.errors)
        company = form.save()
        self.assertEqual(company.gst_number, gstin)
        self.assertEqual(company.state, "Maharashtra")
        self.assertEqual(company.pan_number, "AAPFU0939F")

    def test_bad_gstin(self):
        for gstin in ["22AAAAA0000A1Z", "99AAPFU0939F1ZV", "27AAPFU0939F1ZX"]:
            with self.subTest(gstin=gstin):
                self.assertIn("gst_number", self.form(gst_number=gstin).errors)

    def test_pan_ifsc_upi_pincode_prefix(self):
        errors = self.form(
            pan_number="ABC123", bank_ifsc="SBIN1001234", upi_id="no-handle",
            pincode="011311", invoice_prefix="TOOLONG1",
        ).errors
        for field in ["pan_number", "bank_ifsc", "upi_id", "pincode", "invoice_prefix"]:
            self.assertIn(field, errors)
        form = self.form(pan_number="abcde1234f", bank_ifsc="sbin0001234", upi_id="profile@okicici", invoice_prefix="prf2")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["bank_ifsc"], "SBIN0001234")
        self.assertEqual(form.cleaned_data["invoice_prefix"], "PRF2")

    def test_account_confirm_mismatch(self):
        form = self.form(bank_account_no_confirm="123456789099")
        self.assertIn("bank_account_no_confirm", form.errors)

        form = self.form(bank_account_no="12345", bank_account_no_confirm="12345")
        self.assertIn("bank_account_no", form.errors)

    def test_unchanged_account_needs_no_confirm(self):
        Company.objects.filter(pk=self.company.pk).update(bank_account_no="123456789012")
        self.company.refresh_from_db()
        form = self.form(bank_account_no_confirm="")
        self.assertTrue(form.is_valid(), form.errors)

    def test_logo_rules(self):
        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (20, 20), "red").save(buffer, "PNG")
        good = SimpleUploadedFile("logo.png", buffer.getvalue(), content_type="image/png")
        form = BusinessProfileForm(self.post_data(), {"logo": good}, instance=self.company)
        self.assertTrue(form.is_valid(), form.errors)

        gif = BytesIO()
        Image.new("RGB", (20, 20), "red").save(gif, "GIF")
        bad = SimpleUploadedFile("logo.gif", gif.getvalue(), content_type="image/gif")
        form = BusinessProfileForm(self.post_data(), {"logo": bad}, instance=self.company)
        self.assertIn("logo", form.errors)

    def test_mobile_and_name_of_another_company_rejected(self):
        errors = self.form(mobile="9833344455", company_name="other rice").errors
        self.assertIn("mobile", errors)
        self.assertIn("company_name", errors)

    def test_owner_saves_own_company_only(self):
        response = self.client.post(self.url, self.post_data(company_name="Profile Rice Pvt"))
        self.assertRedirects(response, self.url)
        self.company.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.company.company_name, "Profile Rice Pvt")
        self.assertEqual(self.company.bank_ifsc, "SBIN0001234")
        self.assertEqual(self.other.company_name, "Other Rice")
        self.assertEqual(self.other.bank_ifsc, "")

    def test_tenant_isolation_ignores_injected_ids(self):
        self.client.post(
            self.url + f"?company={self.other.pk}",
            self.post_data(id=self.other.pk, pk=self.other.pk, company=self.other.pk, city="Patna"),
        )
        self.other.refresh_from_db()
        self.company.refresh_from_db()
        self.assertEqual(self.other.city, "")
        self.assertEqual(self.company.city, "Patna")

        # The other company's owner sees their own data, not ours.
        self.client.logout()
        self.client.login(username="other.owner", password=PASSWORD)
        page = self.client.get(self.url)
        self.assertContains(page, 'value="Other Rice"')
        self.assertNotContains(page, "Patna")

    def test_staff_is_read_only(self):
        staff = User.objects.create_user(username="profile.staff", password=PASSWORD)
        UserProfile.objects.create(user=staff, company=self.company, role="staff")
        self.client.logout()
        self.client.login(username="profile.staff", password=PASSWORD)

        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "disabled")
        self.assertNotContains(page, "Save business details")

        self.client.post(self.url, self.post_data(city="Gaya"))
        self.company.refresh_from_db()
        self.assertEqual(self.company.city, "")

    def test_manager_can_edit(self):
        manager = User.objects.create_user(username="profile.mgr", password=PASSWORD)
        UserProfile.objects.create(user=manager, company=self.company, role="manager")
        self.client.logout()
        self.client.login(username="profile.mgr", password=PASSWORD)
        self.client.post(self.url, self.post_data(city="Gaya"))
        self.company.refresh_from_db()
        self.assertEqual(self.company.city, "Gaya")

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])


# ==========================================================================
# profile_status + checkout gate
# ==========================================================================

class ProfileStatusTests(CacheClearingTestCase):

    def setUp(self):
        super().setUp()
        self.company, self.owner = make_company("Status Rice", "status.owner", mobile="9844455566")

    def test_incomplete(self):
        status = services.profile_status(self.company)
        self.assertFalse(status["complete"])
        missing = [field for field, _label in status["missing"]]
        self.assertIn("address", missing)
        self.assertIn("bank_ifsc", missing)
        self.assertNotIn("gst_number", missing)
        self.assertNotIn("company_name", missing)
        self.assertEqual(status["percent"], 30)  # 3 of 10

    def test_complete_without_gst(self):
        for field, value in COMPLETE_PROFILE.items():
            setattr(self.company, field, value)
        status = services.profile_status(self.company)
        self.assertTrue(status["complete"])
        self.assertEqual(status["percent"], 100)
        self.assertEqual(status["missing"], [])

    def test_none_company(self):
        self.assertFalse(services.profile_status(None)["complete"])

    def test_context_processor(self):
        self.client.login(username="status.owner", password=PASSWORD)
        response = self.client.get(reverse("accounts:business_profile"))
        self.assertIn("business_profile", response.context)
        self.assertFalse(response.context["business_profile"]["complete"])


@override_settings(SUBSCRIPTIONS_ENABLED=True)
class CheckoutGateTests(CacheClearingTestCase):

    def setUp(self):
        super().setUp()
        self.company, self.owner = make_company("Gate Rice", "gate.owner", mobile="9855566677")
        Plan.objects.get_or_create(
            code="monthly",
            defaults={"name": "Monthly", "price": 499, "duration_days": 30, "is_active": True},
        )
        self.client.login(username="gate.owner", password=PASSWORD)
        self.url = reverse("billing:checkout", args=["monthly"])

    def test_incomplete_profile_redirects_to_business_profile(self):
        response = self.client.get(self.url, follow=True)
        self.assertRedirects(response, reverse("accounts:business_profile"))
        self.assertContains(response, "Complete your business details before upgrading")

    def test_complete_profile_reaches_checkout(self):
        Company.objects.filter(pk=self.company.pk).update(**COMPLETE_PROFILE)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)


# ==========================================================================
# Security PIN lock
# ==========================================================================

class PinLockTests(CacheClearingTestCase):
    """
    Real logins go through the login page (so the middleware sees them).
    `client.login()` sessions are "internal" and never locked - that is what
    keeps every other test in the project unaffected.
    """

    def setUp(self):
        super().setUp()
        self.company, self.owner = make_company("Pin Rice", "pin.owner", mobile="9822233344")
        self.staff = User.objects.create_user(username="pin.staff", password=PASSWORD)
        UserProfile.objects.create(user=self.staff, company=self.company, role="staff", phone="9822233345")
        self.manager = User.objects.create_user(username="pin.manager", password=PASSWORD)
        UserProfile.objects.create(user=self.manager, company=self.company, role="manager", phone="9822233346")
        self.home = reverse("dashboard")
        self.unlock_home = reverse("accounts:pin_unlock") + "?next=%2F"

    # -- helpers ------------------------------------------------------------

    def real_login(self, username="pin.owner", remember="on"):
        response = self.client.post(
            reverse("accounts:login"), {"username": username, "password": PASSWORD, "remember": remember}
        )
        self.assertEqual(response.status_code, 302)
        return response

    def give_pin(self, user, raw="4826"):
        pin.set_pin(user, raw)

    def close_browser(self):
        """The browser-session cookie disappears; the persistent session stays."""
        self.client.cookies.pop(pin.COOKIE_NAME, None)

    def pin_row(self, user):
        return UserPin.objects.get(user=user)

    def age_session(self, minutes):
        session = self.client.session
        state = dict(session[pin.SESSION_KEY])
        state["seen"] -= minutes * 60
        session[pin.SESSION_KEY] = state
        session.save()

    # -- first PIN ----------------------------------------------------------

    def test_user_without_pin_must_create_one(self):
        self.real_login()
        response = self.client.get(self.home)
        self.assertRedirects(response, reverse("accounts:pin_setup") + "?next=%2F", fetch_redirect_response=False)

        page = self.client.get(reverse("accounts:pin_setup"))
        self.assertContains(page, 'inputmode="numeric"')
        self.assertContains(page, 'maxlength="4"')
        self.assertContains(page, 'autocomplete="off"')

        bad = self.client.post(reverse("accounts:pin_setup"), {"pin": "12a4", "pin_confirm": "12a4"})
        self.assertContains(bad, "exactly 4 digits")
        mismatch = self.client.post(reverse("accounts:pin_setup"), {"pin": "4826", "pin_confirm": "4827"})
        self.assertContains(mismatch, "do not match")
        self.assertFalse(UserPin.objects.filter(user=self.owner).exists())

        done = self.client.post(reverse("accounts:pin_setup"), {"pin": "4826", "pin_confirm": "4826", "next": "/"})
        self.assertRedirects(done, self.home, fetch_redirect_response=False)
        self.assertNotIn("4826", self.pin_row(self.owner).pin_hash)
        self.assertEqual(self.client.get(self.home).status_code, 200)

    def test_business_profile_opens_before_the_pin_is_chosen(self):
        # First stop after sign-up.
        self.real_login()
        self.assertEqual(self.client.get(reverse("accounts:business_profile")).status_code, 200)

    def test_password_login_counts_as_unlocked(self):
        self.give_pin(self.owner)
        self.real_login()
        self.assertEqual(self.client.get(self.home).status_code, 200)

    # -- browser closed / unlock -------------------------------------------

    def test_reopened_browser_asks_for_pin(self):
        self.give_pin(self.owner)
        self.real_login()
        self.assertEqual(self.client.get(self.home).status_code, 200)

        self.close_browser()
        self.assertRedirects(self.client.get(self.home), self.unlock_home, fetch_redirect_response=False)

        page = self.client.get(self.unlock_home)
        self.assertContains(page, "Forgot PIN?")

        wrong = self.client.post(reverse("accounts:pin_unlock"), {"pin": "0000", "next": "/"})
        self.assertContains(wrong, "4 attempts left")

        right = self.client.post(reverse("accounts:pin_unlock"), {"pin": "4826", "next": "/"})
        self.assertRedirects(right, self.home, fetch_redirect_response=False)
        self.assertEqual(self.client.get(self.home).status_code, 200)
        self.assertEqual(self.pin_row(self.owner).failed_attempts, 0)

    def test_unlock_cookie_is_a_browser_session_cookie(self):
        self.give_pin(self.owner)
        response = self.real_login()
        morsel = response.cookies[pin.COOKIE_NAME]
        self.assertEqual(morsel["max-age"], "")
        self.assertEqual(morsel["expires"], "")
        self.assertTrue(morsel["httponly"])

    def test_forged_or_stale_cookie_does_not_unlock(self):
        self.give_pin(self.owner)
        self.real_login()
        old_cookie = self.client.cookies[pin.COOKIE_NAME].value

        self.client.post(reverse("accounts:pin_lock"))
        self.client.cookies[pin.COOKIE_NAME] = old_cookie  # replay the old one
        self.assertRedirects(self.client.get(self.home), self.unlock_home, fetch_redirect_response=False)

        self.client.cookies[pin.COOKIE_NAME] = "made-up"
        self.assertRedirects(self.client.get(self.home), self.unlock_home, fetch_redirect_response=False)

    def test_five_wrong_pins_log_the_user_out(self):
        self.give_pin(self.owner)
        self.real_login()
        self.close_browser()

        for _attempt in range(4):
            response = self.client.post(reverse("accounts:pin_unlock"), {"pin": "1111"})
            self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse("accounts:pin_unlock"), {"pin": "1111"}, follow=True)
        self.assertRedirects(response, reverse("login"))
        self.assertContains(response, "Too many wrong PINs")

        self.assertEqual(self.pin_row(self.owner).failed_attempts, 0)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(self.home).status_code, 302)

    def test_forgot_pin_logs_out(self):
        self.give_pin(self.owner)
        self.real_login()
        self.close_browser()
        response = self.client.post(reverse("accounts:pin_forgot"))
        self.assertRedirects(response, reverse("login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_reopened_browser_without_a_pin_needs_the_password(self):
        self.real_login()
        self.close_browser()
        self.assertRedirects(self.client.get(self.home), reverse("login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    # -- idle and lock now --------------------------------------------------

    def test_idle_timeout_locks(self):
        self.give_pin(self.owner)
        self.real_login()
        self.client.get(self.home)

        self.age_session(14)
        self.assertEqual(self.client.get(self.home).status_code, 200)  # within 15 minutes

        self.age_session(16)
        self.assertRedirects(self.client.get(self.home), self.unlock_home, fetch_redirect_response=False)

    def test_idle_zero_means_never(self):
        security = pin.security_for(self.company)
        security.idle_lock_minutes = 0
        security.save()
        self.give_pin(self.owner)
        self.real_login()
        self.age_session(600)
        self.assertEqual(self.client.get(self.home).status_code, 200)

    def test_ping_keeps_an_active_page_unlocked(self):
        self.give_pin(self.owner)
        self.real_login()
        self.age_session(10)
        self.assertEqual(self.client.get(reverse("accounts:pin_ping")).json(), {"locked": False})
        self.age_session(10)  # 10 minutes since the ping, 20 since the page
        self.assertEqual(self.client.get(self.home).status_code, 200)

    def test_lock_now(self):
        self.give_pin(self.owner)
        self.real_login()
        self.assertContains(self.client.get(self.home), reverse("accounts:pin_lock"))

        response = self.client.post(reverse("accounts:pin_lock"))
        self.assertRedirects(response, reverse("accounts:pin_unlock"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(self.home), self.unlock_home, fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("accounts:pin_ping")).json(), {"locked": True})

    # -- change PIN ---------------------------------------------------------

    def test_change_pin_needs_current_pin_or_password(self):
        from django.contrib.auth.hashers import check_password

        self.give_pin(self.owner)
        self.real_login()
        url = reverse("accounts:pin_change")

        wrong = self.client.post(url, {"current": "9999", "pin": "1357", "pin_confirm": "1357"})
        self.assertContains(wrong, "not your current PIN or password")

        by_pin = self.client.post(url, {"current": "4826", "pin": "1357", "pin_confirm": "1357"})
        self.assertEqual(by_pin.status_code, 302)
        self.assertTrue(check_password("1357", self.pin_row(self.owner).pin_hash))

        by_password = self.client.post(url, {"current": PASSWORD, "pin": "2468", "pin_confirm": "2468"})
        self.assertEqual(by_password.status_code, 302)
        self.assertTrue(check_password("2468", self.pin_row(self.owner).pin_hash))

    # -- owner page ---------------------------------------------------------

    def test_owner_can_reset_a_pin_and_change_settings(self):
        self.give_pin(self.owner)
        self.give_pin(self.staff, "5555")
        self.real_login()
        url = reverse("accounts:security")

        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "pin.staff")
        self.assertContains(page, "pin.manager")

        response = self.client.post(url, {"action": "reset_pin", "user_id": self.staff.pk})
        self.assertRedirects(response, url, fetch_redirect_response=False)
        self.assertFalse(UserPin.objects.filter(user=self.staff).exists())

        response = self.client.post(url, {"action": "settings", "idle_lock_minutes": "5"})  # unticked = off
        self.assertRedirects(response, url, fetch_redirect_response=False)
        security = pin.security_for(self.company)
        self.assertFalse(security.pin_lock_enabled)
        self.assertEqual(security.idle_lock_minutes, 5)

        too_long = self.client.post(
            url, {"action": "settings", "pin_lock_enabled": "on", "idle_lock_minutes": "5000"}
        )
        self.assertEqual(too_long.status_code, 200)

    def test_owner_cannot_reset_another_companys_user(self):
        _other_company, outsider = make_company("Other Rice", "other.owner", mobile="9833344455")
        self.give_pin(outsider)
        self.give_pin(self.owner)
        self.real_login()
        response = self.client.post(reverse("accounts:security"), {"action": "reset_pin", "user_id": outsider.pk})
        self.assertEqual(response.status_code, 404)
        self.assertTrue(UserPin.objects.filter(user=outsider).exists())

    def test_reset_user_chooses_a_new_pin(self):
        self.give_pin(self.staff, "5555")
        self.real_login("pin.staff")
        self.assertEqual(self.client.get(self.home).status_code, 200)

        pin.reset_pin(self.staff)
        self.assertRedirects(
            self.client.get(self.home), reverse("accounts:pin_setup") + "?next=%2F", fetch_redirect_response=False
        )

    def test_non_owner_is_forbidden(self):
        for user in (self.manager, self.staff):
            self.client.logout()
            self.give_pin(user)
            self.real_login(user.username)
            self.assertEqual(self.client.get(reverse("accounts:security")).status_code, 403)
            response = self.client.post(
                reverse("accounts:security"), {"action": "reset_pin", "user_id": self.owner.pk}
            )
            self.assertEqual(response.status_code, 403)

    # -- switched off, exemptions, other logins -----------------------------

    def test_disabled_lock_never_redirects(self):
        security = pin.security_for(self.company)
        security.pin_lock_enabled = False
        security.save()

        self.real_login()
        self.assertEqual(self.client.get(self.home).status_code, 200)  # no PIN, no setup page
        self.close_browser()
        page = self.client.get(self.home)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, reverse("accounts:pin_lock"))

    @override_settings(PIN_LOCK_ENABLED=False)
    def test_site_wide_switch(self):
        self.real_login()
        self.close_browser()
        self.assertEqual(self.client.get(self.home).status_code, 200)

    def test_api_with_token_is_exempt(self):
        # The phone app (JWT) never needs the web PIN lock, even with no PIN set.
        token = self.client.post(reverse("api:token"), {"username": "pin.owner", "password": PASSWORD})
        self.assertEqual(token.status_code, 200)
        response = self.client.get(reverse("api:me"), HTTP_AUTHORIZATION="Bearer " + token.json()["access"])
        self.assertEqual(response.status_code, 200)

    def test_api_through_a_locked_browser_session_is_refused(self):
        self.give_pin(self.owner)
        self.real_login()
        self.assertEqual(self.client.get(reverse("api:me")).status_code, 200)  # unlocked: fine
        self.close_browser()
        response = self.client.get(reverse("api:me"))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(response.json()["pin_locked"])

    def test_internal_login_is_not_locked(self):
        # client.login()/force_login() never went through the web stack.
        self.client.login(username="pin.owner", password=PASSWORD)
        self.assertEqual(self.client.get(self.home).status_code, 200)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.home).status_code, 200)

    def test_session_from_before_pin_lock_logs_in_again(self):
        self.client.login(username="pin.owner", password=PASSWORD)
        session = self.client.session
        del session[pin.SESSION_KEY]
        session.save()
        self.assertRedirects(self.client.get(self.home), reverse("login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_defaults_lock_on_with_15_minutes(self):
        security = pin.security_for(self.company)
        self.assertTrue(security.pin_lock_enabled)
        self.assertEqual(security.idle_lock_minutes, 15)


class PinApiTests(CacheClearingTestCase):

    def setUp(self):
        super().setUp()
        self.company, self.user = make_company("Api Pin Rice", "api.pin", mobile="9844455566")
        self.client.force_login(self.user)

    def post(self, name, data):
        return self.client.post(reverse(name), data, content_type="application/json")

    def test_status_set_and_verify(self):
        self.assertFalse(self.client.get(reverse("api:pin_status")).json()["has_pin"])

        self.assertEqual(self.post("api:pin_set", {"pin": "12"}).status_code, 400)
        self.assertEqual(self.post("api:pin_set", {"pin": "4826"}).json(), {"ok": True})

        # Changing needs the current PIN or the password.
        self.assertEqual(self.post("api:pin_set", {"pin": "1111"}).status_code, 400)
        self.assertEqual(self.post("api:pin_set", {"pin": "1111", "current_pin": "4826"}).status_code, 200)

        self.assertEqual(self.post("api:pin_verify", {"pin": "1111"}).json(), {"ok": True})
        wrong = self.post("api:pin_verify", {"pin": "2222"})
        self.assertEqual(wrong.status_code, 400)
        self.assertEqual(wrong.json()["attempts_left"], 4)

    def test_five_wrong_pins_force_a_new_login(self):
        pin.set_pin(self.user, "4826")
        for _attempt in range(4):
            self.post("api:pin_verify", {"pin": "0000"})
        last = self.post("api:pin_verify", {"pin": "0000"})
        self.assertEqual(last.status_code, 403)
        self.assertTrue(last.json()["logout"])
