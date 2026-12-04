from django.db import migrations


def forwards(apps, schema_editor):
    """
    Every existing company gets the default unit categories (Weight, Volume,
    Count, Length, Pack) with its units placed in them and their conversion
    factors (quintal = 100 kg...), the new default units (gram, ml, dozen,
    metre), and a default "Main" warehouse. Units the app does not recognise
    stay without a category, factor 1, for the owner to place.
    """
    from core.services.catalog import DEFAULT_UNITS, seed_unit_categories

    Company = apps.get_model("core", "Company")
    Unit = apps.get_model("core", "Unit")
    UnitCategory = apps.get_model("core", "UnitCategory")
    Warehouse = apps.get_model("core", "Warehouse")

    for company in Company.objects.all():
        for name, symbol, allow_decimal in DEFAULT_UNITS:
            if not Unit.objects.filter(company=company, name__iexact=name).exists() and not Unit.objects.filter(
                company=company, symbol__iexact=symbol,
            ).exists():
                Unit.objects.create(company=company, name=name, symbol=symbol, allow_decimal=allow_decimal)
        seed_unit_categories(company, Unit, UnitCategory)

        if not Warehouse.objects.filter(company=company, is_default=True).exists():
            warehouse, _ = Warehouse.objects.get_or_create(company=company, name="Main")
            warehouse.is_default = True
            warehouse.is_active = True
            warehouse.save(update_fields=["is_default", "is_active"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0018_units_warehouses_production_stock"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
