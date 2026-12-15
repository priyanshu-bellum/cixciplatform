from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive: the devices a buyer add job adds its products for (BR-EXP-002)."""

    dependencies = [
        ("catalog", "0053_vendor_name_additional_devices"),
    ]

    operations = [
        migrations.AddField(
            model_name="buyerproductexportjob",
            name="device_references",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
