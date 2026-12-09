"""One-time backfill for BR-MED-002: Active products that have no image become Drafts.

Lists the products by default; pass --apply to change them. A product an admin
activated without an image (audit event catalog.product.activated_without_image)
is left Active.
"""
from django.core.management.base import BaseCommand

from apps.audit.models import AuditRecord
from apps.catalog.models import Product
from apps.catalog.services import ACTIVATED_WITHOUT_IMAGE, draft_products_without_image


class Command(BaseCommand):
    help = "Move Active products without a primary image to Draft (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Change the products; without it they are only listed.")
        parser.add_argument("--vendor", help="Only this vendor company id.")

    def handle(self, *args, **options):
        kept = AuditRecord.objects.filter(event_code=ACTIVATED_WITHOUT_IMAGE, source_record_id__isnull=False
                                          ).values_list("source_record_id", flat=True)
        products = Product.objects.filter(status="active", primary_image_reference__isnull=True).exclude(pk__in=kept)
        if options["vendor"]:
            products = products.filter(vendor_company_reference=options["vendor"])
        rows = list(products.order_by("vendor_company_reference", "sku").values_list("pk", "vendor_company_reference", "sku"))
        for _, vendor_id, sku in rows:
            self.stdout.write(f"{vendor_id} {sku}")
        if not options["apply"]:
            self.stdout.write(f"{len(rows)} Active product(s) without an image. Dry run: nothing changed.")
            return
        changed = 0
        for start in range(0, len(rows), 500):
            changed += len(draft_products_without_image([row[0] for row in rows[start:start + 500]], "backfill"))
        self.stdout.write(self.style.SUCCESS(f"{changed} product(s) moved to Draft."))
