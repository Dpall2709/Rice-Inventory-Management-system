"""Every login starts a fresh PIN lock state (a password login = unlocked)."""

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from . import pin


@receiver(user_logged_in, dispatch_uid="accounts.pin.start_session")
def start_pin_session(sender, request, user, **kwargs):
    if request is not None:
        pin.start_session(request)
