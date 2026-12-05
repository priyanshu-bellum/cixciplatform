"""A buyer only sees the devices of its own portfolio in a product's compatibility."""
from datetime import date

import pytest

from apps.catalog.models import ProductCompatibilityAssertion
from apps.devices.models import Device
from tests.test_accepted_order_purchase_lines import exported_product

pytestmark = pytest.mark.django_db


def test_buyer_sees_only_portfolio_devices(settings, buyer_client, buyer_user, buyer_company, vendor_company):
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    product = exported_product(buyer_user, buyer_company, vendor_company, "SCOPE-1", "810000000030")
    portfolio_device = ProductCompatibilityAssertion.objects.get(product=product).device_reference
    reference = Device.objects.get(pk=portfolio_device)
    other = Device.objects.create(name="iPhone 13 Scope", manufacturer=reference.manufacturer, device_type=reference.device_type,
                                  lifecycle_status="available", launch_date=date(2021, 9, 1))
    ProductCompatibilityAssertion.objects.create(product=product, device_reference=other.id, is_compatible=True,
                                                 is_excluded=False, compatibility_basis="manual_assertion", match_status="Active")
    detail = buyer_client.get(f"/api/v1/catalog/products/{product.id}/").data
    assert [row["device_id"] for row in detail["device_compatibility"]] == [str(portfolio_device)]
    assert "compatibility_summary" not in detail  # buyers never receive the all-device count
    listed = buyer_client.get(f"/api/v1/catalog/products/{product.id}/compatibility/").data
    assert [str(row["device_reference"]) for row in listed] == [str(portfolio_device)]
