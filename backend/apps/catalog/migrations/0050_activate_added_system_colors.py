from django.db import migrations


def activate(apps, schema_editor):
    # Colors added after 0023 were saved with the model default "setup_required",
    # which hid them from Vendor Audit's color mapping. A color has no setup step.
    DynamicDropdownConfig = apps.get_model("catalog", "DynamicDropdownConfig")
    DynamicDropdownConfig.objects.filter(field_name="system_color", status="setup_required").update(status="active")


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0049_product_field_overrides"),
    ]

    operations = [
        migrations.RunPython(activate, migrations.RunPython.noop),
    ]
