"""Download the vendor images that products should have and do not hold yet.

    python manage.py fetch_missing_vendor_images                      # report only, per vendor
    python manage.py fetch_missing_vendor_images --apply              # download until nothing is missing
    python manage.py fetch_missing_vendor_images --apply --vendor "Balaji Wireless" --batch 50

Uses the same rule and code as the hourly job (retry_missing_vendor_images): the image URLs
come from the stored feed rows (no vendor API call), a product only gains the images it does
not hold yet, nothing is removed or reordered, and a file already stored is not stored twice.
With --apply the 6-hour wait between attempts is skipped; each product is tried once per run,
so an image that cannot be downloaded (404, timeout) does not loop. Safe to stop and run again.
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
