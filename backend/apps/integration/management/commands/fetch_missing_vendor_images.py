"""Download the vendor images that products should have and do not hold yet.

    python manage.py fetch_missing_vendor_images                      # report only, per vendor
    python manage.py fetch_missing_vendor_images --apply              # download until nothing is missing
    python manage.py fetch_missing_vendor_images --apply --vendor "Balaji Wireless" --batch 50
    python manage.py fetch_missing_vendor_images --check-files            # count images whose file is gone
    python manage.py fetch_missing_vendor_images --check-files --apply    # put those files back

Uses the same rule and code as the hourly job (retry_missing_vendor_images): the image URLs
come from the stored feed rows (no vendor API call), a product only gains the images it does
not hold yet, nothing is removed or reordered, and a file already stored is not stored twice.
With --apply the 6-hour wait between attempts is skipped; each product is tried once per run,
so an image that cannot be downloaded (404, timeout) does not loop. Safe to stop and run again.

--check-files also checks every ready image of the vendor's products in storage (one storage
call per image). An image whose record exists but whose file is gone shows a placeholder; with
--apply its file is written again under the same key (from MEDIA_ROOT when the file is still on
the server's disk, otherwise downloaded again from the image's feed URL), so every link to it
keeps working. It also removes duplicate links (full and short form of the same image) from the
product's image list, keeping the order.
"""
import time

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Report or download vendor images that products are still missing."

    def add_arguments(self, parser):
        parser.add_argument("--vendor", help="Vendor company name (exact, case-insensitive)")
        parser.add_argument("--apply", action="store_true", help="Download the missing images")
        parser.add_argument("--batch", type=int, default=100, help="Products per round (default 100)")
        parser.add_argument("--max-products", type=int, default=0, help="Stop after this many products (0 = all)")
        parser.add_argument("--check-files", action="store_true",
                            help="Also find (and with --apply restore) images whose stored file is missing")

    def handle(self, *args, **options):
        from apps.integration.catalog_sync import missing_vendor_images_report, retry_missing_vendor_images
        vendor_id = None
        if options["vendor"]:
            from apps.tenant.models import Company
            matches = list(Company.objects.filter(name__iexact=options["vendor"].strip(), company_type="vendor"))
            if len(matches) != 1:
                raise CommandError(f"Expected one vendor named {options['vendor']!r}, found {len(matches)}.")
            vendor_id = matches[0].id

        self._report("Before", missing_vendor_images_report(vendor_id))
        if options["check_files"]:
            self._check_files(vendor_id, options["apply"], max(1, min(options["batch"], 500)))
        if not options["apply"]:
            self.stdout.write(self.style.WARNING("Report only. Add --apply to download the missing images."))
            return

        tried, rounds, start = set(), 0, time.monotonic()
        batch = max(1, min(options["batch"], 500))
        while True:
            if options["max_products"] and len(tried) >= options["max_products"]:
                break
            result = retry_missing_vendor_images(limit=batch, vendor_company_id=vendor_id, ignore_backoff=True, skip=tried)
            if not result["attempted"]:
                break
            rounds += 1
            self.stdout.write(f"Round {rounds}: {result['attempted']} products tried, {result['linked']} have a primary "
                              f"image; {len(tried)} tried so far ({int(time.monotonic() - start)} s)")
            self.stdout.flush()
        self._report("After", missing_vendor_images_report(vendor_id))
        self.stdout.write(self.style.SUCCESS(f"Done: {len(tried)} products tried in {int(time.monotonic() - start)} s. "
                                             "Images still missing could not be downloaded (see the vendor's URLs)."))

    def _report(self, label, report):
        if not report:
            self.stdout.write(f"{label}: no listed vendor products.")
            return
        self.stdout.write(f"{label}:")
        for vendor, row in sorted(report.items()):
            self.stdout.write(f"  {vendor}: {row['products']} products, {row['no_primary_image']} without a main image, "
                              f"{row['products_missing_images']} missing images ({row['images_missing']} image files), "
                              f"{row['no_feed_images']} with no image in the feed")

    def _check_files(self, vendor_id, apply, batch):
        """Count, and with apply restore, ready vendor images whose file is not in storage."""
        import os
        from django.conf import settings
        from apps.catalog.models import Product
        from apps.integration.catalog_media import file_is_stored, prefetch_vendor_images, store_file
        from apps.media.models import MediaAsset
        products = Product.objects.exclude(vendor_company_reference=None)
        if vendor_id:
            products = products.filter(vendor_company_reference=vendor_id)
        assets = (MediaAsset.objects.filter(owner_record_id__in=products.values("id"), status="ready")
                  .exclude(storage_key="").order_by("owner_record_id", "created_at")
                  .values_list("id", "storage_key", "source_urls"))
        checked, missing, restored, failed = 0, [], 0, []
        start = time.monotonic()
        for asset_id, key, sources in assets.iterator(chunk_size=500):
            checked += 1
            if not file_is_stored(key):
                missing.append((asset_id, key, sources or []))
            if checked % 500 == 0:
                self.stdout.write(f"  checked {checked} images, {len(missing)} files missing ({int(time.monotonic() - start)} s)")
                self.stdout.flush()
        self.stdout.write(f"Files: {checked} ready images checked, {len(missing)} have no file in storage.")
        if apply and missing:
            media_root = getattr(settings, "MEDIA_ROOT", "") or ""
            for offset in range(0, len(missing), batch):
                rows = missing[offset:offset + batch]
                local = {}
                for asset_id, key, _ in rows:
                    path = os.path.join(media_root, key) if media_root else ""
                    if path and os.path.isfile(path):
                        with open(path, "rb") as handle:
                            local[asset_id] = handle.read()
                fetched = prefetch_vendor_images(sources[0] for asset_id, _, sources in rows if asset_id not in local and sources)
                for asset_id, key, sources in rows:
                    data = local.get(asset_id)
                    if data is None and sources:
                        result = fetched.get(sources[0])
                        data = None if isinstance(result, Exception) or result is None else result[0]
                    if data and store_file(key, data) == key:
                        restored += 1
                    else:
                        failed.append(key)
                self.stdout.write(f"  restored {restored} of {len(missing)} files ({int(time.monotonic() - start)} s)")
                self.stdout.flush()
            self.stdout.write(f"Files restored: {restored}; could not restore: {len(failed)}")
            for key in failed[:20]:
                self.stdout.write(f"  {key}")
        cleaned = self._dedupe_references(products, apply)
        self.stdout.write(f"Products with duplicate image links: {cleaned}" + (" (cleaned)" if apply else ""))

    @staticmethod
    def _dedupe_references(products, apply):
        """Drop repeated links to the same image (full URL and short path), keeping the first position."""
        from urllib.parse import urlparse
        from apps.catalog.models import Product
        changed = 0
        for product_id, references in products.exclude(media_references=None).values_list("id", "media_references").iterator(chunk_size=500):
            if not isinstance(references, list):
                continue
            seen, kept = set(), []
            for reference in references:
                key = urlparse(reference).path if isinstance(reference, str) else reference
                if key in seen:
                    continue
                seen.add(key)
                kept.append(reference)
            if len(kept) != len(references):
                changed += 1
                if apply:
                    Product.objects.filter(pk=product_id).update(media_references=kept)
        return changed
