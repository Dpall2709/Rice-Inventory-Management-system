"""
Production costing - pure functions, no database.

    total production cost = raw material (actual landed cost of the lots used)
                          + packaging material used
                          + every expense of the batch

The total is shared among the outputs by one of four methods:

    physical      by quantity in the base unit (kg): every kg of output costs
                  the same. Needs every output in the same unit category.
    sales_value   by relative sales value: quantity x market value per unit.
    nrv           by-products are valued at their net realisable value (what
                  they fetch, less any further cost) and that value is taken
                  off the cost; the remainder goes to the main products (by
                  their sales value when every main product has one, else by
                  quantity). If the by-products are worth more than the whole
                  cost, they share the cost by NRV and the main products get
                  none. This is the standard accounting treatment.
    fixed         a fixed percentage per output, adding up to 100.

Loss and wastage carry no cost: the good output absorbs it, which is why the
cost per kg of output is higher than the cost per kg of input.

Allocations are rounded to paise and always add up exactly to the total: the
rounding difference goes to the main output with the largest share (or the
largest output when there is no main product with a share).
"""

from decimal import Decimal, ROUND_HALF_UP

from django.utils.translation import gettext as _

PHYSICAL = "physical"
SALES_VALUE = "sales_value"
NRV = "nrv"
FIXED = "fixed"
MAIN = "main"
BY = "by"

TWO = Decimal("0.01")
ZERO = Decimal("0")
HUNDRED = Decimal("100")


class CostingError(ValueError):
    """The chosen allocation cannot be applied to these outputs."""


def money(value):
    return Decimal(value or 0).quantize(TWO, rounding=ROUND_HALF_UP)


def _d(value):
    if value is None or value == "":
        return None
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _weights_physical(lines):
    weights = []
    for line in lines:
        qty = _d(line.get("base_qty"))
        if qty is None:
            raise CostingError(_("“%(name)s” is not measured in the same unit category as the other outputs, "
                                 "so the cost cannot be shared by quantity. Choose sales value or fixed "
                                 "percentages.") % {"name": line.get("name", "")})
        weights.append(qty)
    return weights


def _sales_values(lines, what):
    values = []
    for line in lines:
        value = _d(line.get("market_value"))
        if value is None or value < 0:
            raise CostingError(_("Enter the %(what)s per unit of “%(name)s”.") % {"what": what,
                                                                                  "name": line.get("name", "")})
        values.append(_d(line.get("qty") or 0) * value)
    return values


def _share(total, weights):
    """Split `total` in proportion to `weights` (full precision)."""
    whole = sum(weights, ZERO)
    if whole <= 0:
        raise CostingError(_("The outputs have nothing to share the cost by (all zero)."))
    return [total * w / whole for w in weights]


def _round_exact(total, raw, lines):
    """Round each share to paise; put the difference on the main / largest output."""
    rounded = [money(value) for value in raw]
    diff = money(total) - sum(rounded, ZERO)
    if diff and rounded:
        mains = [i for i, line in enumerate(lines) if line.get("role", MAIN) == MAIN and rounded[i] > 0]
        pool = mains or range(len(rounded))
        target = max(pool, key=lambda i: (rounded[i], -i))
        rounded[target] += diff
    return rounded


def allocate(total, lines, method):
    """
    Share `total` (rupees) among the output `lines`.

    Each line is a dict:
        name          for messages
        role          "main" or "by"
        qty           quantity in the product's rate unit (for sales value)
        base_qty      quantity in the balance base unit (kg), None if not comparable
        market_value  market value (NRV for by-products) per rate unit
        fixed_percent share of the cost for the fixed method

    Returns a list of Decimal amounts (paise), in the order of `lines`,
    adding up exactly to `total`.
    """
    total = money(total)
    if not lines:
        raise CostingError(_("Add at least one output."))
    if total == 0:
        return [ZERO.quantize(TWO) for _line in lines]

    if method == PHYSICAL:
        raw = _share(total, _weights_physical(lines))

    elif method == SALES_VALUE:
        raw = _share(total, _sales_values(lines, _("market value")))

    elif method == FIXED:
        percents = []
        for line in lines:
            percent = _d(line.get("fixed_percent"))
            if percent is None or percent < 0:
                raise CostingError(_("Enter the cost share % of “%(name)s”.") % {"name": line.get("name", "")})
            percents.append(percent)
        if sum(percents, ZERO) != HUNDRED:
            raise CostingError(_("The fixed percentages add up to %(sum)s%%; they must add up to 100%%.")
                               % {"sum": sum(percents, ZERO).normalize()})
        raw = [total * p / HUNDRED for p in percents]

    elif method == NRV:
        mains = [i for i, line in enumerate(lines) if line.get("role", MAIN) == MAIN]
        bys = [i for i, line in enumerate(lines) if line.get("role", MAIN) == BY]
        if not mains:
            raise CostingError(_("Mark at least one output as the main product for the NRV method."))
        by_values = dict(zip(bys, _sales_values([lines[i] for i in bys], _("net realisable value")))) if bys else {}
        by_total = sum(by_values.values(), ZERO)
        raw = [ZERO] * len(lines)
        if by_total >= total:
            for i, share in zip(bys, _share(total, [by_values[i] for i in bys])):
                raw[i] = share
        else:
            for i in bys:
                raw[i] = by_values[i]
            remainder = total - by_total
            main_lines = [lines[i] for i in mains]
            if all(_d(line.get("market_value")) for line in main_lines):
                weights = _sales_values(main_lines, _("market value"))
            elif all(line.get("base_qty") is not None for line in main_lines):
                weights = _weights_physical(main_lines)
            else:
                weights = [_d(line.get("qty") or 0) for line in main_lines]
            for i, share in zip(mains, _share(remainder, weights)):
                raw[i] = share
    else:
        raise CostingError(_("Unknown allocation method."))

    return _round_exact(total, raw, lines)


def per_unit(amount, qty, places="0.0001"):
    """Cost per unit, 4 decimals; 0 when there is no quantity."""
    qty = _d(qty) or ZERO
    if not qty:
        return ZERO.quantize(Decimal(places))
    return (Decimal(amount) / qty).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def percent(part, whole, places="0.01"):
    whole = _d(whole) or ZERO
    if not whole:
        return None
    return (Decimal(part) / whole * HUNDRED).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def balance(input_base, output_bases, wastage_base=ZERO):
    """
    Yield and loss in the balance unit (kg):

        output    = sum of outputs
        loss      = input - output           (processing loss + recorded wastage)
        unrecorded loss = loss - wastage
        yield %   = output / input x 100, per output and overall
    """
    input_base = _d(input_base) or ZERO
    outputs = [(_d(q) or ZERO) for q in output_bases]
    out_total = sum(outputs, ZERO)
    wastage = _d(wastage_base) or ZERO
    loss = input_base - out_total
    return {
        "input": input_base,
        "output": out_total,
        "wastage": wastage,
        "loss": loss,
        "unrecorded_loss": loss - wastage,
        "yield_percent": percent(out_total, input_base),
        "loss_percent": percent(loss, input_base),
        "wastage_percent": percent(wastage, input_base),
        "output_yields": [percent(q, input_base) for q in outputs],
    }
