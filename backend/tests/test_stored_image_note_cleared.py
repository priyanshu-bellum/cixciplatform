"""A synced product whose image is stored loses the "images still being processed" note, so buyers can see it.

Live 2026-12-13: 178 Balaji Wireless rows (brand cellhelmet) kept MEDIA_REVIEW_REQUIRED after their images were
stored; a source row with any review note is hidden from buyers, so the brand never reached the buyer filter.
"""
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import call_command

from apps.audit.models import AuditRecord
from apps.catalog.models import Product
from apps.catalog.source_visibility import eligible_vendor_sources
from apps.integration.catalog_sync import clear_stored_image_notes
from apps.integration.models import VendorCatalogItem
from tests.test_fetch_missing_vendor_images import URLS, download, feed  # noqa: F401 (fixture)
from tests.test_vendor_catalog_media import vendor_product  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db
MEDIA = {"code": "MEDIA_REVIEW_REQUIRED", "field": "images"}
DEVICE = {"code": "MISSING_DEVICE_REVIEW", "field": "compatibility_declaration"}


def hold(product, *notes):
    VendorCatalogItem.objects.filter(product=product).update(review_required=True, review_errors=list(notes))


def fetch_all():
    with patch("apps.integration.catalog_media.download_vendor_image", side_effect=download):
        call_command("fetch_missing_vendor_images", "--apply", stdout=StringIO())


def visible(product):
    return eligible_vendor_sources(Product.objects.filter(pk=product.pk)).exists()


def test_storing_the_image_clears_the_note_and_the_buyer_hold(feed, vendor_company, approve_supplier_brand):
    Product.objects.filter(pk=feed.pk).update(brand_reference=approve_supplier_brand(vendor_company, feed.brand))
    hold(feed, MEDIA)
    assert not visible(feed)
    fetch_all()
    item = VendorCatalogItem.objects.get(product=feed)
    assert item.review_required is False and item.review_errors == []
    assert visible(feed)
    assert AuditRecord.objects.filter(event_code="integration.vendor_catalog.image_note_cleared",
                                      company_scope_reference=vendor_company.id).exists()


def test_other_notes_stay_and_keep_the_hold(feed):
    hold(feed, MEDIA, DEVICE)
    fetch_all()
    item = VendorCatalogItem.objects.get(product=feed)
    assert item.review_required is True and item.review_errors == [DEVICE]


def test_a_product_still_without_its_image_keeps_the_note(feed):
    hold(feed, MEDIA)
    assert clear_stored_image_notes() == 0
    assert VendorCatalogItem.objects.get(product=feed).review_errors == [MEDIA]


def test_the_hourly_job_frees_rows_whose_image_arrived_earlier(feed):
    from apps.integration.tasks import retry_vendor_images
    fetch_all()                       # the image is stored first, the note set afterwards (rows synced before the fix)
    hold(feed, MEDIA)
    retry_vendor_images()
    assert VendorCatalogItem.objects.get(product=feed).review_required is False
