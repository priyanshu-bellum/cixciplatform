"""fetch_missing_vendor_images: report what is missing, download it without the 6-hour wait, never loop."""
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import call_command

from apps.media.models import MediaAsset
from tests.test_vendor_catalog_media import _image_bytes, vendor_product  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db
URLS = [f"https://cdn.example.test/m-{n}.jpg" for n in range(1, 9)]


@pytest.fixture
def feed(vendor_product, vendor_company, admin_user, settings, tmp_path):  # noqa: F811
    from django.core.cache import cache
    from apps.integration.catalog_config import default_catalog_config
    from apps.integration.models import VendorCatalogConnection, VendorCatalogItem
    settings.MEDIA_ROOT = str(tmp_path)
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "fetch-missing"}}
    cache.clear()
    connection = VendorCatalogConnection.objects.create(vendor_company=vendor_company, label="Images",
        config=default_catalog_config(), updated_by=admin_user)
    VendorCatalogItem.objects.create(connection=connection, external_id="m-1", product=vendor_product,
        payload={"id": "m-1", "images": URLS}, source_hash="h")
    return vendor_product


def run(*args):
    out = StringIO()
    call_command("fetch_missing_vendor_images", *args, stdout=out)
    return out.getvalue()


def download(url):
    return (_image_bytes(URLS.index(url)), "m.jpg", "image/jpeg")


def test_report_counts_and_downloads_nothing(feed, vendor_company):
    with patch("apps.integration.catalog_media.download_vendor_image", side_effect=AssertionError("downloaded")):
        text = run()
    assert f"{vendor_company.name}: 1 products, 1 without a main image, 1 missing images (8 image files)" in text
    assert "Report only" in text


def test_apply_downloads_everything_missing_even_inside_the_hourly_wait(feed, vendor_company):
    from django.core.cache import cache
    cache.add(f"vendor-image-retry:{feed.id}", 1, 3600)   # the hourly job tried this product a moment ago
    with patch("apps.integration.catalog_media.download_vendor_image", side_effect=download):
        text = run("--apply", "--vendor", vendor_company.name)
    feed.refresh_from_db()
    assert feed.primary_image_reference is not None
    assert MediaAsset.objects.filter(owner_record_id=feed.id).count() == 8
    assert "0 missing images (0 image files)" in text.split("After:")[1]


def test_a_url_that_always_fails_is_tried_once_per_run(feed):
    calls = []

    def flaky(url):
        calls.append(url)
        if url == URLS[-1]:
            raise OSError("404")
        return download(url)

    with patch("apps.integration.catalog_media.download_vendor_image", side_effect=flaky):
        text = run("--apply")
    assert calls.count(URLS[-1]) == 1                   # no endless loop on a broken URL
    assert "1 missing images (1 image files)" in text.split("After:")[1]
    assert MediaAsset.objects.filter(owner_record_id=feed.id).count() == 7


def test_unknown_vendor_is_refused(feed):
    from django.core.management.base import CommandError
    with pytest.raises(CommandError):
        run("--vendor", "Nobody")


def test_check_files_puts_a_lost_file_back_under_the_same_key_and_cleans_links(feed, vendor_company, settings):
    import os
    from apps.media.utils import media_short_url
    with patch("apps.integration.catalog_media.download_vendor_image", side_effect=download):
        run("--apply")
    lost = MediaAsset.objects.filter(owner_record_id=feed.id).order_by("created_at")[6]
    path = os.path.join(settings.MEDIA_ROOT, lost.storage_key)
    os.remove(path)
    short = media_short_url(lost.id)
    feed.refresh_from_db()
    from urllib.parse import urlparse
    # The same first image once more, as a short path (what live products carry next to the full URLs).
    type(feed).objects.filter(pk=feed.pk).update(media_references=[*feed.media_references, urlparse(feed.media_references[0]).path])
    text = run("--check-files")
    assert "1 have no file in storage" in text and "Products with duplicate image links: 1" in text
    assert not os.path.isfile(path)                      # report only
    with patch("apps.integration.catalog_media.download_vendor_image", side_effect=download):
        text = run("--check-files", "--apply")
    assert "Files restored: 1; could not restore: 0" in text
    assert os.path.isfile(path) and MediaAsset.objects.get(pk=lost.pk).storage_key == lost.storage_key
    feed.refresh_from_db()
    assert len(feed.media_references) == 8 and any(ref.endswith(urlparse(short).path) for ref in feed.media_references)
