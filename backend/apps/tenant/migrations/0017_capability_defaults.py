"""BR-TEN-006: buyer and vendor base access become company-level default capabilities.

Before this, check_access granted a fixed set of capabilities to every buyer and vendor user in
code. That set is now each company's defaults, so this migration (1) creates every cataloged
capability that had no row and (2) gives every existing buyer and vendor company its defaults,
so nobody loses access when the code fallback goes. Nothing is removed. Reverse: no-op.
"""
import json

from django.db import migrations


def seed(apps, schema_editor):
    from apps.tenant.capability_catalog import (CARRIER_BUYER_TYPES, CARRIER_DEFAULTS, BUYER_DEFAULTS, CATALOG_ENTRIES,
                                                VENDOR_DEFAULTS, module_of)
    Capability = apps.get_model("tenant", "Capability")
    Company = apps.get_model("tenant", "Company")
    existing = set(Capability.objects.values_list("code", flat=True))
    Capability.objects.bulk_create([Capability(code=code, module=module_of(code), description=values[1], is_active=True)
                                    for code, values in CATALOG_ENTRIES.items() if code not in existing])
    by_code = {cap.code: cap for cap in Capability.objects.all()}
    for company in Company.objects.filter(company_type__in=["buyer", "vendor"]).iterator():
        codes = list(VENDOR_DEFAULTS) if company.company_type == "vendor" else list(BUYER_DEFAULTS)
        if company.company_type == "buyer":
            try:
                buyer_type = (json.loads(company.external_id) or {}).get("buyer_type") if company.external_id else None
            except (ValueError, TypeError, AttributeError):
                buyer_type = None
            if buyer_type in CARRIER_BUYER_TYPES:
                codes += CARRIER_DEFAULTS
        company.capabilities.add(*[by_code[code] for code in codes if code in by_code])


class Migration(migrations.Migration):

    dependencies = [
        ("tenant", "0016_login_codes_passkeys"),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
