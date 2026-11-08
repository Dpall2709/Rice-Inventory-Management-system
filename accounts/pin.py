"""
Security PIN lock - the rules in one place.

How a browser session is "unlocked"
-----------------------------------
The session holds a small state dict (SESSION_KEY):

    {"mode": "http" | "internal", "nonce": "<random>", "seen": <unix time>}

and the browser holds a signed *browser-session* cookie (COOKIE_NAME) with the
same nonce. That cookie has no expiry, so the browser deletes it when it is
closed - while a "Keep me signed in" session cookie survives. So:

    cookie matches nonce, and not idle too long   -> unlocked
    cookie missing / wrong (browser was reopened) -> locked, ask for the PIN
    idle longer than the company allows           -> locked, ask for the PIN

The cookie is only written right after a password login or a correct PIN,
never "repaired" on an ordinary request, otherwise reopening the browser would
silently unlock it.

Logins that did not come through the web stack (Django's test client
`login()`/`force_login()`, a shell script) get mode "internal" and are never
locked: no person is sitting at a browser there, and nobody can create such a
session from outside. Real logins always pass PinLockMiddleware, which marks
the request, so they get mode "http" and the full rules.
"""

import secrets
import time

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password

from .models import CompanySecurity, UserPin

SESSION_KEY = "pin_lock"
COOKIE_NAME = "pin_unlock"
COOKIE_SALT = "accounts.pin.unlock"

MODE_HTTP = "http"
MODE_INTERNAL = "internal"

MAX_ATTEMPTS = 5
PIN_LENGTH = 4

# Request attribute set by PinLockMiddleware before any view runs.
HTTP_MARKER = "_pin_through_middleware"
# Request attribute: nonce to write into the cookie on this response.
ISSUE_ATTR = "_pin_issue_cookie"


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------

def security_for(company):
    """The company's PIN lock settings, created with the defaults if missing."""
    security, _created = CompanySecurity.objects.get_or_create(company=company)
    return security


def lock_settings_for(request):
    """CompanySecurity when PIN lock applies to this request's user, else None."""
    if not getattr(settings, "PIN_LOCK_ENABLED", True):
        return None
    user = getattr(request, "user", None)
    company = getattr(request, "company", None)
    if user is None or not user.is_authenticated or company is None:
        return None
    security = security_for(company)
    return security if security.pin_lock_enabled else None


# --------------------------------------------------------------------------
# The PIN itself
# --------------------------------------------------------------------------

def pin_of(user):
    return UserPin.objects.filter(user=user).first()


def has_pin(user):
    return UserPin.objects.filter(user=user).exists()


def set_pin(user, raw_pin):
    UserPin.objects.update_or_create(
        user=user, defaults={"pin_hash": make_password(raw_pin), "failed_attempts": 0}
    )


def reset_pin(user):
    """Owner reset: the user must choose a new PIN after their next password login."""
    UserPin.objects.filter(user=user).delete()


def verify_pin(user, raw_pin):
    """
    Check a PIN and keep count of wrong guesses.

    Returns (ok, attempts_left). attempts_left == 0 means the limit was hit:
    the counter is reset and the caller must make the user log in with the
    password again.
    """
    record = pin_of(user)
    if record is None:
        return False, 0
    if raw_pin and check_password(raw_pin, record.pin_hash):
        if record.failed_attempts:
            record.failed_attempts = 0
            record.save(update_fields=["failed_attempts", "updated_at"])
        return True, MAX_ATTEMPTS

    record.failed_attempts += 1
    left = MAX_ATTEMPTS - record.failed_attempts
    if left <= 0:
        record.failed_attempts = 0
        left = 0
    record.save(update_fields=["failed_attempts", "updated_at"])
    return False, left


# --------------------------------------------------------------------------
# Session unlock state
# --------------------------------------------------------------------------

def _state(request):
    session = getattr(request, "session", None)
    if session is None:
        return None
    return session.get(SESSION_KEY)


def _save_state(request, state):
    request.session[SESSION_KEY] = state


def start_session(request):
    """Called on every login (user_logged_in signal)."""
    if getattr(request, "session", None) is None:
        return
    if getattr(request, HTTP_MARKER, False):
        mark_unlocked(request, mode=MODE_HTTP)
    else:
        _save_state(request, {"mode": MODE_INTERNAL, "nonce": None, "seen": time.time()})


def mark_unlocked(request, mode=MODE_HTTP):
    """A password login or a correct PIN: new nonce, cookie written on the response."""
    nonce = secrets.token_urlsafe(24)
    _save_state(request, {"mode": mode, "nonce": nonce, "seen": time.time()})
    setattr(request, ISSUE_ATTR, nonce)


def lock(request):
    """Lock now / browser reopened / idle: forget the nonce so no cookie matches."""
    _save_state(request, {"mode": MODE_HTTP, "nonce": None, "seen": time.time()})
    setattr(request, ISSUE_ATTR, None)


def touch(request):
    state = _state(request)
    if state:
        state = dict(state, seen=time.time())
        _save_state(request, state)


def has_state(request):
    return _state(request) is not None


def is_internal(request):
    state = _state(request)
    return bool(state) and state.get("mode") == MODE_INTERNAL


def is_unlocked(request, security=None):
    """True when this browser session may be used without asking for the PIN."""
    state = _state(request)
    if not state:
        return False
    if state.get("mode") == MODE_INTERNAL:
        return True

    nonce = state.get("nonce")
    if not nonce:
        return False

    # Unlocked on this very request (login just happened, cookie not sent yet).
    if getattr(request, ISSUE_ATTR, None) == nonce:
        return True

    cookie = request.get_signed_cookie(COOKIE_NAME, default=None, salt=COOKIE_SALT)
    if cookie != nonce:
        return False

    if security is not None and security.idle_lock_minutes:
        seen = state.get("seen") or 0
        if time.time() - seen > security.idle_lock_minutes * 60:
            return False
    return True


def sync_cookie(request, response):
    """Write or remove the unlock cookie on the way out."""
    if not hasattr(request, ISSUE_ATTR):
        user = getattr(request, "user", None)
        if COOKIE_NAME in request.COOKIES and (user is None or not user.is_authenticated):
            response.delete_cookie(COOKIE_NAME, samesite="Lax")
        return response

    nonce = getattr(request, ISSUE_ATTR)
    if nonce:
        # No max_age / expires: a browser-session cookie, gone when the browser closes.
        response.set_signed_cookie(
            COOKIE_NAME,
            nonce,
            salt=COOKIE_SALT,
            httponly=True,
            secure=getattr(settings, "SESSION_COOKIE_SECURE", False),
            samesite="Lax",
        )
    elif COOKIE_NAME in request.COOKIES:
        response.delete_cookie(COOKIE_NAME, samesite="Lax")
    return response
