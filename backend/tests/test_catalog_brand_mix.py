"""The catalog list mixes brands by default; newest first stays available as a sort."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.catalog.models import Product

pytestmark = pytest.mark.django_db


def test_default_list_takes_brands_in_turn_and_newest_first_is_a_sort(admin_client, vendor_company):
    start = timezone.now() - timedelta(days=1)
    made = 0
    # One vendor sync: six ZIZO rows land together after two older products of other brands.
    for brand, count in (("Nimbus9", 1), ("CLICK", 1), ("ZIZO", 6)):
        for index in range(count):
            product = Product.objects.create(name=f"{brand} {index}", sku=f"{brand}-{index}", brand=brand, product_type="case",
                                             company_scope_reference=vendor_company.id, vendor_company_reference=vendor_company.id, launch_date=timezone.localdate())
            Product.objects.filter(pk=product.pk).update(created_at=start + timedelta(minutes=made))
            made += 1

    mixed = admin_client.get("/api/v1/catalog/products/", {"page_size": 4})
    assert mixed.status_code == 200, mixed.data
    assert mixed.data["count"] == 8
    # Every brand shows on the first page; the newest of each brand leads.
    assert [row["sku"] for row in mixed.data["results"]] == ["ZIZO-5", "CLICK-0", "Nimbus9-0", "ZIZO-4"]
    second = admin_client.get("/api/v1/catalog/products/", {"page_size": 4, "page": 2})
    assert [row["sku"] for row in second.data["results"]] == ["ZIZO-3", "ZIZO-2", "ZIZO-1", "ZIZO-0"]

    newest = admin_client.get("/api/v1/catalog/products/", {"page_size": 4, "ordering": "-created_at"})
    assert [row["sku"] for row in newest.data["results"]] == ["ZIZO-5", "ZIZO-4", "ZIZO-3", "ZIZO-2"]
    by_name = admin_client.get("/api/v1/catalog/products/", {"page_size": 2, "ordering": "name"})
    assert [row["sku"] for row in by_name.data["results"]] == ["CLICK-0", "Nimbus9-0"]
