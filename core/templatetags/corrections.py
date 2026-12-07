"""
{% load corrections %}

    {% if request|can_correct %} ... edit / delete / cancel buttons ... {% endif %}

Owners and managers may correct payments and cancel invoices; staff may not
(the views check the same rule - this only hides the buttons).
"""

from django import template

from core.permissions import MANAGER, OWNER, role_of

register = template.Library()


@register.filter
def can_correct(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return False
    return bool(user.is_superuser or role_of(request) in (OWNER, MANAGER))


@register.filter
def lookup(mapping, key):
    """{{ audit.before|lookup:"amount" }}"""
    try:
        return mapping.get(key, "")
    except AttributeError:
        return ""
