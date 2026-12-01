"""Spell device models in product names the way the Device Catalog does.

"Galaxy S25 Plus" becomes "Galaxy S25+" only because the Device Catalog
names that model "Galaxy S25+"; models officially written with the word
(iPhone 16 Plus) are untouched. Admin-corrected names (name_override) are
never changed. Dry-run unless --commit.

  python manage.py fix_device_spelling --vendor <vendor uuid>
  python manage.py fix_device_spelling --vendor <vendor uuid> --commit
"""
import json
import uuid

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.catalog.models import Product
from apps.catalog.normalization import canonical_device_spelling, plus_spelling_patterns


class Command(BaseCommand):
    help = "Correct 'Plus' spellings of Device Catalog models written with '+' in product names."

    def add_arguments(self, parser):
        parser.add_argument("--vendor", type=uuid.UUID, required=True, help="vendor_company_reference UUID")
        parser.add_argument("--commit", action="store_true", help="Apply the changes (default: dry-run)")

    def handle(self, *args, **options):
        from apps.audit.models import AuditRecord
        from apps.devices.models import Device
        patterns = plus_spelling_patterns(Device.objects.filter(name__contains="+").values_list("name", flat=True))
        products = Product.objects.filter(vendor_company_reference=options["vendor"], name_override__isnull=True).only("id", "name", "sku")
        changes = []
        for product in products.iterator(chunk_size=500):
            new_name = canonical_device_spelling(product.name, patterns)
            if new_name != product.name:
                changes.append((product, new_name))
                self.stdout.write(f"  {product.sku}: {product.name!r} -> {new_name!r}")
        if not options["commit"]:
            self.stdout.write(self.style.SUCCESS(f"[DRY RUN] {len(changes)} product names would change. Re-run with --commit."))
            return
        with transaction.atomic():
            for product, new_name in changes:
                Product.objects.filter(pk=product.pk).update(name=new_name, needs_buyer_sync=True)
                AuditRecord.objects.create(event_code="catalog.product.name_device_spelling", status="success",
                    event_description=json.dumps({"sku": product.sku, "before": product.name, "after": new_name}),
                    service_trigger_reference="fix_device_spelling", company_scope_reference=options["vendor"],
                    source_module="catalog", source_record_type="Product", source_record_id=product.pk)
        self.stdout.write(self.style.SUCCESS(f"Updated {len(changes)} product names."))
