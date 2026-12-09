"""ISSUE-022: MAP is enforced only for a vendor whose MAP Pricing Enforced switch is on.
The CIXCI admin wrote on 2026-12-09 that a vendor not enforcing MAP has MAP pricing switched
off; user decision 2026-12-09 to follow that. A MAP value stored on a product of such a
vendor is kept and still has to be a sensible number, but it blocks nothing.

ISSUE-021: a vendor never reads the Buyer Wholesale price of its products in the catalog."""
import json
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.catalog.models import Product, ProductStatus
from apps.pricing.models import SnapshotBindability
from apps.pricing.services import create_effective_price_snapshot
from apps.tenant.models import Company

pytestmark = pytest.mark.django_db


def product(vendor, sku, **prices):
    # Vendor Wholesale 20.00 and MSRP 50.00 give a Buyer Wholesale price of 27.00 at the Standard 14%.
    values = {"vendor_wholesale_price_amount": Decimal("20.00"), "msrp": Decimal("50.00")}
    values.update(prices)
    return Product(name=f"Case {sku}", sku=sku, brand="BrandA", product_type="accessory", status=ProductStatus.ACTIVE,
                   selling_status="for_sale", launch_date="2026-06-18", compatibility_status="complete",
                   company_scope_reference=vendor.id, vendor_company_reference=vendor.id, **values)


def enforce(vendor, value=True):
    Company.objects.filter(pk=vendor.pk).update(map_pricing_enforced=value)


def test_with_the_switch_off_a_map_at_or_below_buyer_wholesale_is_accepted(vendor_company):
    product(vendor_company, "MAP-LOW", map_price=Decimal("25.00")).save()
    enforce(vendor_company)
    with pytest.raises(ValidationError) as refused:
        product(vendor_company, "MAP-LOW-2", map_price=Decimal("25.00")).save()
    assert "Buyer Wholesale Price must be lower than MAP Price" in str(refused.value)


def test_with_the_switch_off_a_sale_price_below_map_is_accepted(vendor_company):
    product(vendor_company, "SALE-LOW", map_price=Decimal("40.00"), sale_price=Decimal("35.00")).save()
    enforce(vendor_company)
    with pytest.raises(ValidationError) as refused:
        product(vendor_company, "SALE-LOW-2", map_price=Decimal("40.00"), sale_price=Decimal("35.00")).save()
    assert "Sale Price must not be lower than MAP Price" in str(refused.value)


def test_a_map_value_must_still_be_a_sensible_number_with_the_switch_off(vendor_company):
    for sku, value in (("MAP-HIGH", Decimal("60.00")), ("MAP-UNDER-COST", Decimal("15.00")), ("MAP-ZERO", Decimal("0"))):
        with pytest.raises(ValidationError):
            product(vendor_company, sku, map_price=value).save()


def test_the_price_snapshot_follows_the_switch(vendor_company, buyer_company):
    item = product(vendor_company, "SNAP-1", map_price=Decimal("25.00"))
    item.save()
    assert create_effective_price_snapshot(item, buyer_company, "portal").bindability_status == SnapshotBindability.ORDER_BINDABLE
    enforce(vendor_company)
    assert create_effective_price_snapshot(item, buyer_company, "portal").bindability_status == SnapshotBindability.NOT_BINDABLE


def test_a_vendor_reads_no_buyer_wholesale_price_in_the_catalog(vendor_company, vendor_client, admin_client):
    item = product(vendor_company, "CAT-1")
    item.save()
    for url in ("/api/v1/catalog/products/", f"/api/v1/catalog/products/{item.pk}/"):
        response = vendor_client.get(url)
        assert response.status_code == 200, (url, response.status_code)
        text = json.dumps(response.data, default=str)
        assert "CAT-1" in text and "buyer_wholesale_price" not in text and "27.0" not in text, url
    assert Decimal(str(admin_client.get(f"/api/v1/catalog/products/{item.pk}/").data["buyer_wholesale_price"])) == Decimal("27")
