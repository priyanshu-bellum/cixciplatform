"""TASK-092: a product the buyer entity already added is not added again; the page shows it as added."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.catalog.models import BuyerProductExportJob, BuyerProductExportSelectionSnapshot
from tests.assortment import give_ready_image
from tests.test_buyer_profit_estimate import make_product as _make_product, offered  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db
ADD = "/api/v1/catalog/export-jobs/create_job/"


def make_product(vendor_company, sku, wholesale, msrp):
    product = _make_product(vendor_company, sku, wholesale, msrp)
    give_ready_image(product)   # an add job leaves out products without a ready image
    return product


def add(client, *products, device=None):
    body = {"product_ids": [str(product.pk) for product in products]}
    if device:
        body["device_id"] = str(device.pk)
    return client.post(ADD, body, format="json")


def jobs(buyer_user):
    return BuyerProductExportJob.objects.filter(buyer_entity_reference=buyer_user.entity_id).count()


def test_a_second_add_of_the_same_product_is_refused_as_already_added(vendor_company, buyer_user, buyer_client, offered):
    product = offered(make_product(vendor_company, "ONCE-1", "25.00", "50.00"))[0]
    first = add(buyer_client, product)
    assert first.status_code == 201, first.data
    assert first.data["already_added"] == []
    assert buyer_client.get(f"/api/v1/catalog/products/{product.pk}/").data["exported_date"]   # the page reads "Product Added"
    again = add(buyer_client, product)
    assert again.status_code == 409 and again.data["already_added"] == [str(product.pk)]
    assert jobs(buyer_user) == 1


def test_a_mixed_selection_adds_only_the_new_products(vendor_company, buyer_user, buyer_client, offered):
    old, new = offered(make_product(vendor_company, "ONCE-2", "25.00", "50.00"), make_product(vendor_company, "ONCE-3", "25.00", "50.00"))
    add(buyer_client, old)
    response = add(buyer_client, old, new)
    assert response.status_code == 201 and response.data["already_added"] == [str(old.pk)]
    snapshot = BuyerProductExportSelectionSnapshot.objects.get(export_job_id=response.data["id"])
    assert snapshot.product_ids == [str(new.pk)]


def test_added_for_a_device_counts_as_added_on_the_product_page(vendor_company, buyer_client, offered):
    product = offered(make_product(vendor_company, "ONCE-4", "25.00", "50.00"))[0]
    assert add(buyer_client, product, device=offered.device).status_code == 201
    assert add(buyer_client, product).status_code == 409          # no device: added for any device


def _waiting_job(buyer_user, product, age=timedelta(0)):
    job = BuyerProductExportJob.objects.create(buyer_reference=buyer_user.id, company_scope_reference=buyer_user.entity.company_id,
        buyer_entity_reference=buyer_user.entity_id, requested_by=buyer_user.id, portfolio_snapshot_reference=buyer_user.id,
        status="pending", created_at=timezone.now() - age)
    BuyerProductExportSelectionSnapshot.objects.create(export_job=job, product_ids=[str(product.pk)],
        portfolio_snapshot_reference=buyer_user.id)
    return job


def test_a_product_waiting_in_an_add_job_is_not_added_twice(vendor_company, buyer_user, buyer_client, offered):
    product = offered(make_product(vendor_company, "ONCE-5", "25.00", "50.00"))[0]
    _waiting_job(buyer_user, product)
    assert add(buyer_client, product).status_code == 409


def test_a_job_stuck_for_hours_does_not_block_the_product(vendor_company, buyer_user, buyer_client, offered):
    product = offered(make_product(vendor_company, "ONCE-6", "25.00", "50.00"))[0]
    _waiting_job(buyer_user, product, age=timedelta(hours=3))
    assert add(buyer_client, product).status_code == 201


def test_added_list_has_added_and_waiting_products_without_a_device_filter(vendor_company, buyer_user, buyer_client, offered):
    done, waiting, other = offered(make_product(vendor_company, "ONCE-7", "25.00", "50.00"),
                                   make_product(vendor_company, "ONCE-8", "25.00", "50.00"),
                                   make_product(vendor_company, "ONCE-9", "25.00", "50.00"))
    add(buyer_client, done, device=offered.device)
    _waiting_job(buyer_user, waiting)
    ids = buyer_client.get("/api/v1/catalog/export-jobs/added_products/").data["product_ids"]
    assert set(ids) == {str(done.pk), str(waiting.pk)}
    per_device = buyer_client.get("/api/v1/catalog/export-jobs/added_products/", {"device_id": str(offered.device.pk)}).data["product_ids"]
    assert str(done.pk) in per_device and str(other.pk) not in per_device
