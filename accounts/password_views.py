"""
Forgot-password screens (see accounts/password_reset.py for the rules).

    /password-reset/                 email
    /account/password/verify/        6-digit code, resend with countdown
    /account/password/resend/        POST: new code
    /account/password/new/           new password + confirm
    /account/password/done/          success -> login

Every answer about the email is the same whether or not it has an account.
"""

from django import forms
from django.contrib import messages
from django.contrib.auth.forms import SetPasswordForm
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import password_reset as reset
from .services import OTPRateLimited, client_ip, email_verification_enabled


class EmailForm(forms.Form):
    email = forms.EmailField(
        label=gettext_lazy("Registered email address"),
        max_length=254,
        widget=forms.EmailInput(attrs={
            "autocomplete": "email", "autofocus": True, "inputmode": "email",
            "placeholder": "name@example.com",
        }),
        error_messages={"invalid": gettext_lazy("Enter a valid email address."),
                        "required": gettext_lazy("Enter your email address.")},
    )


class CodeForm(forms.Form):
    code = forms.CharField(
        label=gettext_lazy("Verification code"), max_length=7,
        error_messages={"required": gettext_lazy("Enter the 6-digit code.")},
    )

    def clean_code(self):
        digits = "".join(ch for ch in self.cleaned_data["code"] if ch.isdigit())
        if len(digits) != 6:
            raise forms.ValidationError(_("Enter the 6-digit code."))
        return digits


class NewPasswordForm(SetPasswordForm):
    """Django's own form: runs AUTH_PASSWORD_VALIDATORS and hashes the password."""

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.fields["new_password1"].label = _("New password")
        self.fields["new_password2"].label = _("Confirm new password")
        for name in ("new_password1", "new_password2"):
            self.fields[name].widget.attrs.update({"autocomplete": "new-password"})
        self.fields["new_password1"].widget.attrs["autofocus"] = True


def _sent_message(email):
    return _(
        "If %(email)s is registered with us, a 6-digit code is on its way. "
        "It is valid for %(minutes)d minutes."
    ) % {"email": email, "minutes": int(reset.RESET_OTP_TTL.total_seconds() // 60)}


def _email_off(request):
    """No email service yet: explain how to get the password reset instead."""
    return render(request, "accounts/password_reset/email_off.html")


@never_cache
def forgot(request):
    """Step 1: ask for the email and send a code."""
    if not email_verification_enabled():
        return _email_off(request)
    form = EmailForm(request.POST or None, initial={"email": request.session.get(reset.SESSION_EMAIL, "")})

    if request.method == "POST" and form.is_valid():
        email = reset.normalize_email(form.cleaned_data["email"])
        request.session.pop(reset.SESSION_GRANT, None)
        try:
            reset.request_code(email, client_ip(request))
        except OTPRateLimited as limited:
            # Same for every email: a code was asked for very recently.
            request.session[reset.SESSION_EMAIL] = email
            messages.warning(request, limited.message)
            return redirect("accounts:password_verify")
        except Exception:  # noqa: BLE001 - mail server down / misconfigured
            form.add_error(None, _("We couldn't send the email right now. Please try again in a few minutes."))
        else:
            request.session[reset.SESSION_EMAIL] = email
            messages.success(request, _sent_message(email))
            return redirect("accounts:password_verify")

    return render(request, "accounts/password_reset/forgot.html", {"form": form})


@never_cache
def verify(request):
    """Step 2: the code from the email."""
    if not email_verification_enabled():
        return redirect("password_reset")
    email = request.session.get(reset.SESSION_EMAIL)
    if not email:
        return redirect("password_reset")

    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        outcome, left, user_ids = reset.verify_code(email, form.cleaned_data["code"], client_ip(request))
        if outcome == reset.OK:
            reset.give_grant(request.session, email, user_ids)
            request.session.cycle_key()          # new session id once the email is proven
            return redirect("accounts:password_new")
        if outcome == reset.WRONG:
            form.add_error("code", _("That code is not right. %(left)d tries left.") % {"left": left})
        elif outcome == reset.DEAD:
            form.add_error("code", _("Too many wrong tries. Ask for a new code."))
        elif outcome == reset.EXPIRED:
            form.add_error("code", _("This code has expired. Ask for a new one."))
        elif outcome == reset.THROTTLED:
            form.add_error("code", _("Too many attempts from this network. Wait 15 minutes and try again."))
        else:
            form.add_error("code", _("There is no active code. Ask for a new one."))

    return render(request, "accounts/password_reset/verify.html", {
        "form": form,
        "email": email,
        "resend_wait": reset.resend_wait_seconds(email),
        "otp_minutes": int(reset.RESET_OTP_TTL.total_seconds() // 60),
    })


@require_POST
def resend(request):
    if not email_verification_enabled():
        return redirect("password_reset")
    email = request.session.get(reset.SESSION_EMAIL)
    if not email:
        return redirect("password_reset")
    try:
        reset.request_code(email, client_ip(request))
    except OTPRateLimited as limited:
        messages.warning(request, limited.message)
    except Exception:  # noqa: BLE001
        messages.error(request, _("We couldn't send the email right now. Please try again in a few minutes."))
    else:
        messages.success(request, _sent_message(email))
    return redirect("accounts:password_verify")


@never_cache
def new_password(request):
    """Step 3: only after the code was right, only for that email's logins."""
    if not email_verification_enabled():
        return redirect("password_reset")
    users = reset.grant_users(request.session)
    if not users:
        messages.warning(request, _("Your verification has expired. Ask for a new code."))
        return redirect("password_reset")

    chosen = users[0]
    if len(users) > 1:
        wanted = request.POST.get("username") or request.GET.get("username")
        chosen = next((u for u in users if u.username == wanted), None)

    form = NewPasswordForm(chosen, request.POST or None) if chosen else None
    if request.method == "POST" and chosen is not None and form.is_valid():
        email = chosen.email
        form.save()                                  # set_password() + save, hashed
        reset.finish_reset(request.session, chosen, email)
        request.session["pwreset_done_user"] = chosen.username
        return redirect("accounts:password_done")
    if request.method == "POST" and chosen is None:
        messages.error(request, _("Choose the login to reset."))

    return render(request, "accounts/password_reset/new_password.html", {
        "form": form or NewPasswordForm(users[0]),
        "users": users,
        "chosen": chosen,
    })


@never_cache
def done(request):
    username = request.session.pop("pwreset_done_user", None)
    if not username:
        return redirect("login")
    return render(request, "accounts/password_reset/done.html", {"username": username})


# --------------------------------------------------------------------------
# Change password while logged in (needs the current password, no email)
# --------------------------------------------------------------------------

from django.contrib.auth import update_session_auth_hash  # noqa: E402
from django.contrib.auth.decorators import login_required  # noqa: E402
from django.contrib.auth.forms import PasswordChangeForm  # noqa: E402


@login_required
@never_cache
def change_password(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    form.fields["old_password"].label = _("Current password")
    form.fields["new_password1"].label = _("New password")
    form.fields["new_password2"].label = _("Confirm new password")
    if request.method == "POST" and form.is_valid():
        user = form.save()                       # hashed by Django
        update_session_auth_hash(request, user)  # stay logged in here; other devices are signed out
        messages.success(request, _("Your password was changed. Other devices were signed out."))
        return redirect("dashboard")
    return render(request, "accounts/password_change.html", {"form": form})
