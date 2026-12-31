"""TASK-116: buyer suggestions come from the buyer's own devices and what it has added."""
import pytest

from apps.catalog.models import Product
from tests.assortment import give_ready_image
from tests.test_buyer_profit_estimate import make_product, offered  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db
URL = "/api/v1/catalog/products/recommended/"


def product(vendor_company, sku):
    made = make_product(vendor_company, sku, "10.00", "30.00")
    give_ready_image(made)
    return made


def shelve(made, category, brand="Acme", stock=None):
    """Category, brand and stock, set after the product is offered (offering gives its own category)."""
    Product.objects.filter(pk=made.pk).update(product_category=category, brand=brand, inventory_level=stock)


def skus(response):
    assert response.status_code == 200, response.data
    return {key: [row["sku"] for row in rows] for key, rows in response.data.items()}


def test_gaps_and_fresh_follow_what_the_buyer_added(vendor_company, buyer_client, offered):
    case_added, case_new, glass, cable, sold_out = offered(*(product(vendor_company, sku) for sku in ("CASE-1", "CASE-2", "GLASS-1", "CABLE-1", "GLASS-OUT")))
    shelve(case_added, "Cases"); shelve(case_new, "Cases", brand="Other"); shelve(glass, "Screen Protection")
    shelve(cable, "Cables"); shelve(sold_out, "Screen Protection", stock=0)
    hidden = product(vendor_company, "NOFIT-1")   # not offered for the buyer's devices
    shelve(hidden, "Chargers")
    # Nothing added yet: every category is a gap, and each category has its turn before a second product of one.
    first = skus(buyer_client.get(URL))
    assert first["fresh"] == [] and set(first["gaps"]) == {"CASE-1", "CASE-2", "GLASS-1", "CABLE-1"}
    assert {sku.split("-")[0] for sku in first["gaps"][:3]} == {"CASE", "GLASS", "CABLE"}

    added = buyer_client.post("/api/v1/catalog/export-jobs/create_job/", {"product_ids": [str(case_added.pk)]}, format="json")
    assert added.status_code == 201, added.data
    after = skus(buyer_client.get(URL))
    # The added product is gone; its category moved to "more for what you sell"; out of stock and
    # products outside the buyer's devices never appear.
    assert after["fresh"] == ["CASE-2"]
    assert sorted(after["gaps"]) == ["CABLE-1", "GLASS-1"]
    everything = after["gaps"] + after["fresh"]
    assert sold_out.sku not in everything and hidden.sku not in everything and case_added.sku not in everything
    # A buyer never receives the vendor's name here either.
    assert all(not row.get("vendor_name") for rows in buyer_client.get(URL).data.values() for row in rows)


def test_only_buyers_get_suggestions(vendor_company, admin_client, vendor_client, offered):
    offered(product(vendor_company, "CASE-9"))
    for client in (admin_client, vendor_client):
        assert skus(client.get(URL)) == {"gaps": [], "fresh": []}
