"""TASK-096 / BR-EXP-002: a product is added for the device the buyer shops for, and only the
devices it was added for go out as its compatibility (export file and storefront API)."""
import secrets

import pytest
from django.utils import timezone

from apps.catalog.models import BuyerProductExportDate, BuyerProductExportSelectionSnapshot
from tests.assortment import buyer_assortment_for, give_ready_image
from tests.test_buyer_profit_estimate import make_product

pytestmark = pytest.mark.django_db
ADD = "/api/v1/catalog/export-jobs/create_job/"
ADDED = "/api/v1/catalog/export-jobs/added_products/"


@pytest.fixture
def two_devices(buyer_user, vendor_company):
    """A product that fits two portfolio devices (an iPhone 18 Pro and an iPhone 16 Pro Max, say)."""
    first, second = buyer_assortment_for(buyer_user), buyer_assortment_for(buyer_user)
    product = make_product(vendor_company, "SCOPED-1", "25.00", "50.00")
    give_ready_image(product)
    first(product)
    second(product)
    return product, first.device, second.device


def add(client, product, *devices):
    return client.post(ADD, {"product_ids": [str(product.pk)], "device_ids": [str(device.pk) for device in devices]}, format="json")


def sent_devices(response):
    snapshot = BuyerProductExportSelectionSnapshot.objects.get(export_job_id=response.data["id"])
    return snapshot.exported_products_snapshot[0]["device_compatibility"]


def added_for(buyer_user, product):
    return {str(value) for value in BuyerProductExportDate.objects.filter(buyer_entity_reference=buyer_user.entity_id,
            product=product).values_list("device_reference", flat=True)}


def storefront_devices(client, buyer_user, product):
    token = f"cixci_key_{secrets.token_hex(24)}"
    from apps.integration.models import CompanyAPIKey
    CompanyAPIKey.objects.create(company_scope_reference=buyer_user.entity.company_id, label="Store", token=token)
    rows = client.get("/api/v1/catalog/products/", HTTP_X_API_KEY=token).data["results"]
    return sorted(row["device_id"] for row in next(row for row in rows if row["id"] == str(product.pk))["device_compatibility"])


def test_adding_for_one_device_sends_only_that_device(two_devices, buyer_user, buyer_client):
    product, iphone18, iphone16 = two_devices
    response = add(buyer_client, product, iphone18)
    assert response.status_code == 201, response.data
    assert sent_devices(response) == [str(iphone18)]
    assert added_for(buyer_user, product) == {str(iphone18.pk)}


def test_adding_for_a_second_device_sends_both_and_nothing_else(two_devices, buyer_user, buyer_client):
    product, iphone18, iphone16 = two_devices
    add(buyer_client, product, iphone18)
    again = add(buyer_client, product, iphone16)            # not "already added": new device
    assert again.status_code == 201, again.data
    assert sorted(sent_devices(again)) == sorted([str(iphone18), str(iphone16)])
    assert added_for(buyer_user, product) == {str(iphone18.pk), str(iphone16.pk)}
    assert add(buyer_client, product, iphone16).status_code == 409


def test_added_shows_only_under_the_device_it_was_added_for(two_devices, buyer_client):
    product, iphone18, iphone16 = two_devices
    add(buyer_client, product, iphone18)
    assert str(product.pk) in buyer_client.get(ADDED, {"device_id": str(iphone18.pk)}).data["product_ids"]
    assert str(product.pk) not in buyer_client.get(ADDED, {"device_id": str(iphone16.pk)}).data["product_ids"]
    listed = buyer_client.get("/api/v1/catalog/products/", {"device_id": str(iphone16.pk), "search": product.sku}).data["results"]
    assert listed[0]["exported_date"] is None
    picker = buyer_client.get("/api/v1/catalog/export-jobs/product_devices/", {"product_id": str(product.pk)}).data["devices"]
    assert {row["device_id"]: row["added"] for row in picker} == {str(iphone18.pk): True, str(iphone16.pk): False}


def test_the_storefront_api_lists_only_the_added_devices(two_devices, buyer_user, buyer_client, client):
    product, iphone18, iphone16 = two_devices
    add(buyer_client, product, iphone18)
    assert storefront_devices(client, buyer_user, product) == [str(iphone18.pk)]


def test_an_add_from_before_devices_were_recorded_is_left_as_it_was(two_devices, buyer_user, buyer_client, client):
    product, iphone18, iphone16 = two_devices
    BuyerProductExportDate.objects.create(buyer_reference=buyer_user.id, company_scope_reference=buyer_user.entity.company_id,
        buyer_entity_reference=buyer_user.entity_id, product=product, device_reference=None, exported_at=timezone.now())
    assert storefront_devices(client, buyer_user, product) == sorted([str(iphone18.pk), str(iphone16.pk)])
    assert str(product.pk) in buyer_client.get(ADDED).data["product_ids"]
    assert str(product.pk) not in buyer_client.get(ADDED, {"device_id": str(iphone18.pk)}).data["product_ids"]
    response = add(buyer_client, product, iphone18)          # adding it for a device again corrects what is sent
    assert response.status_code == 201 and sent_devices(response) == [str(iphone18)]


def test_no_device_chosen_adds_for_every_device_it_fits(two_devices, buyer_user, buyer_client):
    product, iphone18, iphone16 = two_devices
    response = add(buyer_client, product)
    assert response.status_code == 201, response.data
    assert added_for(buyer_user, product) == {str(iphone18.pk), str(iphone16.pk)}
    assert add(buyer_client, product, iphone16).status_code == 409


def test_a_device_outside_the_portfolio_is_refused(two_devices, buyer_client):
    from apps.devices.models import Device
    product, iphone18, _ = two_devices
    other = Device.objects.create(name="Not Mine", manufacturer=iphone18.manufacturer, device_type=iphone18.device_type,
                                  lifecycle_status="available")
    assert add(buyer_client, product, other).status_code == 400


def test_a_product_that_fits_none_of_the_chosen_devices_is_skipped_not_fatal(two_devices, buyer_user, buyer_client, vendor_company):
    product, iphone18, iphone16 = two_devices
    only16 = make_product(vendor_company, "SCOPED-2", "25.00", "50.00")
    give_ready_image(only16)
    from apps.catalog.models import ProductCompatibilityAssertion
    ProductCompatibilityAssertion.objects.filter(product=only16).delete()
    # only16 fits the second device only (same assortment rules as the first product)
    from apps.catalog.models import Product
    Product.objects.filter(pk=only16.pk).update(product_category=product.product_category, compatibility_mode="direct_device",
                                                compatibility_status="complete")
    ProductCompatibilityAssertion.objects.create(product=only16, device_reference=iphone16.pk, is_compatible=True,
        is_excluded=False, compatibility_basis="manual_assertion", match_status="Active",
        match_evidence={"explicit": {"active": True, "basis": "manual_assertion", "reason": "test"}})
    response = buyer_client.post(ADD, {"product_ids": [str(product.pk), str(only16.pk)], "device_ids": [str(iphone18.pk)]}, format="json")
    assert response.status_code == 201, response.data
    assert response.data["not_for_devices"] == [str(only16.pk)]
    assert added_for(buyer_user, product) == {str(iphone18.pk)} and added_for(buyer_user, only16) == set()
    refused = buyer_client.post(ADD, {"product_ids": [str(only16.pk)], "device_ids": [str(iphone18.pk)]}, format="json")
    assert refused.status_code == 400
