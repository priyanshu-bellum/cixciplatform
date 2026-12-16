"""BR-DEV-010 rollout baseline: every existing Phone, Tablet and Smartwatch is GLOBAL.

Explicit and verifiable, whatever the lifecycle state and even when the name carries a carrier
brand: any carrier-specific classification is a later, deliberate CIXCI admin edit. Writes one
audit record with the counts per device type (updated rows, remaining invalid scopes, which must
be zero). Idempotent: a second run changes nothing and writes no second record. Device IDs, My
Devices rows, compatibility mappings, orders and exports are not touched. Reverse: no-op (the
field itself is removed by reversing 0007).
"""
import json
import uuid

from django.db import migrations
from django.db.models import Count

EVENT = "devices.market_scope.global_baseline"


def baseline(apps, schema_editor):
    Device = apps.get_model("devices", "Device")
    AuditRecord = apps.get_model("audit", "AuditRecord")
    if AuditRecord.objects.filter(event_code=EVENT).exists():
        return
    def by_type(rows):
        return {row["device_type__name"] or "Unknown": row["n"] for row in rows.values("device_type__name").annotate(n=Count("id"))}
    invalid = Device.objects.exclude(market_scope__in=["GLOBAL", "CARRIER_BUYER_SPECIFIC"])
    before = {"total": Device.objects.count(), "by_type": by_type(Device.objects.all()),
              "global": Device.objects.filter(market_scope="GLOBAL").count(), "invalid": invalid.count()}
    updated = Device.objects.exclude(market_scope="GLOBAL").update(market_scope="GLOBAL", market_owner=None)
    after = {"global": Device.objects.filter(market_scope="GLOBAL").count(), "by_type": by_type(Device.objects.filter(market_scope="GLOBAL")),
             "invalid": Device.objects.exclude(market_scope__in=["GLOBAL", "CARRIER_BUYER_SPECIFIC"]).count()}
    AuditRecord.objects.create(event_code=EVENT, status="success", company_scope_reference=uuid.UUID(int=0),
        source_module="devices", source_record_type="Device", source_record_id=uuid.UUID(int=0),
        event_description=json.dumps({"before": before, "updated_rows": updated, "after": after}))


class Migration(migrations.Migration):

    dependencies = [
        ("devices", "0007_device_market_scope"),
        ("audit", "0001_initial"),
    ]

    operations = [migrations.RunPython(baseline, migrations.RunPython.noop)]
