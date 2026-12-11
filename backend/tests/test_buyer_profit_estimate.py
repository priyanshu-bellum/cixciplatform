"""TASK-078: estimated gross profit / margin for buyers (dashboard only) and buyer price filters."""
import json
import secrets
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.catalog.models import Product, ProductStatus
from apps.pricing.services import estimated_buyer_profit
from tests.test_buyer_pricing_modes import set_mode

pytestmark = pytest.mark.django_db


def make_product(vendor_company, sku, wholesale, msrp, map_price=None):
    return Product.objects.create(sku=sku, name=f"Case {sku}", upc=f"8100000{abs(hash(sku)) % 10**5:05d}", color="Black",
        vendor_wholesale_price_amount=wholesale and Decimal(wholesale), msrp=msrp and Decimal(msrp),
        map_price=map_price and Decimal(map_price), selling_status="for_sale", status=ProductStatus.ACTIVE,
        vendor_company_reference=vendor_company.id, company_scope_reference=vendor_company.id,
        launch_date=timezone.now().date())


@pytest.fixture
def offered(buyer_user):
    from tests.assortment import buyer_assortment_for
    return buyer_assortment_for(buyer_user)


def estimate(client, product):
    return client.get(f"/api/v1/catalog/products/{product.pk}/").data.get("estimated_profit")


@pytest.mark.parametrize("msrp,price,profit,margin", [
    ("50.00", "32.00", "18.00", "36.00"),   # T02 the document's example
    ("50.00", "30.00", "20.00", "40.00"),   # T04 buyer B
    ("32.00", "32.00", "0.00", "0.00"),     # T09 zero margin is a value, not N/A
    ("30.00", "32.00", "-2.00", "-6.67"),   # negative estimate is shown, not hidden
    ("45.00", "32.00", "13.00", "28.89"),   # T13 two-decimal rounding
])
def test_calculation(msrp, price, profit, margin):
    result = estimated_buyer_profit(Decimal(msrp), Decimal(price))
    assert (result["profit_per_unit"], result["margin_percent"], result["basis"], result["reason"]) == (profit, margin, "msrp", None)


@pytest.mark.parametrize("msrp,price", [(None, "32"), ("0", "32"), ("50", None), ("50", "0"), ("abc", "32")])
def test_missing_prices_give_a_reason_not_zero(msrp, price):  # T08
    result = estimated_buyer_profit(msrp, price)
    assert result["profit_per_unit"] is None and result["margin_percent"] is None and result["reason"]


@pytest.mark.parametrize("mode,percentage,profit,margin", [
    ("standard", "14.00", "18.00", "36.00"), ("no_commission", "0.00", "25.00", "50.00"), ("custom", "10.00", "20.00", "40.00"),
])
def test_dashboard_estimate_follows_the_pricing_mode(vendor_company, buyer_company, buyer_user, buyer_client, offered,
                                                     mode, percentage, profit, margin):  # T05
    product = make_product(vendor_company, "PROFIT-1", "25.00", "50.00")
    offered(product)
    set_mode(buyer_company, mode, percentage)
    buyer_user.entity.company.refresh_from_db()
    result = estimate(buyer_client, product)
    assert (result["profit_per_unit"], result["margin_percent"], result["retail_price"]) == (profit, margin, "50.00")
    rows = buyer_client.get("/api/v1/catalog/products/", {"search": product.sku}).data["results"]
    assert rows[0]["estimated_profit"] == result


def test_api_key_integration_never_gets_the_estimate(vendor_company, buyer_user, buyer_client, offered):  # T14/T15
    from apps.integration.models import CompanyAPIKey
    from tests.assortment import give_ready_image
    product = make_product(vendor_company, "PROFIT-2", "25.00", "50.00")
    offered(product)
    give_ready_image(product)  # an API key reads only exported products
    exported = buyer_client.post("/api/v1/catalog/export-jobs/create_job/", {"product_ids": [str(product.pk)], "format": "csv"}, format="json")
    assert exported.status_code == 201, exported.data
    assert estimate(buyer_client, product)["profit_per_unit"] == "18.00"
    key = CompanyAPIKey.objects.create(company_scope_reference=buyer_user.entity.company_id, label="Storefront",
                                       token=f"cixci_key_{secrets.token_hex(24)}")
    client = APIClient()
    detail = client.get(f"/api/v1/catalog/products/{product.pk}/", HTTP_X_API_KEY=key.token)
    listed = client.get("/api/v1/catalog/products/", HTTP_X_API_KEY=key.token)
    assert detail.status_code == 200 and listed.status_code == 200
    for body in (detail.data, listed.data):
        text = json.dumps(body, default=str)
        assert "estimated_profit" not in text and "margin_percent" not in text
    assert detail.data["buyer_wholesale_price"] is not None


def test_admin_and_vendor_get_no_estimate(vendor_company, admin_client, vendor_client):
    product = make_product(vendor_company, "PROFIT-3", "25.00", "50.00")
    assert "estimated_profit" not in admin_client.get(f"/api/v1/catalog/products/{product.pk}/").data
    assert "estimated_profit" not in vendor_client.get(f"/api/v1/catalog/products/{product.pk}/").data


def test_estimate_never_carries_the_vendor_price(vendor_company, buyer_client, offered):  # T15
    product = make_product(vendor_company, "PROFIT-4", "25.17", "50.00")
    offered(product)
    body = buyer_client.get(f"/api/v1/catalog/products/{product.pk}/").data
    assert "25.17" not in json.dumps(body["estimated_profit"]) and "vendor_wholesale_price_amount" not in body


def skus(client, **params):
    return {row["sku"] for row in client.get("/api/v1/catalog/products/", params).data["results"]}


def test_buyer_filters_on_its_own_wholesale_price(vendor_company, buyer_company, buyer_user, buyer_client, offered):
    # Standard 14% of MSRP: A = 20 + 7 = 27 (25-50), B = 20 + 0 = 20 with no MSRP (0-25).
    offered(make_product(vendor_company, "BAND-A", "20.00", "50.00", map_price="45.00"))
    offered(make_product(vendor_company, "BAND-B", "20.00", None))
    assert skus(buyer_client, wholesale_range="25-50") == {"BAND-A"}  # the vendor price 20 would say 0-25
    assert skus(buyer_client, wholesale_range="0-25") == {"BAND-B"}
    set_mode(buyer_company, "no_commission", "0.00")
    buyer_user.entity.company.refresh_from_db()
    assert skus(buyer_client, wholesale_range="0-25") == {"BAND-A", "BAND-B"}
    assert skus(buyer_client, msrp_range="25-50") == {"BAND-A"}
    assert skus(buyer_client, has_map_price="true") == {"BAND-A"}
    assert skus(buyer_client, wholesale_range="nonsense") == {"BAND-A", "BAND-B"}


def test_admin_wholesale_bands_use_the_vendor_price(vendor_company, admin_client):
    make_product(vendor_company, "BAND-C", "20.00", "50.00")
    assert "BAND-C" in skus(admin_client, wholesale_range="0-25")
    assert "BAND-C" not in skus(admin_client, wholesale_range="25-50")
