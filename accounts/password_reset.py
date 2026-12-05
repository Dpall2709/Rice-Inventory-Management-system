"""
Forgot password with an emailed 6-digit code.

    1. request_code(email, ip)      email -> code sent (if an account has it)
    2. verify_code(email, code, ip) -> ok + the logins it may reset
    3. set_new_password(user, form)  Django's SetPasswordForm, so the
                                     configured password validators and
                                     hashing are used

Security
  * The code comes from `secrets`; only a keyed HMAC of it is stored
    (accounts.services._hash_code). It expires after 5 minutes
    (ACCOUNTS_RESET_OTP_TTL_MINUTES), is single-use, and asking for a new
    one closes every older code for that email.
  * 5 wrong tries kill the code (ACCOUNTS_OTP_MAX_ATTEMPTS). Sending is
    limited per email (60 s cooldown, 5 an hour) and per IP; checking is
    limited per IP too.
  * Unknown emails behave exactly like known ones on screen - same message,
    same cooldown, same "wrong code" answers - so the page never reveals
    whether an email has an account.
  * The code row is locked (select_for_update) while it is checked, so two
    tabs or two people cannot both use one code.
  * Verifying gives a short-lived grant (10 minutes) in the server-side
    session for exactly the logins of that email. The new password is set
    only for one of those, then every open code is closed and the grant
    removed. Changing the password also signs out other sessions (Django
    ties sessions to the password hash).
"""

import hmac
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import EmailOTP
from .services import OTP_MAX_ATTEMPTS, OTP_MAX_SENDS_PER_HOUR, OTP_RESEND_SECONDS, OTPRateLimited, _hash_code


def _setting(name, default):
    return getattr(settings, name, default)


RESET_OTP_TTL = timedelta(minutes=_setting("ACCOUNTS_RESET_OTP_TTL_MINUTES", 5))
GRANT_TTL = timedelta(minutes=_setting("ACCOUNTS_RESET_GRANT_MINUTES", 10))
IP_SENDS_PER_HOUR = _setting("ACCOUNTS_RESET_IP_SENDS_PER_HOUR", 20)
IP_CHECKS_PER_15_MIN = _setting("ACCOUNTS_RESET_IP_CHECKS_PER_15_MIN", 30)

PURPOSE = EmailOTP.PASSWORD_RESET

OK = "ok"
WRONG = "wrong"
DEAD = "dead"          # too many wrong tries: ask for a new code
EXPIRED = "expired"
MISSING = "missing"    # no live code
THROTTLED = "throttled"


def normalize_email(email):
    return (email or "").strip().lower()


def users_for_email(email):
    """Active logins registered with this email (usually one)."""
    email = normalize_email(email)
    if not email:
        return []
    return list(
        get_user_model().objects.filter(email__iexact=email, is_active=True).order_by("id")
    )


# ---------------------------------------------------------------- throttling

def _bump(key, window_seconds):
    cache.add(key, 0, window_seconds)
    try:
        return cache.incr(key)
    except ValueError:            # expired between add and incr
        cache.set(key, 1, window_seconds)
        return 1


def _ghost_key(email):
    return f"pwreset:ghost:{email}"


def resend_wait_seconds(email):
    """
    Seconds before another code may be asked for this email (0 = now).
    Known and unknown emails get the same cooldown.
    """
    email = normalize_email(email)
    now = timezone.now()
    codes = EmailOTP.objects.filter(email__iexact=email, purpose=PURPOSE)

    sent_at = list(codes.filter(created_at__gt=now - timedelta(hours=1))
                   .order_by("created_at").values_list("created_at", flat=True))
    sent_at += [t for t in cache.get(_ghost_key(email), []) if t > now - timedelta(hours=1)]
    sent_at.sort()

    wait = 0
    if sent_at:
        wait = int((sent_at[-1] + timedelta(seconds=OTP_RESEND_SECONDS) - now).total_seconds()) + 1
    if len(sent_at) >= OTP_MAX_SENDS_PER_HOUR:
        oldest = sent_at[-OTP_MAX_SENDS_PER_HOUR]
        wait = max(wait, int((oldest + timedelta(hours=1) - now).total_seconds()) + 1)
    return max(wait, 0)


def _rate_limit_message(wait, hourly):
    if hourly:
        return _("Too many codes requested. Try again in %(minutes)d minutes.") % {
            "minutes": max(1, (wait + 59) // 60)}
    return _("Please wait %(seconds)d seconds before asking for a new code.") % {"seconds": wait}


# ---------------------------------------------------------------- 1. send

def request_code(email, ip=""):
    """
    Send a reset code when an active login has this email. Returns the plain
    code (None for unknown emails) - callers must never show it.

    Raises OTPRateLimited for the cooldown / hourly cap / per-IP cap.
    """
    email = normalize_email(email)

    if _bump(f"pwreset:ip-send:{ip}", 3600) > IP_SENDS_PER_HOUR:
        raise OTPRateLimited(_rate_limit_message(3600, True), 3600)

    wait = resend_wait_seconds(email)
    if wait:
        now = timezone.now()
        recent = EmailOTP.objects.filter(email__iexact=email, purpose=PURPOSE,
                                         created_at__gt=now - timedelta(hours=1)).count()
        recent += len(cache.get(_ghost_key(email), []))
        raise OTPRateLimited(_rate_limit_message(wait, recent >= OTP_MAX_SENDS_PER_HOUR), wait)

    users = users_for_email(email)
    now = timezone.now()
    if not users:
        # Nobody to email - remember the "send" so the cooldown matches.
        ghosts = [t for t in cache.get(_ghost_key(email), []) if t > now - timedelta(hours=1)]
        cache.set(_ghost_key(email), ghosts + [now], 3600)
        return None

    code = f"{secrets.randbelow(1_000_000):06d}"
    with transaction.atomic():
        # A new request replaces every older code for this email.
        EmailOTP.objects.select_for_update().filter(
            email__iexact=email, purpose=PURPOSE, closed_at__isnull=True
        ).update(closed_at=now)
        EmailOTP.objects.create(
            email=email,
            purpose=PURPOSE,
            user=users[0] if len(users) == 1 else None,
            code_hash=_hash_code(email, code),
            created_at=now,
            expires_at=now + RESET_OTP_TTL,
        )

    app = _setting("APP_NAME", "Lekha Management System")
    minutes = int(RESET_OTP_TTL.total_seconds() // 60)
    subject = _("%(app)s – Password Reset Verification Code") % {"app": app}
    body = _(
        "Hello %(name)s,\n\n"
        "We received a request to reset your %(app)s account password.\n\n"
        "Your verification code is: %(code)s\n\n"
        "This code is valid for %(minutes)d minutes and can be used only once.\n\n"
        "If you did not request this password reset, please ignore this email - "
        "your password stays the same.\n\n"
        "Regards,\n%(app)s Team"
    ) % {
        "name": (users[0].get_full_name() or users[0].username) if len(users) == 1 else _("there"),
        "app": app, "code": code, "minutes": minutes,
    }
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)
    return code


# ---------------------------------------------------------------- 2. verify

def _ghost_attempts_key(email):
    return f"pwreset:ghost-tries:{email}"


def verify_code(email, code, ip=""):
    """
    Check a code. Returns (outcome, attempts_left, user_ids). user_ids are
    the logins this email may now reset (only with OK).
    """
    email = normalize_email(email)
    code = re.sub(r"\D", "", code or "")

    if _bump(f"pwreset:ip-check:{ip}", 15 * 60) > IP_CHECKS_PER_15_MIN:
        return THROTTLED, 0, []

    users = users_for_email(email)
    if not users:
        # Same answers as a real code: wrong, then dead after 5 tries.
        tries = _bump(_ghost_attempts_key(email), int(RESET_OTP_TTL.total_seconds()))
        if tries >= OTP_MAX_ATTEMPTS:
            return DEAD, 0, []
        return WRONG, OTP_MAX_ATTEMPTS - tries, []

    with transaction.atomic():
        otp = (
            EmailOTP.objects.select_for_update()
            .filter(email__iexact=email, purpose=PURPOSE)
            .order_by("-created_at", "-id")
            .first()
        )
        if otp is None:
            return MISSING, 0, []
        if otp.closed_at is not None:
            if otp.attempts >= OTP_MAX_ATTEMPTS:
                return DEAD, 0, []
            return MISSING, 0, []

        now = timezone.now()
        if now >= otp.expires_at:
            otp.closed_at = now
            otp.save(update_fields=["closed_at"])
            return EXPIRED, 0, []

        if len(code) == 6 and hmac.compare_digest(otp.code_hash, _hash_code(email, code)):
            otp.closed_at = now            # single use
            otp.save(update_fields=["closed_at"])
            allowed = [otp.user_id] if otp.user_id else [u.id for u in users]
            return OK, OTP_MAX_ATTEMPTS - otp.attempts, allowed

        otp.attempts += 1
        if otp.attempts >= OTP_MAX_ATTEMPTS:
            otp.closed_at = now
            otp.save(update_fields=["attempts", "closed_at"])
            return DEAD, 0, []
        otp.save(update_fields=["attempts"])
        return WRONG, OTP_MAX_ATTEMPTS - otp.attempts, []


# ---------------------------------------------------------------- 3. grant + reset

SESSION_EMAIL = "pwreset_email"
SESSION_GRANT = "pwreset_grant"


def give_grant(session, email, user_ids):
    session[SESSION_GRANT] = {
        "email": normalize_email(email),
        "users": [int(u) for u in user_ids],
        "until": (timezone.now() + GRANT_TTL).timestamp(),
    }


def grant_users(session):
    """The logins the session may set a password for (empty when none / expired)."""
    grant = session.get(SESSION_GRANT)
    if not grant or timezone.now().timestamp() > float(grant.get("until", 0)):
        session.pop(SESSION_GRANT, None)
        return []
    ids = grant.get("users") or []
    # Re-check: still active and still this email.
    return list(
        get_user_model().objects.filter(
            id__in=ids, is_active=True, email__iexact=grant.get("email", "")
        ).order_by("id")
    )


def finish_reset(session, user, email):
    """After the new password is saved: close codes, drop the grant, notify."""
    EmailOTP.objects.filter(
        email__iexact=normalize_email(email), purpose=PURPOSE, closed_at__isnull=True
    ).update(closed_at=timezone.now())
    session.pop(SESSION_GRANT, None)
    session.pop(SESSION_EMAIL, None)

    from accounts.services import clear_login_failures

    clear_login_failures(user.username)
    clear_login_failures(user.email or "")

    app = _setting("APP_NAME", "Lekha Management System")
    try:
        send_mail(
            _("%(app)s – Your password was changed") % {"app": app},
            _(
                "Hello %(name)s,\n\n"
                "The password of your %(app)s login \"%(username)s\" was just changed.\n\n"
                "If this was not you, reset your password again right away and tell your account owner.\n\n"
                "Regards,\n%(app)s Team"
            ) % {"name": user.get_full_name() or user.username, "app": app, "username": user.username},
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=True,
        )
    except Exception:  # noqa: BLE001 - the reset itself already succeeded
        pass
