"""
Free-access mode (subscriptions switched off) and forgot password with an
emailed code.
"""

import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts import password_reset as reset
from accounts.models import EmailOTP
from billing.models import Plan, Subscription
from billing.services import access_blocked, subscription_for, subscriptions_enabled
from core.models import Customer, Mill, UserProfile
from core.tests import make_company, mill_post

PASSWORD = "TestPass#2026"
NEW_PASSWORD = "Fresh-Mango-Rice-42"


def expire(company):
    subscription = subscription_for(company)
    subscription.end_date = timezone.localdate() - timedelta(days=30)
    subscription.status = getattr(Subscription, "EXPIRED", subscription.status)
    subscription.save()
    return subscription


# ==========================================================================
# 1. Free-access mode
# ==========================================================================

class FreeAccessTests(TestCase):

    def setUp(self):
        cache.clear()
        self.company, self.user = make_company("Free Co", "free_owner")
        self.client.login(username="free_owner", password=PASSWORD)

    def test_free_mode_is_the_default(self):
        self.assertFalse(subscriptions_enabled())

    def test_expired_company_can_still_save_on_web_and_api(self):
        expire(self.company)
        self.assertFalse(access_blocked(self.company))
        response = self.client.post(reverse("add_mill"), mill_post(mill_name="Saved While Expired"))
        self.assertNotEqual(response.get("Location", ""), reverse("billing:home"))
        self.assertTrue(Mill.objects.filter(company=self.company, mill_name="Saved While Expired").exists())

        from rest_framework.test import APIClient

        api = APIClient()
        api.force_authenticate(self.user)
        response = api.post("/api/v1/customers/", {"customer_name": "API Stores"}, format="json")
        self.assertIn(response.status_code, (200, 201), response.content)
        me = api.get("/api/v1/me/").json()
        self.assertTrue(me["subscription"]["free_access"])
        self.assertFalse(me["subscription"]["is_expired"])

    def test_no_subscription_menu_banner_or_billing_redirect(self):
        expire(self.company)
        page = self.client.get(reverse("dashboard"))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Your subscription has ended")
        self.assertNotContains(page, "Renew now")
        self.assertNotContains(page, reverse("billing:home"))
        # The billing page itself says it is free and goes back to the app.
        response = self.client.get(reverse("billing:home"))
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)

    def test_subscription_data_is_kept(self):
        subscription = expire(self.company)
        self.client.get(reverse("dashboard"))
        self.assertTrue(Subscription.objects.filter(pk=subscription.pk).exists())
        self.assertTrue(Plan.objects.model is Plan)   # billing models still importable

    def test_roles_and_company_isolation_still_apply(self):
        expire(self.company)
        staff = User.objects.create_user(username="staff_free", password=PASSWORD)
        UserProfile.objects.create(user=staff, company=self.company, role="staff")
        other, _user = make_company("Other Co", "other_free")
        theirs = Customer.objects.create(company=other, customer_name="Not yours")

        self.client.logout()
        self.client.login(username="staff_free", password=PASSWORD)
        # A manager-only screen is still refused for staff.
        response = self.client.get(reverse("numbering_settings"))
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)
        # Another company's customer is still invisible.
        response = self.client.get(reverse("edit_customer", args=[theirs.id]))
        self.assertEqual(response.status_code, 404)

    def test_new_signup_gets_everything(self):
        self.client.logout()
        page = self.client.get(reverse("accounts:signup"))
        self.assertContains(page, "all features included")
        self.assertNotContains(page, "day free trial")

    @override_settings(SUBSCRIPTIONS_ENABLED=True)
    def test_switching_enforcement_back_on_works(self):
        expire(self.company)
        self.assertTrue(access_blocked(self.company))
        response = self.client.post(reverse("add_mill"), mill_post(mill_name="Blocked Mill"))
        self.assertRedirects(response, reverse("billing:home"), fetch_redirect_response=False)
        self.assertFalse(Mill.objects.filter(mill_name="Blocked Mill").exists())


# ==========================================================================
# 2. Forgot password
# ==========================================================================

@override_settings(EMAIL_VERIFICATION_ENABLED=True)
class ForgotPasswordTests(TestCase):

    def setUp(self):
        cache.clear()
        self.company, self.user = make_company("Reset Co", "reset_user")
        self.user.email = "owner@resetco.in"
        self.user.save()
        self.other_company, self.other = make_company("Other Co", "other_user")
        self.other.email = "someone@else.in"
        self.other.save()

    # ------------------------------------------------------------ helpers

    def ask(self, email="owner@resetco.in"):
        return self.client.post(reverse("password_reset"), {"email": email})

    def code_from_mail(self):
        return re.search(r"verification code is: (\d{6})", mail.outbox[-1].body).group(1)

    def verify(self, code):
        return self.client.post(reverse("accounts:password_verify"), {"code": code})

    def set_password(self, one=NEW_PASSWORD, two=NEW_PASSWORD):
        return self.client.post(reverse("accounts:password_new"), {"new_password1": one, "new_password2": two})

    def full_reset(self):
        self.ask()
        self.verify(self.code_from_mail())
        return self.set_password()

    # ------------------------------------------------------------ tests

    def test_login_page_links_to_forgot_password(self):
        page = self.client.get(reverse("login"))
        self.assertContains(page, reverse("password_reset"))
        self.assertEqual(self.client.get(reverse("password_reset")).status_code, 200)

    def test_registered_email_receives_a_hashed_5_minute_code(self):
        response = self.ask("Owner@ResetCo.in ")
        self.assertRedirects(response, reverse("accounts:password_verify"))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["owner@resetco.in"])
        self.assertIn("Password Reset Verification Code", message.subject)
        self.assertIn("valid for 5 minutes", message.body)
        code = self.code_from_mail()
        otp = EmailOTP.objects.get(purpose=EmailOTP.PASSWORD_RESET)
        self.assertNotEqual(otp.code_hash, code)
        self.assertNotIn(code, otp.code_hash)
        self.assertEqual(otp.user, self.user)
        self.assertAlmostEqual((otp.expires_at - otp.created_at).total_seconds(), 300, delta=1)

    def test_unknown_email_looks_the_same_and_sends_nothing(self):
        known = self.ask("owner@resetco.in")
        self.client.session.flush()
        unknown = self.client.post(reverse("password_reset"), {"email": "nobody@nowhere.in"})
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known["Location"], unknown["Location"])
        self.assertEqual(len(mail.outbox), 1)          # only the real one
        page = self.client.get(reverse("accounts:password_verify"))
        self.assertContains(page, "If <span class=\"otp-email\">nobody@nowhere.in</span> has an account")
        # Wrong-code answers look the same too.
        self.assertContains(self.verify("123456"), "tries left")

    def test_invalid_email_format_is_refused(self):
        response = self.ask("not-an-email")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter a valid email address.")
        self.assertEqual(len(mail.outbox), 0)

    def test_correct_code_then_new_password_works_and_old_does_not(self):
        response = self.full_reset()
        self.assertRedirects(response, reverse("accounts:password_done"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("accounts:password_done")), "Password changed")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        self.assertFalse(self.user.check_password(PASSWORD))
        self.assertNotIn(NEW_PASSWORD, self.user.password)          # hashed
        self.assertTrue(self.client.login(username="reset_user", password=NEW_PASSWORD))
        self.assertFalse(self.client.login(username="reset_user", password=PASSWORD))
        # A "password changed" notice was emailed too.
        self.assertIn("Your password was changed", mail.outbox[-1].subject)

    def test_wrong_code_is_rejected_and_attempts_are_limited(self):
        self.ask()
        real = self.code_from_mail()
        wrong = "000000" if real != "000000" else "111111"
        for _ in range(4):
            self.assertContains(self.verify(wrong), "tries left")
        self.assertContains(self.verify(wrong), "Too many wrong tries")
        # Even the right code is dead now.
        self.assertContains(self.verify(real), "Ask for a new")
        self.assertEqual(self.client.get(reverse("accounts:password_new")).status_code, 302)

    def test_expired_code_is_rejected(self):
        self.ask()
        code = self.code_from_mail()
        EmailOTP.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertContains(self.verify(code), "expired")

    def test_code_is_single_use(self):
        self.ask()
        code = self.code_from_mail()
        self.assertRedirects(self.verify(code), reverse("accounts:password_new"))
        self.set_password()
        # The same code cannot open the reset again.
        self.client.post(reverse("password_reset"), {"email": "owner@resetco.in"})  # cooldown -> verify page
        self.assertNotEqual(self.verify(code).status_code, 302)

    def test_resend_closes_the_old_code_and_has_a_cooldown(self):
        self.ask()
        first = self.code_from_mail()
        # Within the cooldown nothing new is sent.
        response = self.client.post(reverse("accounts:password_resend"), follow=True)
        self.assertContains(response, "Please wait")
        self.assertEqual(len(mail.outbox), 1)
        # After the cooldown a new code replaces the old one.
        EmailOTP.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        self.client.post(reverse("accounts:password_resend"))
        self.assertEqual(len(mail.outbox), 2)
        second = self.code_from_mail()
        self.assertEqual(EmailOTP.objects.filter(closed_at__isnull=True).count(), 1)
        if first != second:
            self.assertContains(self.verify(first), "not right")
        self.assertRedirects(self.verify(second), reverse("accounts:password_new"))

    def test_hourly_cap(self):
        for i in range(5):
            EmailOTP.objects.update(created_at=timezone.now() - timedelta(minutes=2))
            self.ask()
        self.assertEqual(len(mail.outbox), 5)
        EmailOTP.objects.update(created_at=timezone.now() - timedelta(minutes=5))
        response = self.client.post(reverse("password_reset"), {"email": "owner@resetco.in"}, follow=True)
        self.assertContains(response, "Too many codes requested")
        self.assertEqual(len(mail.outbox), 5)

    def test_password_mismatch_and_weak_passwords_are_refused(self):
        self.ask()
        self.verify(self.code_from_mail())
        response = self.set_password(NEW_PASSWORD, NEW_PASSWORD + "x")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "didn")                       # Django: "The two password fields didn’t match."
        for weak in ("12345678", "password", "abc", "reset_user1"):
            response = self.set_password(weak, weak)
            self.assertEqual(response.status_code, 200, weak)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_code_cannot_reset_another_users_password(self):
        self.ask()
        self.verify(self.code_from_mail())
        # Trying to pick another login on the new-password screen does nothing to it.
        self.client.post(reverse("accounts:password_new"), {
            "username": "other_user", "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.other.refresh_from_db()
        self.assertTrue(self.other.check_password(PASSWORD))
        # Someone else's code does not work for this email either.
        self.client.session.flush()
        mail.outbox.clear()
        self.client.post(reverse("password_reset"), {"email": "someone@else.in"})
        other_code = self.code_from_mail()
        self.client.post(reverse("password_reset"), {"email": "owner@resetco.in"})   # switches to our email
        response = self.verify(other_code)
        self.assertNotEqual(response.status_code, 302)

    def test_new_password_page_needs_a_verified_code(self):
        self.ask()
        response = self.client.get(reverse("accounts:password_new"))
        self.assertRedirects(response, reverse("password_reset"))
        response = self.set_password()
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_grant_expires(self):
        self.ask()
        self.verify(self.code_from_mail())
        session = self.client.session
        session[reset.SESSION_GRANT]["until"] = (timezone.now() - timedelta(seconds=1)).timestamp()
        session.save()
        self.set_password()
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_two_logins_on_one_email_choose_which(self):
        twin = User.objects.create_user(username="reset_twin", password=PASSWORD, email="owner@resetco.in")
        UserProfile.objects.create(user=twin, company=self.company, role="staff")
        self.ask()
        self.verify(self.code_from_mail())
        page = self.client.get(reverse("accounts:password_new"))
        self.assertContains(page, "reset_twin")
        self.client.post(reverse("accounts:password_new"), {
            "username": "reset_twin", "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        twin.refresh_from_db()
        self.user.refresh_from_db()
        self.assertTrue(twin.check_password(NEW_PASSWORD))
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_inactive_user_gets_no_code(self):
        self.user.is_active = False
        self.user.save()
        self.ask()
        self.assertEqual(len(mail.outbox), 0)

    def test_mail_failure_is_reported_not_crashed(self):
        with mock.patch("accounts.password_reset.send_mail", side_effect=OSError("smtp down")):
            response = self.ask()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "couldn")

    def test_other_sessions_are_signed_out(self):
        other_browser = self.client_class()
        other_browser.login(username="reset_user", password=PASSWORD)
        self.assertEqual(other_browser.get(reverse("dashboard")).status_code, 200)
        self.full_reset()
        response = other_browser.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)          # back to login


# ==========================================================================
# 3. Running without an email service (EMAIL_VERIFICATION_ENABLED off)
# ==========================================================================

class NoEmailModeTests(TestCase):

    def setUp(self):
        cache.clear()

    def signup_data(self):
        return {
            "company_name": "No Mail Traders", "owner_name": "Suresh Kumar", "email": "suresh@nomail.in",
            "mobile": "9812345678", "username": "nomail.traders",
            "password1": "Basmati-Rice-2026", "password2": "Basmati-Rice-2026",
        }

    def test_signup_creates_the_account_without_a_code(self):
        response = self.client.post(reverse("accounts:signup"), self.signup_data())
        self.assertRedirects(response, reverse("accounts:business_profile"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 0)
        user = User.objects.get(username="nomail.traders")
        self.assertTrue(user.check_password("Basmati-Rice-2026"))
        self.assertFalse(user.account_security.email_verified)
        self.assertTrue(UserProfile.objects.filter(user=user, role="owner").exists())
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.id)

    def test_signup_still_refuses_duplicates(self):
        self.client.post(reverse("accounts:signup"), self.signup_data())
        self.client.logout()
        response = self.client.post(reverse("accounts:signup"), self.signup_data())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(username="nomail.traders").count(), 1)

    def test_forgot_password_explains_instead_of_sending(self):
        page = self.client.get(reverse("password_reset"))
        self.assertContains(page, "not available yet")
        self.client.post(reverse("password_reset"), {"email": "x@y.in"})
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(EmailOTP.objects.exists())
        for name in ("accounts:password_verify", "accounts:password_new"):
            self.assertRedirects(self.client.get(reverse(name)), reverse("password_reset"))

    def test_logged_in_user_can_change_password(self):
        company, user = make_company("Change Co", "change_user")
        self.client.login(username="change_user", password=PASSWORD)
        url = reverse("accounts:password_change")
        response = self.client.post(url, {"old_password": "wrong", "new_password1": NEW_PASSWORD,
                                          "new_password2": NEW_PASSWORD})
        self.assertEqual(response.status_code, 200)
        response = self.client.post(url, {"old_password": PASSWORD, "new_password1": NEW_PASSWORD,
                                          "new_password2": NEW_PASSWORD})
        self.assertRedirects(response, reverse("dashboard"), fetch_redirect_response=False)
        user.refresh_from_db()
        self.assertTrue(user.check_password(NEW_PASSWORD))
        # Still logged in on this device.
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)

    def test_old_code_screens_never_try_to_send_email(self):
        with mock.patch("accounts.services.send_mail", side_effect=OSError("no smtp")) as sender, \
                mock.patch("accounts.password_reset.send_mail", side_effect=OSError("no smtp")) as sender2:
            for url in (reverse("accounts:verify"), reverse("accounts:resend")):
                response = self.client.post(url, {"code": "123456"}, follow=True)
                self.assertNotContains(response, "send the email")
            response = self.client.post(reverse("accounts:signup"), self.signup_data(), follow=True)
            self.assertNotContains(response, "send the email")
            self.client.logout()
            response = self.client.post(reverse("password_reset"), {"email": "suresh@nomail.in"}, follow=True)
            self.assertNotContains(response, "send the email")
        sender.assert_not_called()
        sender2.assert_not_called()
