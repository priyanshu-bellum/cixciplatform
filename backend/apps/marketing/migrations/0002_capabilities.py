from django.db import migrations

DEFAULTS = ("marketing.studio.view", "marketing.studio.create")


def seed(apps, schema_editor):
    """Additive: the six Marketing Studio capabilities; buyer companies get view and create.
    The studio stays closed until a CIXCI admin switches it on (BR-MKT-001)."""
    from apps.tenant.capability_catalog import CATALOG_ENTRIES, module_of
    Capability = apps.get_model("tenant", "Capability")
    Company = apps.get_model("tenant", "Company")
    by_code = {}
    for code, values in CATALOG_ENTRIES.items():
        if module_of(code) == "marketing":
            by_code[code], _ = Capability.objects.get_or_create(
                code=code, defaults={"module": "marketing", "description": values[1], "is_active": True})
    for company in Company.objects.filter(company_type="buyer").iterator():
        company.capabilities.add(*[by_code[code] for code in DEFAULTS if code in by_code])


def unseed(apps, schema_editor):
    apps.get_model("tenant", "Capability").objects.filter(module="marketing").delete()


class Migration(migrations.Migration):
    dependencies = [("marketing", "0001_initial"), ("tenant", "0017_capability_defaults")]
    operations = [migrations.RunPython(seed, unseed)]
