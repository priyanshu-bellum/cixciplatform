"""TASK-073: a CIXCI admin sees every product's images (no export needed), with vendor names."""
import decimal

import pytest
from django.utils import timezone

from apps.catalog.models import Product, ProductStatus

pytestmark = pytest.mark.django_db
URL = "/api/v1/media/buyer-product-images/"


@pytest.fixture
def product(vendor_company):
    return Product.objects.create(sku="IMG-ADMIN-1", name="Admin Image Case", upc="810000000099", color="Black",
        vendor_wholesale_price_amount=decimal.Decimal("5.00"), msrp=decimal.Decimal("20.00"), selling_status="for_sale",
        vendor_company_reference=vendor_company.id, company_scope_reference=vendor_company.id, status=ProductStatus.ACTIVE,
        launch_date=timezone.now().date())


def rows(body):
    return body.get("results", body) if isinstance(body, dict) else body


def test_admin_sees_every_product_with_its_vendor(admin_client, buyer_client, product, vendor_company):
    [row] = [r for r in rows(admin_client.get(URL).data) if r["id"] == str(product.pk)]
    assert row["vendor_name"] == vendor_company.name
    assert [r["id"] for r in rows(admin_client.get(URL, {"vendor_company": str(vendor_company.pk)}).data)] == [str(product.pk)]
    options = admin_client.get(URL + "filter-options/").data
    assert [v["id"] for v in options["vendors"]] == [str(vendor_company.pk)]
    assert admin_client.get(f"{URL}{product.pk}/images/").status_code == 200
    assert admin_client.get(URL, {"vendor_company": "nope"}).status_code == 400

    # The buyer still sees only exported products and never a vendor name or vendor filter.
    assert str(product.pk) not in str(buyer_client.get(URL).data)
    assert "vendors" not in buyer_client.get(URL + "filter-options/").data


def test_vendor_still_has_no_access(vendor_client):
    assert vendor_client.get(URL).status_code == 403
