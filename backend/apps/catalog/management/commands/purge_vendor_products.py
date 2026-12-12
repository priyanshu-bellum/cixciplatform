"""Delete every product of one vendor, with its images (database rows and stored files).

    python manage.py purge_vendor_products --vendor cellhelmet            # dry run: counts, then rollback
    python manage.py purge_vendor_products --vendor cellhelmet --apply    # delete

Dry run performs every database delete inside a transaction and rolls it back, so it proves
the real run will not be blocked; no file is touched. With --apply the rows are deleted in one
transaction and the image files are removed from storage (GCS on test/live) only after commit.

Kept on purpose: the vendor company, its users and connections; orders, purchase orders,
invoices and export history (they keep their own snapshots of SKU, name and price); audit
records. Products named on a purchase order or invoice are skipped unless --include-ordered.
A scheduled catalog sync for the vendor would import the products again, so --apply turns the
vendor's sync schedule off unless --keep-sync.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q


class DryRun(Exception):
    pass


class Command(BaseCommand):
    help = "Delete all products of one vendor and their images (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--vendor", required=True, help="Vendor company name (exact, case-insensitive) or id")
        parser.add_argument("--apply", action="store_true", help="Delete for real")
        parser.add_argument("--include-ordered", action="store_true",
                            help="Also delete products named on a purchase order or invoice")
        parser.add_argument("--keep-sync", action="store_true", help="Leave the vendor's catalog sync schedule on")
        parser.add_argument("--keep-files", action="store_true", help="Delete database rows but keep stored image files")

    def handle(self, *args, **options):
        from apps.catalog.models import Product
        from apps.tenant.models import Company

        vendor = self._vendor(Company, options["vendor"])
        products = Product.objects.filter(vendor_company_reference=vendor.id)
        ordered = self._ordered_ids(products)
        if ordered and not options["include_ordered"]:
            products = products.exclude(id__in=ordered)
        ids = list(products.values_list("id", flat=True))
        self.stdout.write(f"Vendor: {vendor.name} ({vendor.id})")
        self.stdout.write(f"Products to delete: {len(ids)}; on a purchase order/invoice: {len(ordered)} "
                          f"({'included' if options['include_ordered'] else 'skipped'})")
        if not ids:
            return

        files = []
        try:
            with transaction.atomic():
                counts, files = self._delete(vendor, ids, options)
                for label, count in counts.items():
                    self.stdout.write(f"  {label}: {count}")
                if not options["apply"]:
                    raise DryRun()
        except DryRun:
            self.stdout.write(self.style.WARNING(
                f"DRY RUN: nothing deleted ({len(files)} stored files would be removed). Add --apply to delete."))
            return

        if options["keep_files"]:
            self.stdout.write(f"Stored files kept: {len(files)}")
        else:
            removed, failed = self._remove_files(files)
            self.stdout.write(f"Stored files removed: {removed}; could not remove: {len(failed)}")
            for key in failed[:20]:
                self.stdout.write(f"  {key}")
        self.stdout.write(self.style.SUCCESS(f"Deleted {len(ids)} products of {vendor.name}."))

    def _vendor(self, Company, value):
        query = Q(name__iexact=value)
        try:
            import uuid
            query |= Q(id=uuid.UUID(str(value)))
        except ValueError:
            pass
        matches = list(Company.objects.filter(query, company_type="vendor"))
        if len(matches) != 1:
            raise CommandError(f"Expected one vendor named {value!r}, found {len(matches)}.")
        return matches[0]

    def _ordered_ids(self, products):
        from apps.invoicing.models import InvoiceLine
        from apps.procurement.models import PurchaseOrderLine
        ids = products.values("id")
        return set(PurchaseOrderLine.objects.filter(product_reference__in=ids).values_list("product_reference", flat=True)) | set(
            InvoiceLine.objects.filter(source_product_reference__in=ids).values_list("source_product_reference", flat=True))

    def _delete(self, vendor, ids, options):
        from apps.catalog.models import (BuyerExportMapping, BuyerScopedCompatibilityProjection, Product,
                                         ProductCompatibilityAssertion, VendorDeviceMapping)
        from apps.catalog.services import log_catalog_audit
        from apps.integration.models import VendorCatalogConnection, VendorCatalogItem
        from apps.media.models import MediaAsset, MediaAssetVersion, Rendition, UploadSession

        counts = {}
        id_set = {str(i) for i in ids}
        products = Product.objects.filter(id__in=ids)

        # Images owned by these products, or used as their primary image, unless another product still uses one.
        assets = MediaAsset.objects.filter(Q(owner_record_id__in=ids) | Q(id__in=products.exclude(
            primary_image_reference=None).values("primary_image_reference")))
        assets = assets.exclude(id__in=Product.objects.exclude(id__in=ids).exclude(
            primary_image_reference=None).values("primary_image_reference"))
        asset_ids = list(assets.values_list("id", flat=True))
        keys = set(MediaAsset.objects.filter(id__in=asset_ids).exclude(storage_key="").values_list("storage_key", flat=True))
        keys |= set(Rendition.objects.filter(asset_id__in=asset_ids).exclude(storage_key="").values_list("storage_key", flat=True))
        keys |= set(MediaAssetVersion.objects.filter(asset_id__in=asset_ids).exclude(storage_key="").values_list("storage_key", flat=True))

        for sku, product_id in products.values_list("sku", "id"):
            log_catalog_audit("CATALOG_PRODUCT_PURGED", f"Product {sku} of vendor {vendor.name} deleted with its images "
                              "(purge_vendor_products).", product_id, None)

        counts["compatibility rows"] = ProductCompatibilityAssertion.objects.filter(product_id__in=ids).delete()[0]
        counts["buyer export mappings"] = BuyerExportMapping.objects.filter(product_id__in=ids).delete()[0]
        counts["vendor feed items unlinked"] = VendorCatalogItem.objects.filter(product_id__in=ids).update(product=None)
        counts["buyer projections updated"] = self._drop_ids(
            BuyerScopedCompatibilityProjection, ("compatible_product_ids", "incompatible_product_ids"), id_set)
        counts["vendor device mappings updated"] = self._drop_ids(VendorDeviceMapping, ("product_ids",), id_set)
        counts["products (with cascaded rows)"] = products.delete()[0]
        counts["image renditions"] = Rendition.objects.filter(asset_id__in=asset_ids).delete()[0]
        counts["image versions"] = MediaAssetVersion.objects.filter(asset_id__in=asset_ids).delete()[0]
        counts["upload sessions"] = UploadSession.objects.filter(asset_id__in=asset_ids).delete()[0]
        counts["images"] = MediaAsset.objects.filter(id__in=asset_ids).delete()[0]

        # A file is removed only when no remaining image row still points at it.
        still_used = set(MediaAsset.objects.filter(storage_key__in=keys).values_list("storage_key", flat=True)) | set(
            Rendition.objects.filter(storage_key__in=keys).values_list("storage_key", flat=True))
        files = sorted(keys - still_used)

        if options["apply"] and not options["keep_sync"]:
            counts["catalog sync schedules turned off"] = VendorCatalogConnection.objects.filter(
                vendor_company=vendor, schedule_enabled=True).update(schedule_enabled=False)
        return counts, files

    @staticmethod
    def _drop_ids(model, fields, id_set):
        changed = 0
        for row in model.objects.all().iterator():
            dirty = []
            for field in fields:
                values = getattr(row, field) or []
                kept = [value for value in values if str(value) not in id_set]
                if len(kept) != len(values):
                    setattr(row, field, kept)
                    dirty.append(field)
            if dirty:
                row.save(update_fields=dirty)
                changed += 1
        return changed

    @staticmethod
    def _remove_files(keys):
        from django.core.files.storage import default_storage
        removed, failed = 0, []
        for key in keys:
            try:
                if default_storage.exists(key):
                    default_storage.delete(key)
                removed += 1
            except Exception:  # one unreadable file must not stop the rest
                failed.append(key)
        return removed, failed
