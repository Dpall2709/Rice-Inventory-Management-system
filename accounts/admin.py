from django.contrib import admin

from .models import AccountSecurity, CompanySecurity, EmailOTP, PendingSignup, UserPin


@admin.register(PendingSignup)
class PendingSignupAdmin(admin.ModelAdmin):
    list_display = ("username", "email", "company_name", "created_at", "expires_at", "completed_at")
    search_fields = ("username", "email", "company_name", "mobile")
    exclude = ("password_hash", "token")


@admin.register(EmailOTP)
class EmailOTPAdmin(admin.ModelAdmin):
    list_display = ("email", "purpose", "created_at", "expires_at", "attempts", "closed_at")
    search_fields = ("email",)
    exclude = ("code_hash",)


@admin.register(AccountSecurity)
class AccountSecurityAdmin(admin.ModelAdmin):
    list_display = ("user", "email_verified", "email_verified_at")
    search_fields = ("user__username", "user__email")


@admin.register(UserPin)
class UserPinAdmin(admin.ModelAdmin):
    list_display = ("user", "failed_attempts", "set_at", "updated_at")
    search_fields = ("user__username",)
    exclude = ("pin_hash",)  # deleting the row is the reset


@admin.register(CompanySecurity)
class CompanySecurityAdmin(admin.ModelAdmin):
    list_display = ("company", "pin_lock_enabled", "idle_lock_minutes", "updated_at")
    list_filter = ("pin_lock_enabled",)
    search_fields = ("company__company_name",)
