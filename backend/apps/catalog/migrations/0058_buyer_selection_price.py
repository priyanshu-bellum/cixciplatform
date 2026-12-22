from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive: the buyer's price when a product was chosen (selection drawer warnings)."""

    dependencies = [
        ("catalog", "0057_universal_connector_rule"),
    ]

    operations = [
        migrations.AddField(
            model_name="buyerselectionitem",
            name="price_at_add",
            field=models.DecimalField(blank=True, decimal_places=4, max_digits=12, null=True),
        ),
    ]
