"""TASK-085: related products under a product page, within the caller's own catalog scope."""
import json
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.catalog.models import Product, ProductCompatibilityAssertion, ProductStatus
from apps.tenant.models import Company, CompanyStatus, CompanyType

pytestmark = pytest.mark.django_db


def make(vendor, sku, name, category="Cases", brand="Acme", color="Black"):
    return Product.objects.create(sku=sku, name=name, brand=brand, color=color, product_category=category,
        status=ProductStatus.ACTIVE, vendor_wholesale_price_amount=Decimal("5"), msrp=Decimal("20"),
        vendor_company_reference=vendor.id, company_scope_reference=vendor.id, launch_date=timezone.now().date())


def fits(product, device):
    ProductCompatibilityAssertion.objects.create(product=product, device_reference=device.id, is_compatible=True,
                                                 compatibility_basis="manual_assertion")


@pytest.fixture
def device():
    from apps.devices.models import Device, DeviceType, Manufacturer
    return Device.objects.create(name="Phone R", manufacturer=Manufacturer.objects.create(name="Maker R"),
        device_type=DeviceType.objects.create(code="phone", name="Phone"), lifecycle_status="available",
        launch_date=timezone.now().date())


def related(client, product):
    response = client.get(f"/api/v1/catalog/products/{product.pk}/related/")
    assert response.status_code == 200, response.data
    return {key: [row["sku"] for row in rows] for key, rows in response.data.items()}


def test_sections_for_admin(admin_client, vendor_company, device):
    base = make(vendor_company, "CASE-BK", "Clear Case")
    for p in (base, make(vendor_company, "CASE-WH", "Clear Case", color="White"),
              make(vendor_company, "SP-1", "Glass Protector", category="Screen Protection"),
              make(vendor_company, "CASE-OTHER", "Rugged Case", brand="Other")):
        fits(p, device)
    make(vendor_company, "SP-NOFIT", "Glass Protector Two", category="Screen Protection")  # no shared device
    found = related(admin_client, base)
    assert found == {"variants": ["CASE-WH"], "same_devices": ["SP-1"], "same_category": ["CASE-OTHER"]}


def test_without_devices_the_category_section_uses_the_category(admin_client, vendor_company):
    base = make(vendor_company, "U-1", "Universal Stand", category="Phone Attachments")
    make(vendor_company, "U-2", "Desk Stand", category="Phone Attachments")
    assert related(admin_client, base) == {"variants": [], "same_devices": [], "same_category": ["U-2"]}


def test_vendor_sees_only_its_own_products(vendor_client, vendor_company, device):
    other = Company.objects.create(name="Rival R", company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE, slug="rival-r")
    mine, theirs = make(vendor_company, "MINE-1", "Clear Case"), make(other, "THEIRS-1", "Clear Case")
    fits(mine, device); fits(theirs, device)
    assert related(vendor_client, mine) == {"variants": [], "same_devices": [], "same_category": []}
    assert vendor_client.get(f"/api/v1/catalog/products/{theirs.pk}/related/").status_code == 404


def test_buyer_gets_only_its_assortment_and_no_vendor_data(buyer_client, buyer_user, vendor_company):
    from tests.assortment import buyer_assortment_for, give_ready_image
    offer = buyer_assortment_for(buyer_user)
    base, twin = make(vendor_company, "B-BK", "Buyer Case"), make(vendor_company, "B-WH", "Buyer Case", color="White")
    hidden = make(vendor_company, "B-RD", "Buyer Case", color="Red")   # not offered to this buyer
    offer(base, twin)
    for p in (base, twin, hidden):
        give_ready_image(p)
    body = buyer_client.get(f"/api/v1/catalog/products/{base.pk}/related/").data
    assert [row["sku"] for row in body["variants"]] == ["B-WH"]
    text = json.dumps(body, default=str)
    assert vendor_company.name not in text and "vendor_wholesale_price_amount" not in text
    assert buyer_client.get(f"/api/v1/catalog/products/{hidden.pk}/related/").status_code == 404
