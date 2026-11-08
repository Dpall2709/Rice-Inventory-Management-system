"""
Security PIN lock (see accounts/pin.py for the rules).

Runs after CompanyMiddleware (needs request.company). For a logged-in user
whose company has PIN lock switched on:

    no PIN yet                     -> /account/pin/setup/
    browser reopened / idle / Lock -> /account/pin/unlock/?next=...
    locked and no PIN to unlock    -> logged out, log in with the password

Puts request.pin_lock = {"enabled", "idle_minutes", "has_pin"} on every
request, for the Lock button and the idle timer in the top bar.
"""

from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _

from . import pin


class PinLockMiddleware:

    # Never redirected to the PIN pages.
    EXEMPT_PREFIXES = (
        "/account/pin/",
        "/account/login/",
        "/account/signup/",
        "/account/check/",
        "/login/",
        "/logout/",
        "/register/",
        "/password-reset/",
        "/i18n/",
        "/admin/",
        "/static/",
        "/media/",
        "/favicon.ico",
    )

    # The JSON API. Phone (JWT) calls are stateless and never seen as logged in
    # here, so they always pass; the app has its own /api/v1/pin/ endpoints.
    # Only a *browser session* calling the API is checked, and gets a JSON 403
    # instead of a redirect - otherwise a locked browser could still read data
    # through the browsable API.
    API_PREFIX = "/api/"

    # Pages that may open before the PIN is chosen (still only while unlocked).
    # The business profile is the first stop after sign-up.
    SETUP_DEFERRED_PREFIXES = ("/account/business/",)

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Lets the user_logged_in signal tell a real login from a test/shell one.
        setattr(request, pin.HTTP_MARKER, True)
        request.pin_lock = {"enabled": False, "idle_minutes": 0, "has_pin": False}

        response = self._check(request)
        if response is None:
            response = self.get_response(request)
        return pin.sync_cookie(request, response)

    def _check(self, request):
        security = pin.lock_settings_for(request)
        if security is None:
            return None

        user_has_pin = pin.has_pin(request.user)
        request.pin_lock = {
            "enabled": True,
            "idle_minutes": security.idle_lock_minutes,
            "has_pin": user_has_pin,
        }

        if request.path.startswith(self.EXEMPT_PREFIXES):
            return None

        if request.path.startswith(self.API_PREFIX):
            if pin.is_unlocked(request, security):
                return None
            return JsonResponse(
                {"detail": _("The app is locked. Enter your PIN."), "pin_locked": True}, status=403
            )

        if not pin.has_state(request):
            # A session from before PIN lock existed: start again with the password.
            return self._logout(request, _("For your security, please log in again."))

        if pin.is_internal(request):
            pin.touch(request)
            return None

        if not pin.is_unlocked(request, security):
            pin.lock(request)
            if not user_has_pin:
                return self._logout(request, _("Your session was locked. Please log in again."))
            return redirect(self._with_next("accounts:pin_unlock", request))

        pin.touch(request)

        if not user_has_pin and not request.path.startswith(self.SETUP_DEFERRED_PREFIXES):
            return redirect(self._with_next("accounts:pin_setup", request))
        return None

    @staticmethod
    def _with_next(url_name, request):
        url = reverse(url_name)
        if request.method == "GET":
            url += "?" + urlencode({"next": request.get_full_path()})
        return url

    @staticmethod
    def _logout(request, message):
        logout(request)
        messages.warning(request, message)
        return redirect("login")
