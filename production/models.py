"""
Production / manufacturing.

A production batch turns stock into other stock:

    inputs     raw material and packaging, taken out of stock lots FIFO
               (core.StockConsumption rows, like SaleLot for a sale)
  + expenses   labour, electricity, machine, processing, packaging, transport...
  = total production cost
  -> outputs   finished goods and by-products, each a NEW stock lot that the
               existing sales module sells from, carrying its share of the cost

Output lots are PurchaseItems of one internal Purchase per batch
(Purchase.source = "production", supplier = the hidden "Own production"
Mill). The default managers of Purchase and Mill leave those out, so a batch
never shows up as a supplier purchase, a payable or in a supplier ledger.
See notes/PRODUCTION.md for the design and its invariants.

Nothing here is specific to one trade: a rice mill (paddy -> rice, broken,
bran, husk), a flour mill, an oil mill or a furniture workshop all use the
same models. A *packing* batch is the same engine with bulk stock and
packaging material in, packed stock out (1,000 kg rice -> 20 x 50 kg bags).
"""

from django.contrib.auth.models import User
from django.db import models
from django.utils.translation import gettext_lazy as _

from core.models import Company, Product, Purchase, PurchaseItem, Unit, Warehouse
from core.tenancy import TenantManager

PROCESS = "process"
PACKING = "packing"
BATCH_TYPES = [
    (PROCESS, _("Production / processing")),
    (PACKING, _("Packing")),
]

PHYSICAL = "physical"
SALES_VALUE = "sales_value"
NRV = "nrv"
FIXED = "fixed"
ALLOCATION_METHODS = [
    (PHYSICAL, _("Physical quantity (by weight / volume)")),
    (SALES_VALUE, _("Relative sales value")),
    (NRV, _("By-products at net realisable value, rest to main products")),
    (FIXED, _("Fixed percentages")),
]

MAIN = "main"
BY = "by"
OUTPUT_ROLES = [
    (MAIN, _("Main product")),
    (BY, _("By-product")),
]

EXPENSE_HEADS = [
    ("labour", _("Labour")),
    ("electricity", _("Electricity / power")),
    ("machine", _("Machine / maintenance")),
    ("processing", _("Processing charges")),
    ("packaging", _("Packaging / packing")),
    ("transport", _("Transport")),
    ("other", _("Other")),
]


class ProductionRecipe(models.Model):
    """
    The standard way to make something: what goes in for one batch of
    `batch_size` (in `batch_unit`), what should come out and the usual costs.

    Example: "Paddy milling" per 1,000 kg paddy -> rice 67%, broken 10%,
    bran 8%, husk 13% (2% loss), labour 400, electricity 300.
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="production_recipes")
    name = models.CharField(max_length=120)
    batch_type = models.CharField(max_length=10, choices=BATCH_TYPES, default=PROCESS)
    description = models.TextField(blank=True)
    batch_size = models.DecimalField(
        max_digits=14, decimal_places=3, default=1000,
        help_text=_("Input quantities and expenses below are for a batch of this size."),
    )
    batch_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    allocation_method = models.CharField(max_length=12, choices=ALLOCATION_METHODS, default=PHYSICAL)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TenantManager()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_recipe_name_per_company"),
        ]

    def __str__(self):
        return self.name


class RecipeInput(models.Model):
    company_path = "recipe__company"

    recipe = models.ForeignKey(ProductionRecipe, on_delete=models.CASCADE, related_name="inputs")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    pack_size = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)

    objects = TenantManager()

    class Meta:
        ordering = ["id"]


class RecipeOutput(models.Model):
    company_path = "recipe__company"

    recipe = models.ForeignKey(ProductionRecipe, on_delete=models.CASCADE, related_name="outputs")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    role = models.CharField(max_length=4, choices=OUTPUT_ROLES, default=MAIN)
    # Expected output: a yield % of the input, or a fixed quantity per batch.
    yield_percent = models.DecimalField(max_digits=7, decimal_places=3, null=True, blank=True)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    pack_size = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    # For cost allocation: market value (or NRV for by-products) per rate unit,
    # and a fixed share of the cost.
    market_value = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    fixed_percent = models.DecimalField(max_digits=7, decimal_places=3, null=True, blank=True)

    objects = TenantManager()

    class Meta:
        ordering = ["id"]


class RecipeExpense(models.Model):
    company_path = "recipe__company"

    recipe = models.ForeignKey(ProductionRecipe, on_delete=models.CASCADE, related_name="expenses")
    head = models.CharField(max_length=20, choices=EXPENSE_HEADS, default="labour")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=120, blank=True)

    objects = TenantManager()

    class Meta:
        ordering = ["id"]


class ProductionBatch(models.Model):
    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    STATUSES = [
        (DRAFT, _("Draft")),
        (IN_PROGRESS, _("In progress")),
        (COMPLETED, _("Completed")),
        (CANCELLED, _("Cancelled")),
    ]
    EDITABLE = (DRAFT, IN_PROGRESS)

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="production_batches")
    batch_no = models.CharField(max_length=30)
    batch_type = models.CharField(max_length=10, choices=BATCH_TYPES, default=PROCESS)
    date = models.DateField()
    recipe = models.ForeignKey(ProductionRecipe, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="batches")
    status = models.CharField(max_length=12, choices=STATUSES, default=DRAFT, db_index=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    allocation_method = models.CharField(max_length=12, choices=ALLOCATION_METHODS, default=PHYSICAL)
    # Outputs + wastage may not exceed the input (same unit category) unless allowed.
    allow_over_output = models.BooleanField(default=False)

    # Wastage recorded on purpose (dust, stones, spillage); the rest of the
    # loss is the computed processing loss.
    wastage_qty = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    wastage_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    wastage_note = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)

    # The internal "production" purchase holding the output lots.
    output_purchase = models.OneToOneField(
        Purchase, on_delete=models.SET_NULL, null=True, blank=True, related_name="production_batch",
    )

    # Snapshot written when the batch is completed.
    material_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    expense_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    balance_unit = models.ForeignKey(Unit, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    input_qty = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True)
    output_qty = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True)
    loss_qty = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True)

    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=200, blank=True)

    objects = TenantManager()

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name_plural = "production batches"
        constraints = [
            models.UniqueConstraint(fields=["company", "batch_no"], name="unique_batch_no_per_company"),
        ]

    def __str__(self):
        return self.batch_no

    @property
    def is_editable(self):
        return self.status in self.EDITABLE

    @property
    def yield_percent(self):
        if self.input_qty and self.output_qty is not None:
            return self.output_qty / self.input_qty * 100
        return None

    @property
    def loss_percent(self):
        if self.input_qty and self.loss_qty is not None:
            return self.loss_qty / self.input_qty * 100
        return None


class BatchInput(models.Model):
    company_path = "batch__company"

    batch = models.ForeignKey(ProductionBatch, on_delete=models.CASCADE, related_name="inputs")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    # Empty = the product's rate unit (kg for rice priced per kg).
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    # Only lots of this pack size (and the pack size of "bags" typed as the unit).
    pack_size = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    # A chosen lot; empty = oldest stock first (FIFO).
    lot = models.ForeignKey(PurchaseItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    # Filled in on completion.
    rate_qty = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    cost_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    objects = TenantManager()

    class Meta:
        ordering = ["id"]


class BatchExpense(models.Model):
    company_path = "batch__company"

    batch = models.ForeignKey(ProductionBatch, on_delete=models.CASCADE, related_name="expenses")
    head = models.CharField(max_length=20, choices=EXPENSE_HEADS, default="labour")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=120, blank=True)

    objects = TenantManager()

    class Meta:
        ordering = ["id"]


class BatchOutput(models.Model):
    company_path = "batch__company"

    batch = models.ForeignKey(ProductionBatch, on_delete=models.CASCADE, related_name="outputs")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    role = models.CharField(max_length=4, choices=OUTPUT_ROLES, default=MAIN)
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    # Rate units in one pack of the output lot; empty = the product's default.
    pack_size = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    market_value = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    fixed_percent = models.DecimalField(max_digits=7, decimal_places=3, null=True, blank=True)

    # Filled in on completion.
    rate_qty = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    packs = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    allocated_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cost_per_unit = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    lot = models.OneToOneField(PurchaseItem, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="production_output")

    objects = TenantManager()

    class Meta:
        ordering = ["id"]


class BatchEvent(models.Model):
    """Audit trail: who did what to a batch, and when."""

    company_path = "batch__company"

    batch = models.ForeignKey(ProductionBatch, on_delete=models.CASCADE, related_name="events")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    at = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=20)
    from_status = models.CharField(max_length=12, blank=True)
    to_status = models.CharField(max_length=12, blank=True)
    details = models.TextField(blank=True)

    objects = TenantManager()

    class Meta:
        ordering = ["at", "id"]

    def __str__(self):
        return f"{self.batch.batch_no}: {self.action}"
