"""Remember the issues an admin resolved in Vendor Audit (BR-INT-010).

Additive field. The backfill reads earlier "review resolved" audit records, so items resolved
before this change do not return to review on the next sync: each issue code they carried is
recorded with no evidence, which the next sync accepts once and replaces with the current value.
"""
import json

from django.db import migrations, models

IDENTITY_FATAL = {"OFFER_ALREADY_MANAGED", "REQUIRED_FIELD", "REMOTE_ID_REQUIRED", "CONFLICTING_DUPLICATE",
    "CONFLICTING_SKU_IDENTITY", "SKU_CHANGE_REQUIRES_REVIEW", "BRAND_CHANGE_REQUIRES_REVIEW", "CATEGORY_MAPPING_CONFLICT"}


def backfill(apps, schema_editor):
    AuditRecord = apps.get_model("audit", "AuditRecord")
    VendorCatalogItem = apps.get_model("integration", "VendorCatalogItem")
    resolved = {}
    records = AuditRecord.objects.filter(event_code="catalog.vendor_audit.review_resolved").order_by("created_at")
    for description in records.values_list("event_description", flat=True).iterator():
        try:
            before = json.loads(description or "{}").get("before") or []
        except (ValueError, AttributeError):
            continue
        for row in before if isinstance(before, list) else []:
            if not isinstance(row, dict) or not row.get("source_id"):
                continue
            for issue in row.get("review_errors") or []:
                if isinstance(issue, dict) and issue.get("code") and issue.get("code") not in IDENTITY_FATAL:
                    resolved.setdefault(str(row["source_id"]), {})[f"{issue.get('code')}|{issue.get('field')}"] = None
    for item in VendorCatalogItem.objects.filter(pk__in=list(resolved)).only("id", "resolved_review"):
        item.resolved_review = {**resolved[str(item.pk)], **(item.resolved_review or {})}
        item.save(update_fields=["resolved_review"])


class Migration(migrations.Migration):

    dependencies = [
        ("integration", "0016_vendor_evidence"),
        ("audit", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="vendorcatalogitem",
            name="resolved_review",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
