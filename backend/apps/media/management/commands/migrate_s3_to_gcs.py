"""
Migrate media assets from S3 to GCS.

Downloads images via the public S3 URL and uploads them to the GCS bucket,
then updates each MediaAsset.storage_provider from "s3" to "gcs".

Usage:
    python manage.py migrate_s3_to_gcs --dry-run          # preview
    python manage.py migrate_s3_to_gcs                     # execute
    python manage.py migrate_s3_to_gcs --batch-size 50     # smaller batches
"""
import logging
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.media.models import MediaAsset

logger = logging.getLogger("apps.media")


class Command(BaseCommand):
    help = "Copy media assets from S3 to GCS and update storage_provider."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Preview without copying or updating.")
        parser.add_argument("--batch-size", type=int, default=100, help="Assets per batch (default 100).")
        parser.add_argument("--skip-existing", action="store_true", default=True,
                            help="Skip assets already present in GCS (default True).")

    def handle(self, **options):
        dry_run = options["dry_run"]
        batch_size = options["batch_size"]
        skip_existing = options["skip_existing"]

        bucket_name = getattr(settings, "GS_BUCKET_NAME", None)
        if not bucket_name:
            raise CommandError("GS_BUCKET_NAME not configured. Set USE_GCS=True and GS_BUCKET_NAME in .env.")

        s3_bucket = getattr(settings, "AWS_STORAGE_BUCKET_NAME", None) or "cixci-accessory-images"
        s3_region = getattr(settings, "AWS_S3_REGION_NAME", "us-west-2")
        s3_base_url = f"https://{s3_bucket}.s3.{s3_region}.amazonaws.com"

        assets = MediaAsset.objects.filter(storage_provider="s3").exclude(storage_key="").order_by("created_at")
        total = assets.count()
        if not total:
            self.stdout.write("No S3 assets to migrate.")
            return

        self.stdout.write(f"Found {total} S3 assets to migrate → gs://{bucket_name}")
        self.stdout.write(f"Source: {s3_base_url}")
        if dry_run:
            self.stdout.write("[DRY RUN] No changes will be made.\n")
            for asset in assets[:20]:
                self.stdout.write(f"  Would copy: {asset.storage_key} ({asset.file_size_bytes or '?'} bytes)")
            if total > 20:
                self.stdout.write(f"  ... and {total - 20} more")
            return

        from apps.shared_api import get_gcs_client
        gcs_client = get_gcs_client()
        gcs_bucket = gcs_client.bucket(bucket_name)

        copied = 0
        skipped = 0
        errors = 0
        for i, asset in enumerate(assets.iterator(chunk_size=batch_size)):
            key = asset.storage_key
            try:
                if skip_existing:
                    blob = gcs_bucket.blob(key)
                    if blob.exists():
                        asset.storage_provider = "gcs"
                        asset.save(update_fields=["storage_provider"])
                        skipped += 1
                        continue

                url = f"{s3_base_url}/{key}"
                req = Request(url, headers={"User-Agent": "cixci-migration/1.0"})
                resp = urlopen(req, timeout=30)
                data = resp.read()
                content_type = resp.headers.get("Content-Type", asset.mime_type or "application/octet-stream")

                blob = gcs_bucket.blob(key)
                blob.upload_from_string(data, content_type=content_type)

                asset.storage_provider = "gcs"
                asset.save(update_fields=["storage_provider"])
                copied += 1

                if (i + 1) % 25 == 0:
                    self.stdout.write(f"  Progress: {i + 1}/{total} (copied {copied}, skipped {skipped}, errors {errors})")

            except HTTPError as e:
                if e.code == 404:
                    logger.warning(f"S3 file not found (404), skipping: {key}")
                    skipped += 1
                else:
                    logger.error(f"HTTP {e.code} for {key}: {e}")
                    errors += 1
            except URLError as e:
                logger.error(f"Network error for {key}: {e}")
                errors += 1
            except Exception as e:
                logger.error(f"Error migrating {key}: {e}")
                errors += 1

        self.stdout.write(
            self.style.SUCCESS(f"\nMigration complete: {copied} copied, {skipped} skipped, {errors} errors (of {total} total)")
        )
