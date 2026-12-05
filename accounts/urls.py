from django.urls import path

from . import password_views, pin_views, views

app_name = "accounts"

urlpatterns = [
    path("signup/", views.signup, name="signup"),
    path("signup/verify/", views.signup_verify, name="verify"),
    path("signup/resend/", views.signup_resend, name="resend"),
    path("signup/edit/", views.signup_edit, name="signup_edit"),
    path("check/", views.check_availability, name="check"),
    path("login/", views.login_view, name="login"),
    path("business/", views.business_profile, name="business_profile"),

    # Forgot password with an emailed code (step 1 is /password-reset/).
    path("password/verify/", password_views.verify, name="password_verify"),
    path("password/resend/", password_views.resend, name="password_resend"),
    path("password/new/", password_views.new_password, name="password_new"),
    path("password/done/", password_views.done, name="password_done"),
    path("password/change/", password_views.change_password, name="password_change"),

    # Security PIN lock
    path("pin/setup/", pin_views.pin_setup, name="pin_setup"),
    path("pin/unlock/", pin_views.pin_unlock, name="pin_unlock"),
    path("pin/change/", pin_views.pin_change, name="pin_change"),
    path("pin/lock/", pin_views.pin_lock_now, name="pin_lock"),
    path("pin/forgot/", pin_views.pin_forgot, name="pin_forgot"),
    path("pin/ping/", pin_views.pin_ping, name="pin_ping"),
    path("security/", pin_views.security_settings, name="security"),
]
