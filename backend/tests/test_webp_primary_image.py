"""Client video 2026-12-29: CH-TWS-INEARC-WH, Active and compatible with the Pixel 9 Pro XL, was hidden from buyers
because its Ready, approved primary image is WebP (vendor feed). WebP now counts like PNG and JPEG (BR-MED-001), and
Vendor Audit's No image lists every product buyers cannot see for its image."""
import pytest
from django.test import override_settings

from apps.media.models import MediaAsset
from apps.media.readiness import compute_media_readiness, valid_primary_asset_ids
from tests.assortment import buyer_assortment_for, give_ready_image
from tests.test_buyer_profit_estimate import make_product

pytestmark = pytest.mark.django_db


def as_format(asset, mime, extension, **changes):
    MediaAsset.objects.filter(pk=asset.pk).update(mime_type=mime, file_extension=extension, has_transparency=False, **changes)


def listed_for_buyer(client, product, device):
    rows = client.get('/api/v1/catalog/products/', {'device_id': str(device.pk), 'search': product.sku}).data
    rows = rows.get('results', rows) if isinstance(rows, dict) else rows
    return any(row['id'] == str(product.pk) for row in rows)


def audit_no_image(client, vendor_company):
    rows = client.get('/api/v1/catalog/products/vendor-audit/', {'vendor': str(vendor_company.pk), 'audit_status': 'no_image'}).data
    return {row['id'] for row in rows['results']}


@override_settings(MEDIA_READINESS_ENFORCE_BUYER=True)
def test_a_ready_approved_webp_primary_shows_the_product_to_buyers(buyer_user, buyer_client, admin_client, vendor_company):
    offered = buyer_assortment_for(buyer_user)
    product = make_product(vendor_company, 'CH-TWS-INEARC-WH', '5.00', '24.99')
    offered(product)
    asset = give_ready_image(product)
    as_format(asset, 'image/webp', '.webp')

    product.refresh_from_db()
    assert asset.pk in valid_primary_asset_ids() and compute_media_readiness(product).is_ready
    assert listed_for_buyer(buyer_client, product, offered.device)
    assert str(product.pk) not in audit_no_image(admin_client, vendor_company)

    # An image buyers cannot be shown (not approved yet) hides the product and Vendor Audit says so.
    MediaAsset.objects.filter(pk=asset.pk).update(review_status='pending')
    assert not listed_for_buyer(buyer_client, product, offered.device)
    assert str(product.pk) in audit_no_image(admin_client, vendor_company)
    reason = admin_client.get(f'/api/v1/catalog/products/{product.pk}/').data['media_readiness']
    assert reason['is_ready'] is False and reason['reason']


@override_settings(MEDIA_READINESS_ENFORCE_BUYER=True)
def test_other_formats_stay_out(buyer_user, buyer_client, vendor_company):
    offered = buyer_assortment_for(buyer_user)
    product = make_product(vendor_company, 'GIF-1', '5.00', '24.99')
    offered(product)
    as_format(give_ready_image(product), 'image/gif', '.gif')
    assert not listed_for_buyer(buyer_client, product, offered.device)
