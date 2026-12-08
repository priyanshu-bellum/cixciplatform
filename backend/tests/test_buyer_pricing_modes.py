"""TASK-059: one Buyer Wholesale calculation; a buyer's catalog price follows its Pricing
Mode and equals the price its orders are placed at; order screens show the order's price."""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.catalog.models import Product, ProductStatus
from apps.pricing import services
from apps.pricing.services import buyer_wholesale_price, create_effective_price_snapshot
from tests.test_accepted_order_purchase_lines import exported_product, place

pytestmark = pytest.mark.django_db


@pytest.fixture
def product(vendor_company):
    # The client's worked example: Vendor Wholesale $25, MSRP $50.
    return Product.objects.create(sku="PRICE-1", name="Price Case", upc="810000000201", color="Black",
        vendor_wholesale_price_amount=Decimal("25.00"), msrp=Decimal("50.00"), selling_status="for_sale",
        vendor_company_reference=vendor_company.id, company_scope_reference=vendor_company.id, status=ProductStatus.ACTIVE,
        launch_date=timezone.now().date())


def set_mode(company, mode, percentage="14.00"):
    type(company).objects.filter(pk=company.pk).update(buyer_pricing_mode=mode, commission_percentage=Decimal(percentage))
    company.refresh_from_db()


@pytest.mark.parametrize("mode,percentage,expected", [
    ("standard", "14.00", "32.00"),       # T01
    ("standard", "0.00", "32.00"),        # Standard is 14% whatever the saved percentage (client answer 1)
    ("no_commission", "0.00", "25.00"),   # T02
    ("custom", "10.00", "30.00"),         # T04
])
def test_the_three_pricing_modes(product, buyer_company, mode, percentage, expected):
    set_mode(buyer_company, mode, percentage)
    assert buyer_wholesale_price(product.vendor_wholesale_price_amount, product.msrp, buyer_company) == Decimal(expected)
    assert product.price_for_buyer(buyer_company) == Decimal(expected)
    snapshot = create_effective_price_snapshot(product, buyer_company, "buyer_storefront")
    assert snapshot.buyer_facing_price == Decimal(expected) and snapshot.buyer_pricing_mode == mode
    # One commission component, contained in the price (not an extra charge).
    assert snapshot.vendor_wholesale_price + snapshot.buyer_side_commission_amount == snapshot.buyer_facing_price


def test_no_company_and_the_product_property_use_the_standard_rate(product):
    assert buyer_wholesale_price(Decimal("25.00"), Decimal("50.00")) == Decimal("32.00")
    assert product.buyer_wholesale_price == Decimal("32.00")
    assert buyer_wholesale_price(Decimal("25.00"), None) == Decimal("25.00")
    assert buyer_wholesale_price(None, Decimal("50.00")) is None


def test_the_standard_rate_is_read_from_one_place(product, buyer_company, monkeypatch):
    monkeypatch.setattr(services, "STANDARD_BUYER_COMMISSION_PERCENTAGE", Decimal("20.00"))
    assert product.buyer_wholesale_price == Decimal("35.00")
    assert create_effective_price_snapshot(product, buyer_company, "buyer_storefront").buyer_facing_price == Decimal("35.00")


def catalog_price(client, product):
    detail = client.get(f"/api/v1/catalog/products/{product.pk}/")
    assert detail.status_code == 200, detail.data
    listed = client.get("/api/v1/catalog/products/", {"search": product.sku})
    rows = listed.data.get("results", listed.data)
    row = next(row for row in rows if row["sku"] == product.sku)
    return detail.data.get("buyer_wholesale_price"), row.get("buyer_wholesale_price")


@pytest.mark.parametrize("mode,percentage,expected", [("standard", "14.00", "32.00"), ("no_commission", "0.00", "25.00"), ("custom", "10.00", "30.00")])
def test_buyer_catalog_shows_the_price_of_its_own_mode(product, buyer_company, buyer_user, buyer_client, mode, percentage, expected):
    from tests.assortment import buyer_assortment_for
    buyer_assortment_for(buyer_user)(product)
    set_mode(buyer_company, mode, percentage)
    buyer_user.entity.company.refresh_from_db()
    detail_price, list_price = catalog_price(buyer_client, product)
    assert Decimal(str(detail_price)) == Decimal(expected) and Decimal(str(list_price)) == Decimal(expected)
    detail = buyer_client.get(f"/api/v1/catalog/products/{product.pk}/").data
    assert "vendor_wholesale_price_amount" not in detail


def test_admin_sees_the_standard_price_and_vendor_sees_none(product, admin_client, vendor_client):
    detail_price, list_price = catalog_price(admin_client, product)
    assert Decimal(str(detail_price)) == Decimal("32.00") and Decimal(str(list_price)) == Decimal("32.00")
    assert catalog_price(vendor_client, product) == (None, None)


def test_order_screen_keeps_the_price_the_order_was_placed_at(settings, buyer_client, buyer_user, buyer_company, vendor_company, admin_client):
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    item = exported_product(buyer_user, buyer_company, vendor_company, "KEEP-1", "810000000202")  # $5.00 / MSRP $20.00
    order = place(buyer_client, "KEEP-PRICE", [{"sku": item.sku, "quantity": 1}])
    Product.objects.filter(pk=item.pk).update(vendor_wholesale_price_amount=Decimal("9.00"))
    for client in (buyer_client, admin_client):
        line = client.get(f"/api/v1/routing/orders/{order.pk}/lines/").data[0]
        assert Decimal(str(line["buyer_wholesale_price"])) == Decimal("7.80")  # 5.00 + 14% of 20.00, not 9.00 + 2.80
        assert Decimal(str(line["unit_price_snapshot"])) == Decimal("7.80")
