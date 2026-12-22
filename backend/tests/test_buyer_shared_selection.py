"""User decision 2026-12-22: the buyer's selection drawer is one list per buyer company entity, shared by its
users on every device; other companies never see it."""
import pytest
from rest_framework.test import APIClient

from apps.catalog.models import BuyerSelectionItem
from apps.tenant.models import User
from tests.test_buyer_device_scoped_add import two_devices  # noqa: F401  (fixture)
from tests.test_device_market_scope import other_buyer

pytestmark = pytest.mark.django_db
URL = "/api/v1/catalog/buyer-selection/"


def items(response):
    assert response.status_code == 200, response.data
    return response.data["items"]


def test_one_list_for_the_buyer_team_on_every_device(two_devices, buyer_user, buyer_client, vendor_client):
    product, iphone18, iphone16 = two_devices
    teammate = User.objects.create_user(email="teammate@buyer.test", entity=buyer_user.entity, password="x-Password-1")
    phone = APIClient()
    phone.force_authenticate(teammate)

    listed = items(buyer_client.post(f"{URL}add/", {"product_ids": [str(product.pk)], "device_id": str(iphone18.pk)}, format="json"))
    assert [(row["product_id"], row["device_id"], row["chosen"]) for row in listed] == [(str(product.pk), str(iphone18.pk), None)]
    seen = items(phone.get(URL))                                             # the teammate, on another device
    assert [row["product_id"] for row in seen] == [str(product.pk)] and seen[0]["added_by"]
    assert seen[0]["added_by_id"] == str(buyer_user.pk) and seen[0]["created_at"] and seen[0]["price_at_add"] is not None

    items(phone.post(f"{URL}choose/", {"product_id": str(product.pk), "device_ids": [str(iphone16.pk)]}, format="json"))
    assert items(buyer_client.get(URL))[0]["chosen"] == [str(iphone16.pk)]
    items(buyer_client.post(f"{URL}add/", {"product_ids": [str(product.pk)]}, format="json"))     # listed once
    assert BuyerSelectionItem.objects.count() == 1

    _, _, stranger = other_buyer("Telco Cellular", "mvno")
    assert items(stranger.get(URL)) == []                                    # another company sees nothing
    items(stranger.post(f"{URL}clear/", {}, format="json"))
    assert len(items(buyer_client.get(URL))) == 1
    assert vendor_client.get(URL).status_code == 403

    assert items(phone.post(f"{URL}remove/", {"product_ids": [str(product.pk)]}, format="json")) == []
    assert items(buyer_client.get(URL)) == []


def test_bad_input_is_refused(buyer_client, two_devices):
    product, _, _ = two_devices
    assert buyer_client.post(f"{URL}add/", {"product_ids": ["nope"]}, format="json").status_code == 400
    assert buyer_client.post(f"{URL}choose/", {"product_id": str(product.pk), "device_ids": []}, format="json").status_code == 400
