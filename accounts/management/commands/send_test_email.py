"""
Check that e-mail really leaves the server (OTP codes depend on it).

    python manage.py send_test_email you@example.com

Prints the backend and SMTP settings in use (never the password) and sends a
short message. A console backend means EMAIL_HOST is not set: mail is only
printed in the terminal and nobody receives OTP codes.
"""

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Send a test e-mail to check the SMTP settings."

    def add_arguments(self, parser):
        parser.add_argument("to", help="Address to send the test message to")

    def handle(self, *args, **options):
        backend = settings.EMAIL_BACKEND
        self.stdout.write(f"Backend : {backend}")
        if backend.endswith("console.EmailBackend"):
            self.stdout.write(self.style.WARNING(
                "EMAIL_HOST is not set - e-mails are printed here, not delivered. "
                "Set EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD and "
                "DEFAULT_FROM_EMAIL in the environment (.env) to send real e-mail."
            ))
        else:
            self.stdout.write(f"Host    : {settings.EMAIL_HOST}:{settings.EMAIL_PORT}")
            self.stdout.write(f"Security: {'SSL' if getattr(settings, 'EMAIL_USE_SSL', False) else 'STARTTLS' if settings.EMAIL_USE_TLS else 'none'}")
            self.stdout.write(f"User    : {settings.EMAIL_HOST_USER or '(none)'}")
            self.stdout.write(f"Password: {'set' if settings.EMAIL_HOST_PASSWORD else 'NOT SET'}")
        self.stdout.write(f"From    : {settings.DEFAULT_FROM_EMAIL}")

        app = getattr(settings, "APP_NAME", "Lekha Management System")
        try:
            send_mail(
                f"{app} – test e-mail",
                f"This is a test from {app}. If you can read it, password-reset codes will arrive too.",
                settings.DEFAULT_FROM_EMAIL,
                [options["to"]],
                fail_silently=False,
            )
        except Exception as exc:  # noqa: BLE001
            raise CommandError(f"Sending failed: {exc.__class__.__name__}: {exc}")
        self.stdout.write(self.style.SUCCESS(f"Sent to {options['to']}."))
