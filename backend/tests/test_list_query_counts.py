"""TASK-093: list endpoints run a fixed number of database queries, whatever the page size (no N+1)."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from tests.assortment import give_ready_image
from tests.test_buyer_profit_estimate import make_product, offered  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db


def queries(client, url, **params):
    with CaptureQueriesContext(connection) as captured:
        response = client.get(url, params)
    assert response.status_code == 200, response.data
    return len(captured.captured_queries)


def stock(vendor_company, start, count, offer=None):
    products = [make_product(vendor_company, f"QC-{start + n}", "25.00", "50.00") for n in range(count)]
    for product in products:
        give_ready_image(product)
    if offer:
        offer(*products)
    return products


def test_admin_product_list_does_not_grow_with_the_page(vendor_company, admin_client):
    stock(vendor_company, 0, 3)
    small = queries(admin_client, "/api/v1/catalog/products/", page_size=50)
    stock(vendor_company, 100, 12)
    large = queries(admin_client, "/api/v1/catalog/products/", page_size=50)
    assert large <= small + 2, (small, large)


def test_buyer_product_list_does_not_grow_with_the_page(vendor_company, buyer_client, offered):
    stock(vendor_company, 200, 3, offered)
    small = queries(buyer_client, "/api/v1/catalog/products/", page_size=50)
    stock(vendor_company, 300, 12, offered)
    large = queries(buyer_client, "/api/v1/catalog/products/", page_size=50)
    assert large <= small + 2, (small, large)

