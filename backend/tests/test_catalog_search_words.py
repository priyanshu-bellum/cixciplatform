"""Searching "iPhone 12" returned every iPhone product: "12" matched inside UPCs, SKUs and "12W"."""
from datetime import date

import pytest

from apps.catalog.models import Product, ProductCompatibilityAssertion, ProductStatus
from apps.devices.models import Device, DeviceType, Manufacturer

pytestmark = pytest.mark.django_db


def product(vendor, name, sku, upc):
    return Product.objects.create(name=name, sku=sku, upc=upc, brand="Brandco", product_category="Cases",
        vendor_company_reference=vendor.id, company_scope_reference=vendor.id, status=ProductStatus.ACTIVE,
        msrp=10, launch_date=date(2024, 1, 1))


def names(client, term):
    data = client.get("/api/v1/catalog/products/", {"search": term, "page_size": 100}).data
    return sorted(row["name"] for row in data["results"])


def test_multi_word_search_matches_whole_words_and_exact_devices(admin_client, vendor_company):
    kind, _ = DeviceType.objects.get_or_create(code="phone", defaults={"name": "Phone", "status": "active"})
    apple = Manufacturer.objects.create(name="Apple")
    iphone12 = Device.objects.create(name="iPhone 12", manufacturer=apple, device_type=kind, launch_date=date(2020, 10, 1))
    product(vendor_company, "iPhone 17 Pro Case", "IP17-1201", "012345612789")
    product(vendor_company, "Charger 12W for iPhone 16", "CH-16", "098765432100")
    product(vendor_company, "iPhone 12 Clear Case", "IP12-1", "011111111111")
    mount = product(vendor_company, "Universal Car Mount", "MNT-1", "022222222222")
    ProductCompatibilityAssertion.objects.create(product=mount, device_reference=iphone12.id, is_compatible=True,
        is_excluded=False, compatibility_basis="manual_assertion")

    assert names(admin_client, "iPhone 12") == ["Universal Car Mount", "iPhone 12 Clear Case"]
    assert names(admin_client, "Apple iPhone 12") == ["Universal Car Mount"]
    # One-word searches still find SKU/UPC fragments.
    assert names(admin_client, "IP17") == ["iPhone 17 Pro Case"]
    assert names(admin_client, "6127") == ["iPhone 17 Pro Case"]
