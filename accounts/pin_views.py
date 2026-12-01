"""
Security PIN screens.

    /account/pin/setup/     choose a 4-digit PIN (first time, or after an owner reset)
    /account/pin/unlock/    enter the PIN to continue a locked session
    /account/pin/change/    new PIN, proven with the current PIN or the password
    /account/pin/lock/      POST: lock now
    /account/pin/forgot/    POST: log out, to log in with the password
    /account/pin/ping/      GET (top bar idle timer): keep-alive while active
    /account/security/      owner: PIN lock on/off, idle minutes, reset PINs

The /account/pin/ pages are skipped by PinLockMiddleware, so each one checks
the lock state itself.
"""

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from core.models import UserProfile
from core.permissions import OWNER, role_of

from . import pin
from .forms import CompanySecurityForm, PinChangeForm, PinSetupForm, PinUnlockForm
from .models import UserPin
from .views import _safe_next


def _go_next(request, default="dashboard"):
    return redirect(_safe_next(request) or default)


def _logout_to_login(request, message, level=messages.WARNING):
    logout(request)
    messages.add_message(request, level, message)
    return redirect("login")


def _locked(request):
    """True when PIN lock applies and this browser session is not unlocked."""
    security = pin.lock_settings_for(request)
    return security is not None and not pin.is_unlocked(request, security)


@login_required
def pin_setup(request):
    if _locked(request):
        if pin.has_pin(request.user):
            return redirect("accounts:pin_unlock")
        return _logout_to_login(request, _("Your session was locked. Please log in again."))

    if pin.has_pin(request.user):
        return redirect("accounts:pin_change")

    form = PinSetupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        pin.set_pin(request.user, form.cleaned_data["pin"])
        messages.success(request, _("Your Security PIN is set. You'll need it when you reopen the app."))
        return _go_next(request)

    return render(request, "accounts/pin_setup.html", {"form": form, "next": _safe_next(request)})


@login_required
def pin_unlock(request):
    if not _locked(request):
        return _go_next(request)

    if not pin.has_pin(request.user):
        return redirect("accounts:pin_setup")

    form = PinUnlockForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ok, left = pin.verify_pin(request.user, form.cleaned_data["pin"])
        if ok:
            pin.mark_unlocked(request)
            return _go_next(request)
        if left <= 0:
            return _logout_to_login(
                request,
                _("Too many wrong PINs. Log in with your password to continue."),
                messages.ERROR,
            )
        form.add_error("pin", _("Wrong PIN. %(left)d attempts left.") % {"left": left})

    return render(request, "accounts/pin_unlock.html", {"form": form, "next": _safe_next(request)})


@login_required
def pin_change(request):
    if _locked(request):
        return redirect("accounts:pin_unlock")
    if not pin.has_pin(request.user):
        return redirect("accounts:pin_setup")

    form = PinChangeForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        pin.set_pin(request.user, form.cleaned_data["pin"])
        messages.success(request, _("Your Security PIN was changed."))
        return _go_next(request)

    return render(request, "accounts/pin_change.html", {"form": form, "next": _safe_next(request)})


@login_required
@require_POST
def pin_lock_now(request):
    if pin.lock_settings_for(request) is None:
        return redirect("dashboard")
    pin.lock(request)
    return redirect("accounts:pin_unlock")


@require_GET
def pin_ping(request):
    """Idle timer keep-alive from the top bar: refreshes 'last seen' while unlocked."""
    if not request.user.is_authenticated:
        return JsonResponse({"locked": True})
    security = pin.lock_settings_for(request)
    if security is None:
        return JsonResponse({"locked": False})
    if not pin.is_unlocked(request, security):
        return JsonResponse({"locked": True})
    pin.touch(request)
    return JsonResponse({"locked": False})


@require_POST
def pin_forgot(request):
    return _logout_to_login(
        request,
        _("Log in with your password. If you can't remember your PIN, ask the owner to reset it."),
        messages.INFO,
    )


@login_required
def security_settings(request):
    company = getattr(request, "company", None)
    if company is None:
        messages.error(request, _("Your login is not linked to a business."))
        return redirect("dashboard")
    if not (request.user.is_superuser or role_of(request) == OWNER):
        raise PermissionDenied

    security = pin.security_for(company)

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "settings":
            form = CompanySecurityForm(request.POST, instance=security)
            if form.is_valid():
                form.save()
                messages.success(request, _("Security settings saved."))
                return redirect("accounts:security")
            messages.error(request, _("Please fix the highlighted fields."))

        elif action == "reset_pin":
            profile = get_object_or_404(UserProfile, company=company, user_id=request.POST.get("user_id"))
            pin.reset_pin(profile.user)
            messages.success(
                request,
                _("PIN reset for %(name)s. They will choose a new PIN after logging in with their password.")
                % {"name": profile.user.get_full_name() or profile.user.username},
            )
            return redirect("accounts:security")
        else:
            return redirect("accounts:security")
    else:
        form = CompanySecurityForm(instance=security)

    profiles = list(
        UserProfile.objects.filter(company=company).select_related("user").order_by("user__username")
    )
    with_pin = set(
        UserPin.objects.filter(user_id__in=[p.user_id for p in profiles]).values_list("user_id", flat=True)
    )
    members = [{"profile": p, "has_pin": p.user_id in with_pin} for p in profiles]

    return render(request, "accounts/security.html", {
        "form": form,
        "security": security,
        "members": members,
        "own_pin": request.user.pk in with_pin,
    })
