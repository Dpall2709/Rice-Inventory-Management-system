"""API serializers for production (used by api/urls.py through production/api.py)."""

from rest_framework import serializers

from core.models import Product, PurchaseItem, Unit, Warehouse
from production.models import (
    BatchExpense, BatchInput, BatchOutput, ProductionBatch, ProductionRecipe, RecipeExpense, RecipeInput,
    RecipeOutput,
)


def _company(serializer):
    return serializer.context["request"].company


class CompanyPK(serializers.PrimaryKeyRelatedField):
    """A foreign key limited to the caller's company."""

    def get_queryset(self):
        model = self.queryset.model
        path = getattr(model, "company_path", "company")
        return model.objects.filter(**{path: self.context["request"].company})


class RecipeInputSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = RecipeInput
        fields = ["product", "product_name", "quantity", "unit", "pack_size"]


class RecipeOutputSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = RecipeOutput
        fields = ["product", "product_name", "role", "yield_percent", "quantity", "unit", "pack_size",
                  "market_value", "fixed_percent"]


class RecipeExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecipeExpense
        fields = ["head", "amount", "note"]


class RecipeSerializer(serializers.ModelSerializer):
    inputs = RecipeInputSerializer(many=True, read_only=True)
    outputs = RecipeOutputSerializer(many=True, read_only=True)
    expenses = RecipeExpenseSerializer(many=True, read_only=True)

    class Meta:
        model = ProductionRecipe
        fields = ["id", "name", "batch_type", "description", "batch_size", "batch_unit", "allocation_method",
                  "is_active", "inputs", "outputs", "expenses"]


class BatchInputSerializer(serializers.ModelSerializer):
    product = CompanyPK(queryset=Product.objects.all())
    unit = CompanyPK(queryset=Unit.objects.all(), required=False, allow_null=True)
    lot = CompanyPK(queryset=PurchaseItem.objects.all(), required=False, allow_null=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = BatchInput
        fields = ["product", "product_name", "quantity", "unit", "pack_size", "lot", "rate_qty", "cost_amount"]
        read_only_fields = ["rate_qty", "cost_amount"]

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("Must be more than zero.")
        return value


class BatchOutputSerializer(serializers.ModelSerializer):
    product = CompanyPK(queryset=Product.objects.all())
    unit = CompanyPK(queryset=Unit.objects.all(), required=False, allow_null=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = BatchOutput
        fields = ["product", "product_name", "role", "quantity", "unit", "pack_size", "market_value",
                  "fixed_percent", "rate_qty", "packs", "allocated_cost", "cost_per_unit", "lot"]
        read_only_fields = ["rate_qty", "packs", "allocated_cost", "cost_per_unit", "lot"]

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("Must be more than zero.")
        return value


class BatchExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = BatchExpense
        fields = ["head", "amount", "note"]

    def validate_amount(self, value):
        if value < 0:
            raise serializers.ValidationError("Cannot be negative.")
        return value


class BatchSerializer(serializers.ModelSerializer):
    inputs = BatchInputSerializer(many=True)
    outputs = BatchOutputSerializer(many=True)
    expenses = BatchExpenseSerializer(many=True, required=False)
    recipe = CompanyPK(queryset=ProductionRecipe.objects.all(), required=False, allow_null=True)
    warehouse = CompanyPK(queryset=Warehouse.objects.all(), required=False, allow_null=True)
    wastage_unit = CompanyPK(queryset=Unit.objects.all(), required=False, allow_null=True)
    yield_percent = serializers.SerializerMethodField()
    loss_percent = serializers.SerializerMethodField()

    class Meta:
        model = ProductionBatch
        fields = ["id", "batch_no", "batch_type", "date", "recipe", "status", "warehouse", "allocation_method",
                  "allow_over_output", "wastage_qty", "wastage_unit", "wastage_note", "notes",
                  "material_cost", "expense_total", "total_cost", "input_qty", "output_qty", "loss_qty",
                  "yield_percent", "loss_percent", "inputs", "outputs", "expenses", "created_at", "completed_at"]
        read_only_fields = ["batch_no", "status", "material_cost", "expense_total", "total_cost", "input_qty",
                            "output_qty", "loss_qty", "created_at", "completed_at"]

    def get_yield_percent(self, batch):
        value = batch.yield_percent
        return None if value is None else str(value.quantize(type(value)("0.01")))

    def get_loss_percent(self, batch):
        value = batch.loss_percent
        return None if value is None else str(value.quantize(type(value)("0.01")))

    def validate(self, data):
        if not data.get("inputs"):
            raise serializers.ValidationError({"inputs": "Add at least one input."})
        if not data.get("outputs"):
            raise serializers.ValidationError({"outputs": "Add at least one output."})
        return data

    def create(self, data):
        from production.services.engine import log, next_batch_no

        inputs = data.pop("inputs")
        outputs = data.pop("outputs")
        expenses = data.pop("expenses", [])
        request = self.context["request"]
        batch = ProductionBatch.objects.create(
            company=request.company, batch_no=next_batch_no(request.company, data["date"]),
            created_by=request.user, **data,
        )
        for row in inputs:
            BatchInput.objects.create(batch=batch, **row)
        for row in outputs:
            BatchOutput.objects.create(batch=batch, **row)
        for row in expenses:
            BatchExpense.objects.create(batch=batch, **row)
        log(batch, request.user, "created", to_status=batch.status, details="via API")
        return batch
