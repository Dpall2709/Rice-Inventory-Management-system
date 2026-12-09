from decimal import Decimal, ROUND_HALF_UP

from django.db import models
from django.contrib.auth.models import User
from django.utils.translation import gettext_lazy as _

from .tenancy import DocumentManager, TenantManager



# Create your models here.


# Hamali (loading / unloading labour) is charged on one of these.
HAMALI_PER_QTY = "qty"          # per rate unit (kg, litre, piece...)
HAMALI_PER_PACK = "pack"        # per bag / packet / box handled
HAMALI_PER_QUINTAL = "quintal"  # per 100 rate units
HAMALI_PER_TON = "ton"          # per 1000 rate units
HAMALI_BASIS_CHOICES = [
    (HAMALI_PER_QTY, _("Per kg / unit")),
    (HAMALI_PER_PACK, _("Per bag / packet")),
    (HAMALI_PER_QUINTAL, _("Per quintal")),
    (HAMALI_PER_TON, _("Per ton")),
]
HAMALI_TIMES_CHOICES = [(1, _("Once")), (2, _("Twice"))]


class Company(models.Model):
    company_name = models.CharField(max_length=200)
    owner_name = models.CharField(max_length=200)

    email = models.EmailField(blank=True)
    mobile = models.CharField(max_length=20)

    # Company Details
    gst_number = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, default="India")
    pincode = models.CharField(max_length=10, blank=True)

    pan_number = models.CharField(max_length=20, blank=True)

    # Optional Logo
    logo = models.ImageField(
        upload_to="company_logo/",
        blank=True,
        null=True
    )

    # Printed above "Authorised Signatory" on the sales invoice. Each can be
    # switched off for printing, and per print from the sale page.
    signature_image = models.ImageField(upload_to="company_signature/", blank=True, null=True)
    stamp_image = models.ImageField(upload_to="company_stamp/", blank=True, null=True)
    show_signature_on_invoice = models.BooleanField(default=True)
    show_stamp_on_invoice = models.BooleanField(default=True)

    # ---------------------------------------------------------------
    # Invoice identity. These used to live as constants in settings.py,
    # which meant every tenant printed the same name on their bills.
    # ---------------------------------------------------------------
    invoice_prefix = models.CharField(
        max_length=10,
        default="SAL",
        help_text="Shown at the start of every sale invoice number, e.g. SAL-2026-27-0001",
    )

    bank_account_name = models.CharField(max_length=150, blank=True)
    bank_account_no = models.CharField(max_length=30, blank=True)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_ifsc = models.CharField(max_length=20, blank=True)
    bank_branch = models.CharField(max_length=100, blank=True)
    upi_id = models.CharField(max_length=100, blank=True)

    invoice_terms = models.TextField(
        blank=True,
        help_text="Terms and conditions printed at the bottom of the invoice.",
    )

    # Loading / hamali you pay per kg when a truck is loaded, e.g. 0.10.
    # Filled into each sale as weight x rate; can be changed per truck.
    default_loading_rate_per_kg = models.DecimalField(
        max_digits=8,
        decimal_places=3,
        default=0,
        help_text="Loading charge per kg, used to fill the loading charge on a sale.",
    )

    # Automatic hamali (loading / unloading labour). Each side has its own
    # rule: what it is charged on, the rate, and whether the goods are
    # handled once or twice (e.g. unloading + stacking). Every bill gets these
    # as defaults and can change them. See core/services/hamali.py.
    purchase_hamali_basis = models.CharField(max_length=10, choices=HAMALI_BASIS_CHOICES, default=HAMALI_PER_QTY)
    purchase_hamali_rate = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    purchase_hamali_times = models.PositiveSmallIntegerField(choices=HAMALI_TIMES_CHOICES, default=1)
    sale_hamali_basis = models.CharField(max_length=10, choices=HAMALI_BASIS_CHOICES, default=HAMALI_PER_QTY)
    sale_hamali_rate = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    sale_hamali_times = models.PositiveSmallIntegerField(choices=HAMALI_TIMES_CHOICES, default=1)
    # Ticked: sale hamali is billed to the buyer on the invoice by default.
    sale_hamali_billed = models.BooleanField(default=False)

    default_margin_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=8,
        help_text="Used to suggest a selling price from the landed cost.",
    )

    # What the business trades in. Only used to seed sensible units and
    # categories for a new company - nothing in the app is tied to it, so a
    # rice trader and a biscuit distributor run the same code.
    INDUSTRY_CHOICES = [
        ("general", _("General trading")),
        ("rice", _("Rice / grain trading")),
        ("agri", _("Agricultural commodities")),
        ("fmcg", _("FMCG distribution")),
        ("biscuit", _("Biscuit / confectionery distribution")),
        ("grocery", _("Grocery wholesale")),
        ("packaging", _("Packaging materials")),
        ("building", _("Building materials")),
    ]
    industry = models.CharField(max_length=20, choices=INDUSTRY_CHOICES, default="general")

    # The freight arrangement a new sale starts with (see Sale.FREIGHT_CHOICES).
    default_freight_mode = models.CharField(max_length=10, default="us")

    # Document numbers run per year: SAL-2026-27-0001, PUR-2026-27-0001. "fy" is the
    # Indian financial year (April-March, named by its starting year);
    # "calendar" restarts on 1 January.
    NUMBERING_FY = "fy"
    NUMBERING_CALENDAR = "calendar"
    NUMBERING_CHOICES = [
        (NUMBERING_FY, _("Financial year (April to March)")),
        (NUMBERING_CALENDAR, _("Calendar year (January to December)")),
    ]
    numbering_year = models.CharField(max_length=10, choices=NUMBERING_CHOICES, default=NUMBERING_FY)

    # Whether new invoices and bills start with the total rounded to whole
    # rupees. Each sale / purchase can still switch it on or off.
    default_round_off = models.BooleanField(default=True)

    # Subscription (kept in step with the billing app's Subscription row)
    subscription_start = models.DateField()
    subscription_end = models.DateField()

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Hamali switches: off = no automatic hamali on that side (the rule
    # fields are hidden and any labour / loading amount is typed by hand).
    purchase_hamali_enabled = models.BooleanField(default=True)
    sale_hamali_enabled = models.BooleanField(default=True)
    # Print the cash discount / brokerage the party cuts below the invoice
    # total ("Less: ...", "Net payable"). Off = the clean invoice. A broker
    # can override these; each sale keeps its own choice.
    show_cd_on_invoice = models.BooleanField(default=False)
    show_brokerage_on_invoice = models.BooleanField(default=False)

    def __str__(self):
        return self.company_name

class Customer(models.Model):
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="customers"
    )

    customer_name = models.CharField(max_length=150)

    mobile = models.CharField(
        max_length=20,
        blank=True
    )

    email = models.EmailField(
        blank=True
    )

    gst_number = models.CharField(
        max_length=20,
        blank=True
    )

    billing_address = models.TextField(
        blank=True
    )

    shipping_address = models.TextField(
            blank=True
        )

    city = models.CharField(
        max_length=100,
        blank=True
    )

    state = models.CharField(
        max_length=100,
        blank=True
    )

    country = models.CharField(
        max_length=100,
        default="India"
    )

    pincode = models.CharField(
        max_length=10,
        blank=True
    )

    opening_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    # Cash discount (CD) this party usually takes off the bill when paying,
    # e.g. 1.5%. Filled into each new sale, where it can be changed.
    default_cash_discount_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0
    )

    is_active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    objects = TenantManager()

    def __str__(self):
        return self.customer_name

    @property
    def whatsapp_number(self):
        """Digits only, with the country code, for a wa.me link."""
        digits = "".join(ch for ch in (self.mobile or "") if ch.isdigit())
        if len(digits) == 10:
            return "91" + digits
        return digits

    @property
    def full_billing_address(self):
        parts = [self.billing_address, self.city, self.state, self.pincode]
        return ", ".join(p.strip() for p in parts if p and p.strip())

    @property
    def full_shipping_address(self):
        if (self.shipping_address or "").strip():
            return self.shipping_address.strip()
        return self.full_billing_address

class UnitCategory(models.Model):
    """
    A family of units that can be converted into each other: Weight (kg,
    quintal, ton, gram), Volume (litre, ml), Count (piece, dozen), Length...

    Every unit in a "measure" category has a factor = how many base units one
    of it holds (quintal 100, ton 1000, gram 0.001 when the base is kg). The
    base unit has factor 1, and there is exactly one per category.

    A "pack" category (Bag, Box, Carton, Packet) holds containers: each has
    factor 1, and they do NOT convert into each other - what is inside a bag
    comes from the product's pack size (50 kg per bag), not from the unit.
    """

    MEASURE = "measure"
    PACK = "pack"
    KIND_CHOICES = [
        (MEASURE, _("Measure (units convert into each other)")),
        (PACK, _("Packs / containers (content comes from the product's pack size)")),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="unit_categories")
    name = models.CharField(max_length=40)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=MEASURE)
    # Kept in step with the units by core.services.units.sync_base_unit().
    base_unit = models.ForeignKey(
        "Unit", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    description = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)

    objects = TenantManager()

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "unit categories"
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_unit_category_per_company"),
        ]

    def __str__(self):
        return self.name

    @property
    def is_pack(self):
        return self.kind == self.PACK


class Unit(models.Model):
    """
    A unit the business counts or prices goods in: Bag, Box, Carton, Kg,
    Litre, or anything else the owner defines. Each company keeps its own list.

    `category` + `factor` make units convertible: 1 quintal = 100 kg because
    both are in Weight, kg has factor 1 and quintal 100. See
    core.services.units.convert().
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="units")
    name = models.CharField(max_length=40)
    symbol = models.CharField(max_length=12, help_text="Short form printed on bills, e.g. kg, pcs, ctn.")
    # Kg and litres can be split (12.345 kg); boxes and pieces usually cannot.
    allow_decimal = models.BooleanField(default=True)
    category = models.ForeignKey(
        UnitCategory, on_delete=models.PROTECT, null=True, blank=True, related_name="units",
    )
    # How many base units of the category one of this unit is (kg 1, quintal 100).
    factor = models.DecimalField(max_digits=18, decimal_places=6, default=1)
    is_active = models.BooleanField(default=True)

    objects = TenantManager()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_unit_name_per_company"),
        ]

    def __str__(self):
        return self.symbol or self.name

    @property
    def is_base(self):
        return bool(self.category_id) and self.category.base_unit_id == self.pk


class ProductCategory(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="product_categories")
    name = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)

    objects = TenantManager()

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "product categories"
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_category_name_per_company"),
        ]

    def __str__(self):
        return self.name


class Product(models.Model):
    """
    Anything the business buys and sells.

    Quantities are kept in two units, which is how goods really move:

        pack unit  - what you count: bags, boxes, cartons, pieces
        rate unit  - what the price is per: kg, litre, piece, box
        pack size  - rate units in one pack (50 kg per bag, 24 pcs per carton)

        line value = packs x pack size x rate

    When both units are the same (sold per box, priced per box) the pack size
    is simply 1.
    """

    TRADING = "trading"
    RAW = "raw"
    FINISHED = "finished"
    BYPRODUCT = "byproduct"
    PACKAGING = "packaging"
    KIND_CHOICES = [
        (TRADING, _("Trading goods")),
        (RAW, _("Raw material")),
        (FINISHED, _("Finished good")),
        (BYPRODUCT, _("By-product")),
        (PACKAGING, _("Packaging material")),
    ]

    company = models.ForeignKey(
    Company,
    on_delete=models.CASCADE,
    related_name="products"
    )
    name = models.CharField(max_length=100)
    sku = models.CharField(max_length=40, blank=True)
    category = models.ForeignKey(
        ProductCategory, on_delete=models.SET_NULL, null=True, blank=True, related_name="products"
    )
    unit = models.ForeignKey(
        Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
        help_text="What you count: bag, box, carton, piece...",
    )
    rate_unit = models.ForeignKey(
        Unit, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
        help_text="What the rate is per: kg, litre, piece...",
    )
    default_pack_size = models.DecimalField(
        max_digits=12, decimal_places=3, default=1,
        help_text="Rate units in one pack, e.g. 50 (kg per bag) or 24 (pieces per carton).",
    )
    hsn_code = models.CharField(max_length=20, blank=True)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    description = models.TextField(blank=True)
    # What the product is to the business. Trading goods are bought and sold
    # as they are; the others take part in production (see the production app).
    kind = models.CharField(max_length=12, choices=KIND_CHOICES, default=TRADING, db_index=True)
    is_active = models.BooleanField(default=True)

    objects = TenantManager()

    def __str__(self):
        return self.name

    @property
    def unit_label(self):
        """Short name of the pack unit, e.g. "bag" - "nos" (numbers) when none is set."""
        return str(self.unit) if self.unit_id else "nos"

    @property
    def rate_unit_label(self):
        return str(self.rate_unit) if self.rate_unit_id else self.unit_label

class SupplierManager(TenantManager):
    """Real suppliers only - the internal production supplier is left out."""

    def get_queryset(self):
        return super().get_queryset().filter(is_internal=False)


class SupplierPurchaseManager(DocumentManager):
    """Supplier bills only - production entries are left out (see Purchase.source)."""

    def get_queryset(self):
        return super().get_queryset().exclude(source="production")


class Warehouse(models.Model):
    """
    A godown / store where stock lots are kept. Every company has a default
    one ("Main"); a lot with no warehouse is in the default warehouse.
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="warehouses")
    name = models.CharField(max_length=80)
    code = models.CharField(max_length=20, blank=True)
    address = models.CharField(max_length=200, blank=True)
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    objects = TenantManager()

    class Meta:
        ordering = ["-is_default", "name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_warehouse_name_per_company"),
        ]

    def __str__(self):
        return self.name

    @classmethod
    def default_for(cls, company):
        """The company's default warehouse, created ("Main") when missing."""
        warehouse = cls.objects.filter(company=company, is_default=True).first()
        if warehouse is None:
            warehouse, _created = cls.objects.get_or_create(company=company, name="Main")
            warehouse.is_default = True
            warehouse.is_active = True
            warehouse.save(update_fields=["is_default", "is_active"])
        return warehouse


class Mill(models.Model):
    company = models.ForeignKey(
    Company,
    on_delete=models.CASCADE,
    related_name="mills"
    )
    mill_name = models.CharField(max_length=150)
    owner_name = models.CharField(max_length=100, blank=True)
    mobile = models.CharField(max_length=15)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    gst_number = models.CharField(max_length=20, blank=True)
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)

    # A mill is never deleted once it has purchases - it is deactivated, so the
    # purchase history and the stock that came from it stay intact. Inactive
    # mills disappear from the dropdowns but keep all their records.
    is_active = models.BooleanField(default=True)

    # The hidden "Own production" supplier that production output lots are
    # filed under (see Purchase.source). Never a real supplier: the default
    # manager leaves it out of every list, dropdown, ledger and report.
    is_internal = models.BooleanField(default=False, editable=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    objects = SupplierManager()
    # Every row, including the internal production supplier.
    all_objects = TenantManager()

    class Meta:
        ordering = ["mill_name"]
        base_manager_name = "all_objects"
        # "Mill" is the original rice-trade name; on screen it is a supplier.
        verbose_name = "supplier"

    def __str__(self):
        return self.mill_name

    @property
    def whatsapp_number(self):
        """Digits only, with the country code, for a wa.me link."""
        digits = "".join(ch for ch in (self.mobile or "") if ch.isdigit())
        if len(digits) == 10:
            return "91" + digits
        return digits

    def can_be_deleted(self):
        """True only when nothing depends on this mill."""
        return not (
            self.purchase_set.exists()
            or self.payment_set.exists()
            or self.saleitem_set.exists()
            or self.salelot_set.exists()
        )
    
class Purchase(models.Model):
    """
    One bill received from a mill.

    Money on a purchase is built up like this:

        goods value (sum of the item lines)
          - discount
          = taxable amount
          + CGST + SGST   (same state)   or   IGST (other state)   or nothing
          + freight + labour
          + round off
          = total amount you owe the mill
    """

    NO_TAX = "none"
    CGST_SGST = "cgst_sgst"
    IGST = "igst"

    TAX_TYPES = [
        (NO_TAX, _("No GST (kacha bill)")),
        (CGST_SGST, _("CGST + SGST (same state)")),
        (IGST, _("IGST (other state)")),
    ]

    # Where the goods came from. A supplier bill is the normal case. A
    # production entry is internal: the output of a completed production
    # batch, kept as stock lots so the sales FIFO can sell it. It is never a
    # supplier purchase - the default manager (`Purchase.objects`) leaves it
    # out of every list, ledger, payable and report; only stock code reads it
    # (through PurchaseItem) and the production app (`Purchase.all_objects`).
    SOURCE_SUPPLIER = "supplier"
    SOURCE_PRODUCTION = "production"
    SOURCE_CHOICES = [
        (SOURCE_SUPPLIER, _("Supplier bill")),
        (SOURCE_PRODUCTION, _("Own production")),
    ]

    company = models.ForeignKey(
    Company,
    on_delete=models.CASCADE,
    related_name="purchases"
    )
    mill = models.ForeignKey(Mill, on_delete=models.CASCADE)
    source = models.CharField(
        max_length=12, choices=SOURCE_CHOICES, default=SOURCE_SUPPLIER, editable=False, db_index=True,
    )

    # The number printed on the MILL'S bill - typed in by the user.
    invoice_no = models.CharField(max_length=50)

    # Our own reference, generated per company: PUR-20260927-0001. Useful when a
    # supplier's bill has no number, or the same number is used twice.
    purchase_ref = models.CharField(max_length=30, blank=True)

    purchase_date = models.DateField()

    tax_type = models.CharField(max_length=20, choices=TAX_TYPES, default=CGST_SGST)

    # Money breakup
    goods_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    taxable_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    igst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Charges the MILL put on its own bill - you owe these to the mill.
    # Money you spend yourself (your own truck, your own labour) is kept
    # separately in PurchaseExpense, because it is not owed to the mill.
    freight_charge = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    labour_charge = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Automatic hamali for this bill. With a rate, the labour amount is
    # worked out from the lines (see core/services/hamali.py); rate 0 = the
    # labour amount was typed by hand.
    hamali_basis = models.CharField(max_length=10, choices=HAMALI_BASIS_CHOICES, default=HAMALI_PER_QTY)
    hamali_rate = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    hamali_times = models.PositiveSmallIntegerField(choices=HAMALI_TIMES_CHOICES, default=1)

    round_off = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    # Off = the total is kept to the paisa, exactly as on the supplier's bill.
    round_off_enabled = models.BooleanField(default=True)

    total_amount = models.DecimalField(max_digits=12, decimal_places=2)

    # The taxable value printed on the supplier's bill, when it differs from
    # the lines. Spread over the lines in proportion to their value, and GST
    # is worked out again on it (unless GST is typed in too). Empty = automatic.
    manual_taxable = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    # ---- supplier scheme / bonus ----
    # Free quantity is entered per line (PurchaseItem.free_bags). These two are
    # for the whole bill:
    #   scheme_discount  cashback / target discount / credit note against this
    #                    bill - comes off what you owe the supplier, and off cost
    #   bonus_value      any other benefit not on the bill (gift, cash incentive)
    #                    - lowers your cost only, the supplier's balance is unchanged
    scheme_note = models.CharField(max_length=200, blank=True)
    scheme_discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    bonus_value = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Manual GST: the supplier's or customer's bill sometimes differs from the
    # calculated tax by a few paise. When filled, these replace the calculated
    # CGST / SGST / IGST and the total is worked out again. Empty = automatic.
    # Every change is also written to TaxAdjustment with the reason.
    manual_cgst = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    manual_sgst = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    manual_igst = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    gst_adjust_reason = models.CharField(max_length=200, blank=True)

    @property
    def gst_is_manual(self):
        """True when GST or the taxable amount was typed from the bill."""
        return self.manual_taxable is not None or any(
            v is not None for v in (self.manual_cgst, self.manual_sgst, self.manual_igst)
        )

    notes = models.TextField(blank=True)

    # The supplier's bill as scanned or photographed, kept as proof.
    bill_file = models.FileField(upload_to="purchase_bills/%Y/%m/", blank=True)
    # "manual", or how the entry was filled: "qr", "ai" or "qr+ai".
    entry_source = models.CharField(max_length=10, default="manual", blank=True)
    # GST e-invoice reference number, when the bill's QR code was scanned.
    irn = models.CharField(max_length=80, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    # Labour amount typed over the worked-out hamali: kept as typed.
    hamali_manual = models.BooleanField(default=False)

    objects = SupplierPurchaseManager()
    # Supplier bills AND internal production entries.
    all_objects = DocumentManager()

    class Meta:
        ordering = ["-purchase_date", "-id"]
        base_manager_name = "all_objects"

    @property
    def is_production(self):
        return self.source == self.SOURCE_PRODUCTION

    def __str__(self):
        return f"{self.invoice_no} - {self.mill.mill_name}"

    @property
    def gst_amount(self):
        return self.cgst_amount + self.sgst_amount + self.igst_amount

    @property
    def paid_amount(self):
        from django.db.models import Sum

        return (
            Payment.objects
            .filter(purchase=self, related_type="purchase")
            .aggregate(total=Sum("amount"))["total"] or 0
        )

    @property
    def due_amount(self):
        due = self.total_amount - self.paid_amount
        return due if due > 0 else 0

    @property
    def total_bags(self):
        from django.db.models import Sum

        return self.purchaseitem_set.aggregate(s=Sum("bag_count"))["s"] or 0

    @property
    def total_kg(self):
        from django.db.models import Sum

        return self.purchaseitem_set.aggregate(s=Sum("total_kg"))["s"] or 0

    @property
    def own_expense_total(self):
        """What you spent yourself on this bill (not owed to the mill)."""
        from django.db.models import Sum

        return self.expenses.aggregate(s=Sum("amount"))["s"] or 0

    @property
    def mill_charge_total(self):
        """Freight and labour the mill charged on its own bill."""
        return self.freight_charge + self.labour_charge

    @property
    def free_quantity(self):
        from django.db.models import Sum

        return self.purchaseitem_set.aggregate(s=Sum("free_bags"))["s"] or 0

    @property
    def free_goods_value(self):
        """What the free quantity would have cost at this bill's rates."""
        total = Decimal("0")
        for item in self.purchaseitem_set.all():
            total += Decimal(item.free_bags or 0) * Decimal(item.bag_weight or 0) * Decimal(item.purchase_price or 0)
        return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def scheme_benefit(self):
        """Everything the scheme saved you: free goods + scheme discount + bonus."""
        return self.free_goods_value + Decimal(self.scheme_discount or 0) + Decimal(self.bonus_value or 0)

    @property
    def has_scheme(self):
        return bool(self.scheme_discount or self.bonus_value or self.free_quantity or self.scheme_note)

    # ---- cancellation (see core/services/cancellation.py) ----
    # A cancelled document stays on file - its number is never reused - but
    # counts nowhere: every total uses `.objects.active()`.
    STATUS_ACTIVE = "active"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, _("Active")),
        (STATUS_CANCELLED, _("Cancelled")),
    ]
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_ACTIVE, db_index=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancel_reason = models.TextField(blank=True)

    @property
    def is_cancelled(self):
        return self.status == self.STATUS_CANCELLED

class PurchaseItem(models.Model):
    # This model has no company column of its own; it inherits the tenant of
    # its parent purchase. `company_path` tells TenantManager how to reach it.
    company_path = "purchase__company"

    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    # Pack size (rate units per pack, e.g. 50 kg per bag) and number of packs.
    # The names are from the rice days; they hold any unit now.
    bag_weight = models.DecimalField(max_digits=12, decimal_places=3)
    # Packs received, INCLUDING any free ones - this is what goes into stock.
    bag_count = models.DecimalField(max_digits=12, decimal_places=3)
    # The part of bag_count the supplier gave free (scheme / bonus). It is not
    # charged, so the cost of the paid packs is spread over all of them.
    free_bags = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    purchase_price = models.DecimalField(max_digits=12, decimal_places=3)   # rate per rate unit

    # GST copied from the product when the bill is entered, so a later change to
    # the product's rate never rewrites an old bill.
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    # Computed once and stored, so reports never have to recalculate them.
    total_kg = models.DecimalField(max_digits=14, decimal_places=3, default=0)   # total in rate units
    taxable_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Every purchase line is a stock lot. Both are optional: the batch / lot
    # number printed on the goods, and the godown it is kept in (empty = the
    # company's default warehouse).
    lot_number = models.CharField(max_length=40, blank=True)
    warehouse = models.ForeignKey(
        "Warehouse", on_delete=models.PROTECT, null=True, blank=True, related_name="lots",
    )

    objects = TenantManager()

    def __str__(self):
        return f"{self.product.name} x {self.bag_count:g} {self.product.unit_label}"

    @property
    def paid_quantity(self):
        """Packs actually charged for (received minus free)."""
        from decimal import Decimal

        return max(Decimal(self.bag_count or 0) - Decimal(self.free_bags or 0), Decimal("0"))

    def compute(self, discount_share=0):
        """
        Fill in the calculated fields from bags, weight and rate.

        `discount_share` is this line's part of a bill-level discount, so GST is
        charged on the value after discount - which is how a GST bill works.
        """
        from decimal import Decimal

        self.total_kg = Decimal(self.bag_count or 0) * Decimal(self.bag_weight or 0)
        goods = self.paid_quantity * Decimal(self.bag_weight or 0) * Decimal(self.purchase_price or 0)

        two = Decimal("0.01")
        taxable = goods - Decimal(discount_share or 0)
        if taxable < 0:
            taxable = Decimal("0")

        # Full precision until the very end, then rounded once to paise.
        self.taxable_amount = taxable.quantize(two, rounding=ROUND_HALF_UP)
        self.gst_amount = (taxable * Decimal(self.gst_percent or 0) / Decimal("100")).quantize(two, rounding=ROUND_HALF_UP)
        self.line_total = self.taxable_amount + self.gst_amount

        return self

class Broker(models.Model):
    """
    A middleman who brings buyers. The invoice still goes to the customer; the
    broker only earns a commission on the sales he brings, which you owe him.
    """

    PER_BAG = "per_bag"
    PER_KG = "per_kg"
    PER_QUINTAL = "per_quintal"
    PER_TON = "per_ton"
    PERCENT = "percent"

    COMMISSION_TYPES = [
        (PER_BAG, _("₹ per bag / pack")),
        (PER_QUINTAL, _("₹ per quintal (100 kg)")),
        (PER_TON, _("₹ per ton (1000 kg)")),
        (PERCENT, _("% of sale value (before GST)")),
        (PER_KG, _("₹ per kg / rate unit")),
    ]

    company = models.ForeignKey(
    Company,
    on_delete=models.CASCADE,
    related_name="brokers"
    )
    broker_name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=15, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    gst_number = models.CharField(max_length=20, blank=True)

    # The usual deal with this broker. Copied onto each sale, where it can be
    # changed for that one truck without touching the broker's default.
    commission_type = models.CharField(max_length=20, choices=COMMISSION_TYPES, default=PER_KG)
    commission_rate = models.DecimalField(max_digits=12, decimal_places=3, default=0)

    # Cash discount (CD) the broker takes off sales he brings, e.g. 1.5%.
    # The rate's meaning follows default_cash_discount_type (%, rupees, per ton).
    default_cash_discount_percent = models.DecimalField(max_digits=12, decimal_places=3, default=0)

    # Commission you already owed this broker before using this software.
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)

    # Like mills, a broker with history is deactivated, never deleted.
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    # How his CD is worked out (same choices as Sale.cash_discount_type).
    default_cash_discount_type = models.CharField(max_length=10, default="percent")
    # Print CD / brokerage on invoices of his sales. Empty = the business
    # setting (Company.show_cd_on_invoice / show_brokerage_on_invoice).
    show_cd_on_invoice = models.BooleanField(null=True, blank=True, default=None)
    show_brokerage_on_invoice = models.BooleanField(null=True, blank=True, default=None)

    objects = TenantManager()

    class Meta:
        ordering = ["broker_name"]

    def __str__(self):
        return self.broker_name

    @property
    def whatsapp_number(self):
        digits = "".join(ch for ch in (self.mobile or "") if ch.isdigit())
        if len(digits) == 10:
            return "91" + digits
        return digits

    def can_be_deleted(self):
        return not (self.sale_set.exists() or self.payments.exists())


class Sale(models.Model):
    """
    One sale invoice - usually one truck.

    Money on a sale is built up the same way as a purchase:

        sum of the invoice lines (bags x bag weight x rate)
          = taxable amount
          + CGST + SGST (same state) or IGST (other state) or nothing
          + round off
          = invoice total the customer owes you (rice only)

    Transport is kept separate: it is shown on the invoice for information but
    is settled between the customer and the truck, not added to your bill.
    """

    NO_TAX = "none"
    CGST_SGST = "cgst_sgst"
    IGST = "igst"

    TAX_TYPES = [
        (NO_TAX, _("No GST (bill of supply)")),
        (CGST_SGST, _("CGST + SGST (same state)")),
        (IGST, _("IGST (other state)")),
    ]

    company = models.ForeignKey(
    Company,
    on_delete=models.CASCADE,
    related_name="sales"
    )
    invoice_no = models.CharField(max_length=30, blank=True)

    # The buyer. Old sales typed the name by hand and have no link; the
    # migration linked them by name where it could.
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sales",
    )

    # A copy of the buyer's details as they were on the day of the sale, so a
    # later change to the customer never rewrites an invoice already given.
    customer_name = models.CharField(max_length=150)
    customer_gst = models.CharField(max_length=20, blank=True, null=True)
    billing_address = models.TextField(blank=True)
    shipping_address = models.TextField(blank=True)
    place_of_supply = models.CharField(max_length=100, blank=True)

    broker = models.ForeignKey("Broker", on_delete=models.SET_NULL, null=True, blank=True)

    # Who pays you for this truck. A direct sale is paid by the customer; on a
    # broker sale the broker collects from the party, keeps his brokerage,
    # takes off the CD and pays you the rest - so the broker owes you.
    COLLECT_FROM_CUSTOMER = "customer"
    COLLECT_FROM_BROKER = "broker"
    COLLECT_FROM_CHOICES = [
        (COLLECT_FROM_CUSTOMER, _("Customer pays us")),
        (COLLECT_FROM_BROKER, _("Broker pays us (after CD and brokerage)")),
    ]
    collect_from = models.CharField(max_length=10, choices=COLLECT_FROM_CHOICES, default=COLLECT_FROM_CUSTOMER)

    # The broker's commission on this sale - owed BY you TO the broker.
    broker_commission_type = models.CharField(
        max_length=20, choices=Broker.COMMISSION_TYPES, blank=True, default=""
    )
    broker_commission_rate = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    broker_commission = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    sale_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)

    vehicle_number = models.CharField(max_length=20, blank=True)
    driver_name = models.CharField(max_length=100, blank=True)
    driver_mobile = models.CharField(max_length=15, blank=True)
    transporter_name = models.CharField(max_length=100, blank=True)

    # Who carries the freight. The stored values are kept from the first
    # version ("us", "customer", "separate") so old sales read the same.
    #
    #   us        A  seller pays it all (FOR delivery) - a business expense
    #   customer  B  buyer pays it all - it is added to the invoice
    #   shared    C  split - the buyer's share is added to the invoice
    #   bill      D  buyer pays, billed on a separate transport invoice
    #   included  E  already inside the sale rate - nothing shown on the bill
    #   separate     settled between the buyer and the truck, not in your books
    #
    # Whoever physically paid the driver, the books come out right:
    #   buyer owes for freight = buyer's share - what the buyer paid the driver
    #   your freight cost      = total freight - buyer's share
    FREIGHT_US = "us"
    FREIGHT_CUSTOMER = "customer"
    FREIGHT_SHARED = "shared"
    FREIGHT_BILL = "bill"
    FREIGHT_INCLUDED = "included"
    FREIGHT_SEPARATE = "separate"
    FREIGHT_ADVANCE = "advance"
    # The supplier pays the truck (delivers straight to the buyer, FOR): the
    # freight is neither your cost nor the buyer's - it is only tracked.
    FREIGHT_SUPPLIER = "supplier"
    FREIGHT_CHOICES = [
        (FREIGHT_US, _("A - Seller pays freight (FOR delivery)")),
        (FREIGHT_ADVANCE, _("F - Seller pays an advance, buyer pays the balance")),
        (FREIGHT_CUSTOMER, _("B - Buyer pays freight (added to invoice)")),
        (FREIGHT_SHARED, _("C - Shared (buyer's share added to invoice)")),
        (FREIGHT_BILL, _("D - Separate transport invoice to buyer")),
        (FREIGHT_INCLUDED, _("E - Freight included in the sale rate")),
        (FREIGHT_SEPARATE, _("Buyer settles directly with the transporter")),
        (FREIGHT_SUPPLIER, _("S - Supplier pays the transporter")),
    ]
    # Freight that appears on the goods invoice itself.
    FREIGHT_ON_INVOICE = (FREIGHT_CUSTOMER, FREIGHT_SHARED)
    freight_borne_by = models.CharField(max_length=10, choices=FREIGHT_CHOICES, default=FREIGHT_US)

    # Total freight for the trip, typed in. When empty it is worked out from
    # the rate per ton, or from what was paid to the driver.
    freight_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Scenario C: the buyer's part of the freight, in rupees.
    freight_customer_share = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Freight added to the goods invoice total (B and C). Computed on save.
    freight_on_invoice = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Scenario D: the number of the separate transport invoice.
    transport_invoice_no = models.CharField(max_length=30, blank=True)
    # Scenario F (advance): the seller's advance to the driver
    # (transport_paid_by_dealer) is the buyer's freight too, and is recovered
    # from them. Off = the advance is the seller's share of the freight.
    freight_advance_recover = models.BooleanField(default=True)

    # Loading / hamali paid at the mill for this truck - your cost.
    loading_charge = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # Automatic hamali: loading_charge = quantity x rate x times when a rate
    # is set (rate 0 = typed by hand). Billed = the buyer pays it: it is
    # added to the invoice after GST (hamali_on_invoice) and recovered.
    hamali_basis = models.CharField(max_length=10, choices=HAMALI_BASIS_CHOICES, default=HAMALI_PER_QTY)
    hamali_rate = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    hamali_times = models.PositiveSmallIntegerField(choices=HAMALI_TIMES_CHOICES, default=1)
    hamali_billed = models.BooleanField(default=False)
    hamali_on_invoice = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # The truck's weight from the weighbridge at loading, when it differs
    # from bags x bag weight. Empty = bags x bag weight.
    loading_weight_kg = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)

    # ✅ Transport is separate
    transport_rate_per_ton = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    transport_charge = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    transport_paid_by_dealer = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    transport_paid_by_customer = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    tax_type = models.CharField(max_length=20, choices=TAX_TYPES, default=CGST_SGST)

    # ✅ Rice selling totals only (NOT include transport)
    total_bags = models.DecimalField(max_digits=14, decimal_places=3, default=0)   # packs
    total_quantity_kg = models.DecimalField(max_digits=14, decimal_places=3)       # rate units
    taxable_amount = models.DecimalField(max_digits=12, decimal_places=2)
    # Kept for old single-rate sales; each line now carries its own GST %.
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    igst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gst_amount = models.DecimalField(max_digits=12, decimal_places=2)
    round_off = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    # Off = the total is kept to the paisa.
    round_off_enabled = models.BooleanField(default=True)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)  # goods + freight_on_invoice

    # Manual GST: the supplier's or customer's bill sometimes differs from the
    # calculated tax by a few paise. When filled, these replace the calculated
    # CGST / SGST / IGST and the total is worked out again. Empty = automatic.
    # Every change is also written to TaxAdjustment with the reason.
    manual_cgst = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    manual_sgst = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    manual_igst = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    gst_adjust_reason = models.CharField(max_length=200, blank=True)

    @property
    def gst_is_manual(self):
        return any(v is not None for v in (self.manual_cgst, self.manual_sgst, self.manual_igst))

    # ---- settlement, after the truck is unloaded at the party ----
    # The party pays on the weight they received, takes their cash discount
    # (CD) and, when they pay the broker themselves, cuts the brokerage.
    unload_date = models.DateField(null=True, blank=True)
    received_weight_kg = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    # How the cash discount is worked out. The rate is in cash_discount_percent
    # (name kept from when CD was always a percentage):
    #   percent   rate % of the party value
    #   fixed     rate is the discount in rupees
    #   per_ton   rate x tons received
    CD_PERCENT = "percent"
    CD_FIXED = "fixed"
    CD_PER_TON = "per_ton"
    CD_TYPES = [
        (CD_PERCENT, _("% of the bill")),
        (CD_FIXED, _("Fixed amount (₹)")),
        (CD_PER_TON, _("₹ per ton")),
    ]
    cash_discount_type = models.CharField(max_length=10, choices=CD_TYPES, default=CD_PERCENT)
    cash_discount_percent = models.DecimalField(max_digits=12, decimal_places=3, default=0)   # the CD rate
    cash_discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    BROKER_PAID_BY_US = "us"
    BROKER_PAID_BY_CUSTOMER = "customer"
    BROKER_PAID_BY_CHOICES = [
        (BROKER_PAID_BY_US, _("We pay the broker")),
        (BROKER_PAID_BY_CUSTOMER, _("Party pays the broker (cut from their payment)")),
    ]
    broker_paid_by = models.CharField(max_length=10, choices=BROKER_PAID_BY_CHOICES, default=BROKER_PAID_BY_US)

    other_deductions = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    other_deductions_note = models.CharField(max_length=150, blank=True)

    # What the party actually owes you after all of the above - the figure the
    # customer ledger uses. Equal to total_amount until the truck is settled.
    net_receivable = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Money received while making the sale. Later money is a Payment row.
    advance_received = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    advance_mode = models.CharField(max_length=50, blank=True)
    # total_amount - advance_received, as it was at the moment of saving. The
    # real outstanding (after later payments) comes from the customer ledger.
    balance_amount = models.DecimalField(max_digits=12, decimal_places=2)  # ✅ rice due only

    # The buyer's order / PO number, printed on the invoice.
    order_id = models.CharField(max_length=50, blank=True)

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    # ---- freight basis and transporter account (see freight_figures) ----
    # What transport_rate_per_ton is charged on: per ton (the old meaning),
    # per bag / pack, or per quintal.
    FREIGHT_RATE_TON = "ton"
    FREIGHT_RATE_BAG = "bag"
    FREIGHT_RATE_QUINTAL = "quintal"
    FREIGHT_RATE_BASIS_CHOICES = [
        (FREIGHT_RATE_TON, _("per ton")),
        (FREIGHT_RATE_BAG, _("per bag / pack")),
        (FREIGHT_RATE_QUINTAL, _("per quintal")),
    ]
    freight_rate_basis = models.CharField(max_length=10, choices=FREIGHT_RATE_BASIS_CHOICES, default=FREIGHT_RATE_TON)
    # The quantity (tons / bags / quintals) a typed freight_amount was agreed
    # for. When the quantity changes the amount is re-derived in proportion.
    freight_basis_qty = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    # Ticked at unloading: freight is paid on what was received, not loaded.
    freight_on_received = models.BooleanField(default=False)
    # Packs the party received, when fewer than were sent (empty = all).
    received_bags = models.DecimalField(max_digits=14, decimal_places=3, null=True, blank=True)
    # Shortage / damage / late delivery cut from the transporter's fare.
    transport_deduction = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    transport_deduction_note = models.CharField(max_length=150, blank=True)
    # Hamali amount typed over the worked-out figure: kept as typed.
    hamali_manual = models.BooleanField(default=False)
    # Print the CD / brokerage the party cuts below the invoice total.
    show_cd_on_invoice = models.BooleanField(default=False)
    show_brokerage_on_invoice = models.BooleanField(default=False)

    objects = DocumentManager()

    class Meta:
        ordering = ["-sale_date", "-id"]
        # Each company runs its own invoice series, so the same number may
        # legitimately exist in two different companies.
        constraints = [
            models.UniqueConstraint(
                fields=["company", "invoice_no"],
                name="unique_sale_invoice_no_per_company",
            )
        ]

    def __str__(self):
        return f"{self.invoice_no} - {self.customer_name}"

    @property
    def goods_total(self):
        """The invoice total without the freight and hamali added to it."""
        return (
            (self.total_amount or Decimal("0"))
            - (self.freight_on_invoice or Decimal("0"))
            - (self.hamali_on_invoice or Decimal("0"))
        )

    @property
    def has_transport_invoice(self):
        return self.freight_borne_by == self.FREIGHT_BILL and (self.transport_charge or 0) > 0

    @property
    def can_print_transport_slip(self):
        """A transport invoice / slip can be printed for any trip with freight in our books."""
        return self.freight_borne_by != self.FREIGHT_SEPARATE and (self.transport_charge or 0) > 0

    @property
    def transport_due(self):
        due = self.transport_charge - (self.transport_paid_by_dealer + self.transport_paid_by_customer)
        return due if due > 0 else Decimal("0")

    @property
    def total_ton(self):
        return (self.total_quantity_kg or Decimal("0")) / Decimal("1000")

    @property
    def is_tax_invoice(self):
        return self.tax_type != self.NO_TAX and (self.gst_amount or 0) > 0

    @property
    def is_unloaded(self):
        return bool(self.unload_date)

    @property
    def weight_loss_kg(self):
        if self.received_weight_kg is None:
            return None
        return (self.total_quantity_kg or Decimal("0")) - self.received_weight_kg

    # ---- cancellation (see core/services/cancellation.py) ----
    # A cancelled document stays on file - its number is never reused - but
    # counts nowhere: every total uses `.objects.active()`.
    STATUS_ACTIVE = "active"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, _("Active")),
        (STATUS_CANCELLED, _("Cancelled")),
    ]
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_ACTIVE, db_index=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    cancel_reason = models.TextField(blank=True)

    @property
    def is_cancelled(self):
        return self.status == self.STATUS_CANCELLED


class SaleItem(models.Model):
    """
    One line on the customer's invoice: which rice, how many bags, at what
    SELLING rate. These lines are what the customer sees and what takes stock
    out (stock = bags bought - bags sold).
    """

    company_path = "sale__company"

    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)

    # Old sales stored one mill per line. New sales record where the bags came
    # from in SaleLot instead, because one line can come out of several lots.
    mill = models.ForeignKey(Mill, on_delete=models.PROTECT, null=True, blank=True)

    # The purchase lot the user picked for this line. Empty = take the oldest
    # stock first (FIFO), which may span several lots.
    purchase_item = models.ForeignKey(
        PurchaseItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    # Pack size and number of packs (see Product for the two units).
    bag_weight = models.DecimalField(max_digits=12, decimal_places=3)
    bag_count = models.DecimalField(max_digits=12, decimal_places=3)

    # SELLING rate per rate unit (kg, piece, litre...), before GST.
    rate_per_kg = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    total_weight = models.DecimalField(max_digits=14, decimal_places=3, default=0)

    # Selling value before GST (bags x bag weight x rate).
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    objects = TenantManager()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.sale.invoice_no} - {self.product.name} x {self.bag_count:g}"

    def compute(self):
        self.total_weight = Decimal(self.bag_count or 0) * Decimal(self.bag_weight or 0)
        self.amount = (self.total_weight * Decimal(self.rate_per_kg or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        self.gst_amount = (self.amount * Decimal(self.gst_percent or 0) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        self.line_total = self.amount + self.gst_amount
        return self


class SaleLot(models.Model):
    """
    Where the bags of a sale line physically came from - the owner's private
    record. The customer never sees it.

    It ties every bag sold to the purchase lot it was bought in, which gives:
      - stock per lot (bought in that lot - sold out of it)
      - the real cost of this sale, so the profit is honest
    """

    company_path = "sale__company"

    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="lots")
    sale_item = models.ForeignKey(SaleItem, on_delete=models.CASCADE, related_name="lots")
    purchase_item = models.ForeignKey(PurchaseItem, on_delete=models.PROTECT, related_name="sale_lots")
    mill = models.ForeignKey(Mill, on_delete=models.PROTECT)

    bag_count = models.DecimalField(max_digits=12, decimal_places=3)
    total_kg = models.DecimalField(max_digits=14, decimal_places=3, default=0)

    # Rate on the mill's bill, and the landed cost per kg (bill rate + transport,
    # labour and other expenses of that purchase, GST excluded).
    buy_rate_per_kg = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    cost_per_kg = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    cost_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    objects = TenantManager()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.sale.invoice_no}: {self.bag_count:g} from lot {self.purchase_item_id}"


class Payment(models.Model):
    company = models.ForeignKey(
    Company,
    on_delete=models.CASCADE,
    related_name="payments"
    )
    PAYMENT_TYPE = [
        ("sale", _("Received from customer")),
        ("purchase", _("Paid to supplier")),
        ("broker", _("Commission paid to broker")),
    ]

    related_type = models.CharField(max_length=10, choices=PAYMENT_TYPE)
    mill = models.ForeignKey(Mill, on_delete=models.CASCADE, null=True, blank=True)
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, null=True, blank=True)
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, null=True, blank=True)

    # Money received from a customer without naming an invoice ("on account")
    # has a customer but no sale; it is applied to the oldest unpaid invoices.
    customer = models.ForeignKey(
        Customer, on_delete=models.CASCADE, null=True, blank=True, related_name="payments"
    )
    broker = models.ForeignKey(
        Broker, on_delete=models.CASCADE, null=True, blank=True, related_name="payments"
    )

    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_mode = models.CharField(max_length=50)  # Cash, Bank, UPI
    payment_date = models.DateField()
    notes = models.TextField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    def __str__(self):
        return f"{self.related_type} payment - {self.amount}"

    # Last correction (edit) - see PaymentAudit for who, what and why.
    updated_at = models.DateTimeField(auto_now=True, null=True)


class UserProfile(models.Model):

    ROLE_CHOICES = (
        ("owner", _("Owner")),
        ("manager", _("Manager")),
        ("staff", _("Staff")),
    )

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE
    )

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default="staff"
    )

    phone = models.CharField(
        max_length=20,
        blank=True
    )

    designation = models.CharField(
        max_length=100,
        blank=True
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.user.username

class InvoiceSequence(models.Model):
    """
    One row per company per number series, used to hand out sale invoice
    numbers safely when two users save at the same moment.

    The old code did `Sale.objects.filter(...).order_by("-id").first()` across
    ALL companies, which mixed tenants together and could hand the same number
    to two people at once.
    """

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="invoice_sequences",
    )

    # e.g. "SAL-20260927" - prefix plus the day the series belongs to
    key = models.CharField(max_length=40)

    last_number = models.PositiveIntegerField(default=0)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "key"],
                name="unique_invoice_sequence_per_company_key",
            )
        ]

    def __str__(self):
        return f"{self.company_id}:{self.key} = {self.last_number}"


class PurchaseExpense(models.Model):
    """
    Money YOU spend to bring a purchase home - not owed to the mill.

    Transport you arranged, labour you paid, loading, brokerage. These never
    touch the mill's balance, but they are part of what the rice really cost
    you, so they belong in the cost per kg.
    """

    company_path = "purchase__company"

    TRANSPORT = "transport"
    LABOUR = "labour"
    LOADING = "loading"
    UNLOADING = "unloading"
    BROKERAGE = "brokerage"
    PACKING = "packing"
    OTHER = "other"

    CATEGORIES = [
        (TRANSPORT, _("Transport / freight")),
        (LABOUR, _("Labour / hamali")),
        (LOADING, _("Loading")),
        (UNLOADING, _("Unloading")),
        (BROKERAGE, _("Brokerage / commission")),
        (PACKING, _("Packing / bags")),
        (OTHER, _("Other")),
    ]

    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.CASCADE,
        related_name="expenses",
    )

    category = models.CharField(max_length=20, choices=CATEGORIES, default=TRANSPORT)

    amount = models.DecimalField(max_digits=12, decimal_places=2)

    paid_to = models.CharField(
        max_length=150,
        blank=True,
        help_text="Truck owner, labour contractor, broker...",
    )

    payment_mode = models.CharField(max_length=50, blank=True)

    expense_date = models.DateField(null=True, blank=True)

    notes = models.CharField(max_length=200, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    # Unpaid = still owed to the labour / transporter (e.g. hamali to be paid
    # later). Paid or not, it is part of the cost. Old rows count as paid.
    is_paid = models.BooleanField(default=True)
    paid_date = models.DateField(null=True, blank=True)

    objects = TenantManager()

    # Categories that are loading / unloading labour (the hamali page).
    HAMALI_CATEGORIES = (LABOUR, LOADING, UNLOADING)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.get_category_display()} - {self.amount}"


class TransportPayment(models.Model):
    """
    Money paid to the transporter for one sale's trip after it was entered
    (the advance at loading stays on the sale). Feeds the transporter
    account on the sale: total - deduction - paid = balance.
    """

    company_path = "sale__company"

    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="transport_payments")
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_mode = models.CharField(max_length=50, blank=True)
    notes = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        ordering = ["payment_date", "id"]

    def __str__(self):
        return f"{self.sale_id}: transport {self.amount}"


class TaxAdjustment(models.Model):
    """
    Audit trail of every manual GST change: what the app calculated, what the
    user typed instead, who did it, and why.
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="tax_adjustments")
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, null=True, blank=True, related_name="tax_adjustments")
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, null=True, blank=True, related_name="tax_adjustments")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    calculated_cgst = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    calculated_sgst = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    calculated_igst = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    entered_cgst = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    entered_sgst = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    entered_igst = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    # Purchases only: the taxable value, when it was typed in.
    calculated_taxable = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    entered_taxable = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    reason = models.CharField(max_length=200, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        target = self.sale or self.purchase
        return f"GST adjusted on {target}: {self.reason}"

    @property
    def difference(self):
        calculated = self.calculated_cgst + self.calculated_sgst + self.calculated_igst
        entered = sum(
            (v if v is not None else c)
            for v, c in (
                (self.entered_cgst, self.calculated_cgst),
                (self.entered_sgst, self.calculated_sgst),
                (self.entered_igst, self.calculated_igst),
            )
        )
        return entered - calculated


class CostRevision(models.Model):
    """
    Audit trail of a sale's cost being brought up to date after the purchase
    it was sold from was edited (rate, freight, hamali, scheme...). Only the
    cost side changes - the sale's agreed price is never touched.
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="cost_revisions")
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="cost_revisions")
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="cost_revisions")
    sale_lot = models.ForeignKey("SaleLot", on_delete=models.SET_NULL, null=True, blank=True, related_name="revisions")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    total_kg = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    old_buy_rate = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    new_buy_rate = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    old_cost_per_kg = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    new_cost_per_kg = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    old_cost_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    new_cost_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    reason = models.CharField(max_length=200, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Cost of {self.sale} revised from {self.purchase}"

    @property
    def difference(self):
        return self.new_cost_amount - self.old_cost_amount


class InvoiceSequenceChange(models.Model):
    """Audit trail of the owner setting where a number series continues from."""

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="sequence_changes")
    key = models.CharField(max_length=40)          # e.g. "MBB-2026-27"
    old_next = models.PositiveIntegerField()
    new_next = models.PositiveIntegerField()
    reason = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.key}: next {self.old_next} -> {self.new_next}"


class SkippedInvoiceNumber(models.Model):
    """
    Numbers of a series that were deliberately left out (e.g. invoice 53 is
    the last one, the next must be 55: 54 is skipped). A skipped number is
    reserved for ever - it is never handed out later - and this row says
    who skipped it, when and why. One row per skipped range.
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="skipped_numbers")
    key = models.CharField(max_length=40)          # e.g. "SAL-2026-27"
    from_number = models.PositiveIntegerField()
    to_number = models.PositiveIntegerField()
    reason = models.CharField(max_length=200)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        ordering = ["-created_at", "-id"]

    @property
    def count(self):
        return self.to_number - self.from_number + 1

    @property
    def first_display(self):
        return f"{self.key}-{self.from_number:04d}"

    @property
    def last_display(self):
        return f"{self.key}-{self.to_number:04d}"

    def __str__(self):
        if self.from_number == self.to_number:
            return self.first_display
        return f"{self.first_display} to {self.last_display}"


class StockConsumption(models.Model):
    """
    Stock taken out of a lot for anything other than a sale - today, raw
    material and packaging used up by a production batch. It is to
    production what SaleLot is to a sale: it ties the quantity used to the
    lot it came out of, with a snapshot of that lot's landed cost.

    Every stock figure subtracts these rows (core.services.stock_moves):

        lot stock = packs in the lot - packs sold (SaleLot) - packs consumed (here)

    `source` / `source_id` / `source_line_id` say what used the stock
    ("production", batch id, batch input id) without core depending on the
    production app.
    """

    SOURCE_PRODUCTION = "production"

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="stock_consumptions")
    purchase_item = models.ForeignKey(PurchaseItem, on_delete=models.PROTECT, related_name="consumptions")
    # Copied from the lot so stock per (product, pack size) needs no join.
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="+")
    bag_weight = models.DecimalField(max_digits=12, decimal_places=3)
    bag_count = models.DecimalField(max_digits=12, decimal_places=3)       # packs taken out
    total_kg = models.DecimalField(max_digits=14, decimal_places=3, default=0)   # rate units taken out
    cost_per_kg = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    cost_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    date = models.DateField()
    source = models.CharField(max_length=20, default=SOURCE_PRODUCTION, db_index=True)
    source_id = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    source_line_id = models.PositiveIntegerField(null=True, blank=True)
    reference = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.reference}: {self.bag_count:g} from lot {self.purchase_item_id}"


class PaymentAudit(models.Model):
    """
    Every correction of money received or paid: an edited or deleted Payment,
    or the advance typed on a sale ("received while entering the bill"). Kept
    when the payment itself is deleted (payment_ref keeps its id).
    """

    ACTION_EDIT = "edit"
    ACTION_DELETE = "delete"
    ACTION_CHOICES = [
        (ACTION_EDIT, _("Edited")),
        (ACTION_DELETE, _("Deleted")),
    ]

    KIND_PAYMENT = "payment"
    KIND_SALE_ADVANCE = "sale_advance"
    KIND_CHOICES = [
        (KIND_PAYMENT, _("Payment")),
        (KIND_SALE_ADVANCE, _("Received with the invoice")),
    ]

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="payment_audits")
    payment = models.ForeignKey(Payment, on_delete=models.SET_NULL, null=True, blank=True, related_name="audits")
    payment_ref = models.PositiveIntegerField(null=True, blank=True, db_index=True)   # payment id, kept after delete
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default=KIND_PAYMENT)
    related_type = models.CharField(max_length=10, blank=True)
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)

    # The party (and document) the money belonged to, for filtering the log.
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    mill = models.ForeignKey(Mill, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    broker = models.ForeignKey(Broker, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sale = models.ForeignKey(Sale, on_delete=models.SET_NULL, null=True, blank=True, related_name="payment_audits")
    purchase = models.ForeignKey(Purchase, on_delete=models.SET_NULL, null=True, blank=True, related_name="payment_audits")
    party_name = models.CharField(max_length=150, blank=True)

    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    changed_fields = models.JSONField(default=list, blank=True)
    reason = models.CharField(max_length=300)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.get_action_display()} payment {self.payment_ref}: {self.reason}"


class DocumentCancellation(models.Model):
    """
    The record of a cancelled sale or purchase: who, when, why, and a snapshot
    of what the cancellation changed (the sale's lots that went back to stock,
    the payments moved to the party's account).
    """

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="document_cancellations")
    sale = models.OneToOneField(Sale, on_delete=models.CASCADE, null=True, blank=True, related_name="cancellation")
    purchase = models.OneToOneField(Purchase, on_delete=models.CASCADE, null=True, blank=True, related_name="cancellation")
    reason = models.TextField()
    snapshot = models.JSONField(default=dict, blank=True)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        target = self.sale or self.purchase
        return f"Cancelled {target}: {self.reason}"
