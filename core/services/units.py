"""
Unit conversion.

Units live in unit categories (core.models.UnitCategory). Inside a "measure"
category every unit has a factor = base units in one of it:

    Weight   kg 1 (base) · quintal 100 · ton 1000 · gram 0.001
    Volume   litre 1 (base) · ml 0.001
    Count    piece 1 (base) · dozen 12

    convert(5, quintal, kg)   = 5 x 100 / 1     = 500
    convert(2500, kg, ton)    = 2500 x 1 / 1000 = 2.5

Pack units (bag, box, carton, packet) are containers. They have factor 1 but
never convert into each other: how much a bag holds is the product's pack
size, so a bag of rice becomes kg through `to_rate_units()`, not convert().

Converting across categories (kg -> litre) or between different pack units
raises UnitConversionError with a message fit to show the user.
"""

from decimal import Decimal, ROUND_HALF_UP

from django.utils.translation import gettext as _

from core.utils import qty_str


class UnitConversionError(ValueError):
    """Two units that cannot be converted into each other."""


def _d(value):
    return value if isinstance(value, Decimal) else Decimal(str(value or 0))


def _factor(unit):
    return _d(unit.factor or 1)


def can_convert(from_unit, to_unit):
    try:
        convert(1, from_unit, to_unit)
    except UnitConversionError:
        return False
    return True


def convert(qty, from_unit, to_unit):
    """`qty` in `from_unit`, expressed in `to_unit` (full precision)."""
    qty = _d(qty)
    if from_unit is None or to_unit is None:
        raise UnitConversionError(_("A unit is missing, so the quantity cannot be converted."))
    if from_unit.pk == to_unit.pk:
        return qty
    if from_unit.company_id != to_unit.company_id:
        raise UnitConversionError(_("These units belong to different businesses."))
    if not from_unit.category_id or not to_unit.category_id:
        missing = from_unit if not from_unit.category_id else to_unit
        raise UnitConversionError(
            _("“%(unit)s” has no unit category, so it cannot be converted to another unit. "
              "Put it in a category in Products → Units & categories.") % {"unit": missing.name}
        )
    if from_unit.category_id != to_unit.category_id:
        raise UnitConversionError(
            _("Cannot convert %(from)s (%(from_cat)s) to %(to)s (%(to_cat)s): they measure different things.")
            % {"from": from_unit.name, "from_cat": from_unit.category.name,
               "to": to_unit.name, "to_cat": to_unit.category.name}
        )
    if from_unit.category.kind == "pack":
        raise UnitConversionError(
            _("%(from)s and %(to)s are both packs; how much each holds depends on the product's pack size.")
            % {"from": from_unit.name, "to": to_unit.name}
        )
    return qty * _factor(from_unit) / _factor(to_unit)


def to_base(qty, unit):
    """(quantity in the category's base unit, base unit). Unconvertible units come back unchanged."""
    qty = _d(qty)
    if unit is None or not unit.category_id or unit.category.kind == "pack":
        return qty, unit
    base = unit.category.base_unit
    if base is None:
        return qty * _factor(unit), unit
    return qty * _factor(unit) / _factor(base), base


def to_rate_units(product, qty, unit=None, pack_size=None):
    """
    A quantity of `product` typed in any unit, as the product's rate unit
    (the unit stock values and rates are kept in - kg for rice priced per kg).

        unit = rate unit or none          -> qty
        unit = the product's pack unit    -> qty x pack size (bags -> kg)
        unit in the rate unit's category  -> convert (quintal -> kg)
    """
    qty = _d(qty)
    rate_unit = product.rate_unit if product.rate_unit_id else product.unit
    if unit is None or rate_unit is None or unit.pk == rate_unit.pk:
        return qty
    if product.unit_id and unit.pk == product.unit_id:
        size = _d(pack_size if pack_size not in (None, "") else product.default_pack_size or 1)
        return qty * size
    return convert(qty, unit, rate_unit)


def rounded(qty, places="0.001"):
    return _d(qty).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def fmt(qty, unit):
    """'12.5 kg' - up to 3 decimals, no trailing zeros."""
    label = str(unit) if unit is not None else ""
    return f"{qty_str(_d(qty))} {label}".strip()


def best_unit(qty, unit):
    """
    The largest unit of the same category in which the quantity is still at
    least 1: 12,500 kg -> (12.5, ton). Handy for summaries.
    """
    if unit is None or not unit.category_id or unit.category.kind == "pack":
        return _d(qty), unit
    from core.models import Unit

    best = (_d(qty), unit)
    base_qty = _d(qty) * _factor(unit)
    for candidate in Unit.objects.filter(category_id=unit.category_id, is_active=True).order_by("-factor"):
        value = base_qty / _factor(candidate)
        if abs(value) >= 1:
            return value, candidate
    return best


def sync_base_unit(category):
    """Point the category at its base unit: the factor-1 unit (the first one for packs)."""
    units = category.units.filter(factor=1).order_by("id")
    current = category.base_unit_id
    if current and units.filter(pk=current).exists():
        return category
    chosen = units.first()
    category.base_unit = chosen
    category.save(update_fields=["base_unit"])
    return category
