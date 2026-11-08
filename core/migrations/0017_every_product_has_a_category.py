from django.db import migrations


def forwards(apps, schema_editor):
    """Every product needs a category now: put the ones without one in "General"."""
    Product = apps.get_model("core", "Product")
    ProductCategory = apps.get_model("core", "ProductCategory")
    Unit = apps.get_model("core", "Unit")

    for company_id in set(Product.objects.filter(category__isnull=True).values_list("company_id", flat=True)):
        general, _ = ProductCategory.objects.get_or_create(company_id=company_id, name="General")
        Product.objects.filter(company_id=company_id, category__isnull=True).update(category=general)

    # And a unit: products still without one are counted in pieces.
    for company_id in set(Product.objects.filter(unit__isnull=True).values_list("company_id", flat=True)):
        piece = Unit.objects.filter(company_id=company_id, name="Piece").first()
        if piece is None:
            piece = Unit.objects.create(company_id=company_id, name="Piece", symbol="pcs", allow_decimal=False)
        Product.objects.filter(company_id=company_id, unit__isnull=True).update(unit=piece)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0016_trading_rules_schemes_numbering"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
