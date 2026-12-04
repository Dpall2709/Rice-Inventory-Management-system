"""
Starting units and categories for a company.

Nothing in the app depends on these lists - they only save a new business
from typing "Kg", "Box", "Carton"... before its first entry. The owner can
add, rename or switch off any of them from Products -> Units & categories.
"""

# name, symbol, can be split into decimals
DEFAULT_UNITS = [
    ("Piece", "pcs", False),
    ("Box", "box", False),
    ("Carton", "ctn", False),
    ("Packet", "pkt", False),
    ("Bag", "bag", False),
    ("Kilogram", "kg", True),
    ("Quintal", "qtl", True),
    ("Ton", "ton", True),
    ("Litre", "ltr", True),
    ("Gram", "g", True),
    ("Millilitre", "ml", True),
    ("Dozen", "dz", False),
    ("Metre", "m", True),
]

# Unit categories: name, kind, base unit, description.
MEASURE, PACK = "measure", "pack"
DEFAULT_UNIT_CATEGORIES = [
    ("Weight", MEASURE, "Kilogram", "kg, quintal, ton, gram"),
    ("Volume", MEASURE, "Litre", "litre, ml"),
    ("Count", MEASURE, "Piece", "piece, dozen"),
    ("Length", MEASURE, "Metre", "metre, cm, foot"),
    ("Pack", PACK, "Bag", "bag, box, carton, packet - the content comes from the product's pack size"),
]

# unit name (lower case) -> (category, factor). Also used to place units an
# owner typed in before categories existed (matched on name or symbol).
KNOWN_UNITS = {
    "kilogram": ("Weight", "1"), "kg": ("Weight", "1"), "kgs": ("Weight", "1"), "kilo": ("Weight", "1"),
    "quintal": ("Weight", "100"), "qtl": ("Weight", "100"),
    "ton": ("Weight", "1000"), "tonne": ("Weight", "1000"), "mt": ("Weight", "1000"),
    "metric ton": ("Weight", "1000"),
    "gram": ("Weight", "0.001"), "g": ("Weight", "0.001"), "gm": ("Weight", "0.001"), "gms": ("Weight", "0.001"),
    "milligram": ("Weight", "0.000001"), "mg": ("Weight", "0.000001"),
    "litre": ("Volume", "1"), "liter": ("Volume", "1"), "ltr": ("Volume", "1"), "l": ("Volume", "1"),
    "millilitre": ("Volume", "0.001"), "milliliter": ("Volume", "0.001"), "ml": ("Volume", "0.001"),
    "kilolitre": ("Volume", "1000"), "kl": ("Volume", "1000"),
    "piece": ("Count", "1"), "pcs": ("Count", "1"), "pc": ("Count", "1"), "nos": ("Count", "1"),
    "number": ("Count", "1"), "unit": ("Count", "1"),
    "dozen": ("Count", "12"), "dz": ("Count", "12"), "doz": ("Count", "12"),
    "pair": ("Count", "2"), "gross": ("Count", "144"),
    "metre": ("Length", "1"), "meter": ("Length", "1"), "m": ("Length", "1"),
    "centimetre": ("Length", "0.01"), "centimeter": ("Length", "0.01"), "cm": ("Length", "0.01"),
    "millimetre": ("Length", "0.001"), "mm": ("Length", "0.001"),
    "foot": ("Length", "0.3048"), "feet": ("Length", "0.3048"), "ft": ("Length", "0.3048"),
    "inch": ("Length", "0.0254"), "in": ("Length", "0.0254"),
    "bag": ("Pack", "1"), "box": ("Pack", "1"), "carton": ("Pack", "1"), "ctn": ("Pack", "1"),
    "packet": ("Pack", "1"), "pkt": ("Pack", "1"), "tin": ("Pack", "1"), "bottle": ("Pack", "1"),
    "jar": ("Pack", "1"), "can": ("Pack", "1"), "drum": ("Pack", "1"), "roll": ("Pack", "1"),
    "bundle": ("Pack", "1"), "sack": ("Pack", "1"), "crate": ("Pack", "1"), "pouch": ("Pack", "1"),
}


def place_unit(name, symbol=""):
    """(category name, factor) for a unit known by name or symbol, else None."""
    for key in ((name or "").strip().lower(), (symbol or "").strip().lower()):
        if key in KNOWN_UNITS:
            return KNOWN_UNITS[key]
    return None


def seed_unit_categories(company, unit_model, unit_category_model):
    """
    Give `company` the default unit categories and put every unit of the
    company in one, with its factor. Units the app does not recognise are
    left without a category (factor 1) for the owner to place.

    Safe to call again. A measure category keeps exactly one factor-1 unit:
    if a second one turns up (say "Kg" next to "Kilogram"), it is placed in
    the category only when its factor differs - otherwise left for the owner.
    """
    from decimal import Decimal

    categories = {}
    for name, kind, _base, description in DEFAULT_UNIT_CATEGORIES:
        category, _ = unit_category_model.objects.get_or_create(
            company=company, name=name, defaults={"kind": kind, "description": description},
        )
        categories[name] = category

    for unit in unit_model.objects.filter(company=company, category__isnull=True).order_by("id"):
        placed = place_unit(unit.name, unit.symbol)
        if placed is None:
            continue
        category = categories[placed[0]]
        factor = Decimal(placed[1])
        if category.kind == MEASURE and factor == 1 and unit_model.objects.filter(
            category=category, factor=1,
        ).exists():
            continue
        unit.category = category
        unit.factor = factor
        unit.save(update_fields=["category", "factor"])

    # Base unit: the default one when present, else any factor-1 unit.
    for name, kind, base, _description in DEFAULT_UNIT_CATEGORIES:
        category = categories[name]
        units = unit_model.objects.filter(category=category, factor=1)
        chosen = units.filter(name=base).first() or units.order_by("id").first()
        if category.base_unit_id != (chosen.id if chosen else None):
            category.base_unit = chosen
            category.save(update_fields=["base_unit"])
    return categories


INDUSTRY_CATEGORIES = {
    "rice": ["Rice", "Broken rice", "Bran"],
    "agri": ["Grains", "Pulses", "Oilseeds", "Spices"],
    "fmcg": ["Food", "Beverages", "Personal care", "Home care"],
    "biscuit": ["Biscuits", "Cookies", "Rusk", "Confectionery"],
    "grocery": ["Staples", "Packaged food", "Oil & ghee", "Household"],
    "packaging": ["Corrugated boxes", "Poly bags", "Tapes", "Labels"],
    "building": ["Cement", "Steel", "Sand & aggregate", "Bricks & blocks"],
    "general": ["General"],
}


def seed_company_catalog(company, unit_model=None, category_model=None, unit_category_model=None):
    """
    Give `company` the default units (placed in unit categories with their
    conversion factors), its industry's categories and a default warehouse.

    Safe to call again: rows that already exist are left alone. The model
    arguments let a data migration pass its historical models; a migration
    older than unit categories passes no `unit_category_model`, and then
    categories and warehouses are skipped.
    """
    live = unit_model is None and category_model is None
    if unit_model is None or category_model is None:
        from core.models import ProductCategory, Unit

        unit_model = unit_model or Unit
        category_model = category_model or ProductCategory
    if live and unit_category_model is None:
        from core.models import UnitCategory

        unit_category_model = UnitCategory

    units = {}
    for name, symbol, allow_decimal in DEFAULT_UNITS:
        unit, _ = unit_model.objects.get_or_create(
            company=company, name=name,
            defaults={"symbol": symbol, "allow_decimal": allow_decimal},
        )
        units[name] = unit

    industry = getattr(company, "industry", "general") or "general"
    for name in INDUSTRY_CATEGORIES.get(industry, INDUSTRY_CATEGORIES["general"]):
        category_model.objects.get_or_create(company=company, name=name)

    if unit_category_model is not None:
        seed_unit_categories(company, unit_model, unit_category_model)
        for unit in units.values():
            unit.refresh_from_db()
    if live:
        from core.models import Warehouse

        Warehouse.default_for(company)

    return units
