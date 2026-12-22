"""CIXCI admin rule, 2026-12-22: a Universal product that states its connector or features in a feature category
(e.g. a wired Lightning headphone) fits only the devices matching them. Re-matches those products once, through
the same reconciliation every save uses, so live mappings follow the rule at deploy. Products that state no
connector keep their Universal scope. Writes one audit record with the counts. Reverse: no-op."""
import json
import logging
import uuid

from django.db import migrations

EVENT = "catalog.compatibility.universal_connector_rule"


def rematch(apps, schema_editor):
    AuditRecord = apps.get_model("audit", "AuditRecord")
    if AuditRecord.objects.filter(event_code=EVENT).exists():
        return
    # The live reconciliation code (not historical models): the rule lives there.
    from apps.catalog.compatibility_engine import declares_features, reconcile_product_compatibility
    from apps.catalog.models import DynamicDropdownConfig, Product, ProductCompatibilityAssertion
    from apps.catalog.services import invalidate_buyer_projection_cache
    configs = {config.value: config for config in DynamicDropdownConfig.objects.filter(field_name="product_category")}
    products = [product for product in Product.objects.filter(compatibility_mode="universal_device_type")
                if declares_features(product, configs.get(product.product_category))]
    before = after = failed = 0
    for product in products:
        before += ProductCompatibilityAssertion.objects.filter(product=product, is_compatible=True).count()
        try:
            reconcile_product_compatibility(product, None, "Universal connector rule")
        except Exception:
            failed += 1
            logging.getLogger("apps.catalog").exception("Re-match failed for product %s", product.pk)
        after += ProductCompatibilityAssertion.objects.filter(product=product, is_compatible=True).count()
    if products:
        invalidate_buyer_projection_cache("universal_connector_rule")
    AuditRecord.objects.create(event_code=EVENT, status="success" if not failed else "partial", company_scope_reference=uuid.UUID(int=0),
        source_module="catalog", source_record_type="Product", source_record_id=uuid.UUID(int=0),
        event_description=json.dumps({"products": len(products), "compatible_before": before, "compatible_after": after, "failed": failed}))


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0056_buyer_selection_item"),
        ("audit", "0001_initial"),
    ]

    operations = [migrations.RunPython(rematch, migrations.RunPython.noop)]
