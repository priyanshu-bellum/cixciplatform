"""BR-EXP-002 follow-up: products added before the per-device rule are recorded for every device they fit.

Before catalog 0054 an add recorded one row (the device in view, or none) while the buyer's storefront
read sent every portfolio device the product fits. Since the rule, compatibility and "Product Added"
follow the recorded devices, so such a product lost the other devices and showed as not added for
them (client: CL-VLT-IPH18PMX-OR etc., added for iPhone 18 Pro Max, not marked for 17 Pro Max).

For each buyer entity and product with a row from before 0054 was applied, add a row for each active
accessory-support My Devices device the product currently fits, dated like the earliest row. Additive
and idempotent: existing rows are kept, a second run adds nothing and writes no second audit record.
Reverse: no-op.
"""
import json
import uuid

from django.db import migrations
from django.db.models import Q
from django.utils import timezone

EVENT = "catalog.export.pre_rule_added_devices"


def backfill(apps, schema_editor):
    from django.db.migrations.recorder import MigrationRecorder
    alias = schema_editor.connection.alias
    AuditRecord = apps.get_model("audit", "AuditRecord")
    if AuditRecord.objects.using(alias).filter(event_code=EVENT).exists():
        return
    cutoff = MigrationRecorder.Migration.objects.using(alias).filter(
        app="catalog", name="0054_export_job_device_references").values_list("applied", flat=True).first()
    if cutoff is None:
        return
    Row = apps.get_model("catalog", "BuyerProductExportDate")
    Assertion = apps.get_model("catalog", "ProductCompatibilityAssertion")
    Reference = apps.get_model("devices", "BuyerDevicePortfolioReference")
    Device = apps.get_model("devices", "Device")

    earliest = {}
    for row in Row.objects.using(alias).filter(exported_at__lt=cutoff).order_by("exported_at").values(
            "company_scope_reference", "buyer_entity_reference", "product_id", "buyer_reference", "exported_at"):
        key = (row["company_scope_reference"], row["buyer_entity_reference"])
        earliest.setdefault(key, {}).setdefault(row["product_id"], (row["buyer_reference"], row["exported_at"]))

    usable = set(Device.objects.using(alias).filter(
        device_type__status="active", device_type__is_active=True, lifecycle_status="available",
    ).filter(Q(launch_date__lte=timezone.localdate()) | Q(launch_date__isnull=True)).values_list("id", flat=True))
    created, entities = 0, 0
    for (company_id, entity_id), products in earliest.items():
        portfolio = set(Reference.objects.using(alias).filter(
            company_scope_reference=company_id, buyer_entity_reference=entity_id, active_flag=True,
            portfolio_use="ACCESSORY_SUPPORT").values_list("device_id", flat=True)) & usable
        if not portfolio:
            continue
        have = set(Row.objects.using(alias).filter(company_scope_reference=company_id, buyer_entity_reference=entity_id,
            product_id__in=list(products), device_reference__isnull=False).values_list("product_id", "device_reference"))
        missing = []
        for product_id, device_id in Assertion.objects.using(alias).filter(
                product_id__in=list(products), device_reference__in=list(portfolio), is_compatible=True,
                is_excluded=False).values_list("product_id", "device_reference").distinct():
            if (product_id, device_id) in have:
                continue
            have.add((product_id, device_id))
            buyer_id, exported_at = products[product_id]
            missing.append(Row(company_scope_reference=company_id, buyer_entity_reference=entity_id, buyer_reference=buyer_id,
                               product_id=product_id, device_reference=device_id, exported_at=exported_at))
        if missing:
            Row.objects.using(alias).bulk_create(missing, ignore_conflicts=True)
            created += len(missing)
            entities += 1
    AuditRecord.objects.using(alias).create(event_code=EVENT, status="success", company_scope_reference=uuid.UUID(int=0),
        source_module="catalog", source_record_type="BuyerProductExportDate", source_record_id=uuid.UUID(int=0),
        event_description=json.dumps({"cutoff": cutoff.isoformat(), "entities": entities, "rows_added": created,
                                      "products_before_rule": sum(len(products) for products in earliest.values())}))


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0054_export_job_device_references"),
        ("devices", "0008_market_scope_global_baseline"),
        ("audit", "0001_initial"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
