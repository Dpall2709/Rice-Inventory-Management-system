"""
Production API (mounted in api/urls.py):

    GET  production/recipes/            GET production/recipes/<id>/
    GET  production/batches/?status=&type=&from=&to=
    GET  production/batches/<id>/
    POST production/batches/            a draft with inputs / outputs / expenses (any role)
    POST production/batches/<id>/complete/   {allow_over_output?}   (manager / owner)
    POST production/batches/<id>/cancel/     {reason?}               (manager / owner)
"""

from django.db import transaction
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from api.permissions import DEFAULT, WRITE_ROLES
from core.services.periods import parse_date
from production.models import ProductionBatch, ProductionRecipe
from production.serializers import BatchSerializer, RecipeSerializer
from production.services import engine


class RecipeViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = DEFAULT
    serializer_class = RecipeSerializer

    def get_queryset(self):
        return (ProductionRecipe.objects.for_company(self.request.company)
                .prefetch_related("inputs__product", "outputs__product", "expenses").order_by("name"))


class BatchViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                   viewsets.GenericViewSet):
    permission_classes = DEFAULT
    serializer_class = BatchSerializer

    def get_queryset(self):
        queryset = (ProductionBatch.objects.for_company(self.request.company)
                    .prefetch_related("inputs__product", "outputs__product", "expenses"))
        params = self.request.query_params
        if params.get("status"):
            queryset = queryset.filter(status=params["status"])
        if params.get("type"):
            queryset = queryset.filter(batch_type=params["type"])
        if parse_date(params.get("from")):
            queryset = queryset.filter(date__gte=parse_date(params["from"]))
        if parse_date(params.get("to")):
            queryset = queryset.filter(date__lte=parse_date(params["to"]))
        return queryset

    def perform_create(self, serializer):
        with transaction.atomic():
            serializer.save()

    def _require_manager(self, request):
        if not (request.user.is_superuser or getattr(request.user_profile, "role", None) in WRITE_ROLES):
            raise PermissionDenied("You do not have permission for this action. Ask the account owner.")

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        self._require_manager(request)
        batch = self.get_object()
        allow = request.data.get("allow_over_output")
        try:
            batch = engine.complete_batch(batch, request.user, allow_over_output=allow if allow is not None else None)
        except engine.ProductionError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(BatchSerializer(batch, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        self._require_manager(request)
        batch = self.get_object()
        try:
            batch = engine.cancel_batch(batch, request.user, request.data.get("reason", ""))
        except engine.ProductionError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(BatchSerializer(batch, context={"request": request}).data)
