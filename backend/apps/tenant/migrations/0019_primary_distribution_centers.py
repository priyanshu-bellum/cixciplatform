"""BR-REG-002 rollout: every existing vendor's onboarding address becomes its primary distribution center.

The address a CIXCI admin entered at vendor onboarding (JSON in Company.return_address) was
never listed under Distribution Centers. For each vendor with such an address and no primary
center yet: a center of that vendor with the same first address line is marked primary,
otherwise a primary center is created from the address. The center is linked to its own
country's region only when the vendor already has that region. No vendor is given a region,
no fee or buyer visibility changes. Writes one audit record with the counts. Idempotent: a
second run finds the primary centers and does nothing. Reverse: no-op.
"""
import json
import uuid

from django.db import migrations

EVENT = "tenant.distribution_center.onboarding_backfill"


def backfill(apps, schema_editor):
    from apps.tenant.country_regions import normalize_country_code
    Company = apps.get_model("tenant", "Company")
    Center = apps.get_model("tenant", "DistributionCenter")
    AuditRecord = apps.get_model("audit", "AuditRecord")
    counts = {"vendors": 0, "created": 0, "marked_primary": 0, "without_address": 0}
    for vendor in Company.objects.filter(company_type="vendor").iterator():
        counts["vendors"] += 1
        if Center.objects.filter(vendor_company=vendor, is_primary=True).exists():
            continue
        raw = (vendor.return_address or "").strip()
        try:
            address = json.loads(raw) if raw else {}
        except ValueError:
            address = {"address_line1": raw}
        line1 = str(address.get("address_line1") or "").strip() if isinstance(address, dict) else ""
        if not line1:
            counts["without_address"] += 1
            continue
        country = normalize_country_code(address.get("country_code") or address.get("country") or vendor.country_code) or ""
        same = Center.objects.filter(vendor_company=vendor, address_line1__iexact=line1[:255]).first()
        if same:
            same.is_primary = True
            same.save(update_fields=["is_primary"])
            counts["marked_primary"] += 1
            continue
        served = [country] if country and country in (vendor.approved_regions or []) else []
        Center.objects.create(
            vendor_company=vendor, is_primary=True, status="active",
            name=f"{vendor.display_name or vendor.name} Distribution Center"[:255],
            address_line1=line1[:255], address_line2=str(address.get("address_line2") or "").strip()[:255],
            city=str(address.get("city") or "").strip()[:100],
            state=str(address.get("region_code") or address.get("region") or address.get("state") or "").strip()[:50],
            zip_code=str(address.get("zip") or address.get("zip_code") or "").strip()[:20],
            country_code=country, region_code=country, served_regions=served,
            region_configuration_required=not served,
            contact_name=vendor.primary_contact_name or "", contact_email=vendor.primary_contact_email or "",
            contact_phone=vendor.phone_number or "",
        )
        counts["created"] += 1
    if counts["created"] or counts["marked_primary"]:
        AuditRecord.objects.create(event_code=EVENT, status="success", company_scope_reference=uuid.UUID(int=0),
            source_module="tenant", source_record_type="DistributionCenter", source_record_id=uuid.UUID(int=0),
            event_description=json.dumps(counts))


class Migration(migrations.Migration):

    dependencies = [
        ("tenant", "0018_region_setup"),
        ("audit", "0001_initial"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
