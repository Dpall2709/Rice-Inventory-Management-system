"""
GET /search/suggest/?kind=<customer|supplier|broker|product|sale|purchase|all>&q=<text>

JSON suggestions for the live-search boxes (core/static/core/live_search.js).
Company-scoped; partial, case-insensitive match; starts-with matches first.
"""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.services.search import KINDS, clean_query, kind_labels, suggest
from core.tenancy import company_of


@login_required
@require_GET
def search_suggest(request):
    kind = request.GET.get("kind", "all")
    if kind not in KINDS and kind != "all":
        return JsonResponse({"error": "unknown kind", "results": []}, status=400)

    q = clean_query(request.GET.get("q", ""))
    try:
        limit = max(1, min(int(request.GET.get("limit", 10)), 25))
    except ValueError:
        limit = 10

    results = suggest(company_of(request), kind, q, limit=limit)
    response = JsonResponse({
        "q": q,
        "kind": kind,
        "groups": kind_labels(),
        "results": results,
    })
    response["Cache-Control"] = "private, no-store"
    return response
