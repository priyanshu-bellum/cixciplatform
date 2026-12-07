"""TASK-051: the buyer hears about each vendor's shipment as soon as that vendor reports
it, not only when every vendor of the order has shipped."""
import io
from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone

from apps.fulfillment.models import BuyerUpdateReadySignal
from apps.integration.buyer_webhooks import BuyerWebhookDelivery, BuyerWebhookEndpoint, new_secret, seal
from apps.notification.models import InAppNotification
from apps.routing.models import RoutedSuborder
from tests.test_accepted_order_purchase_lines import accepted_order  # noqa: F401 (fixture)
from tests.test_outbound_webhook import _make_company

pytestmark = pytest.mark.django_db
HEADER = ("Buyer,First Name,Last Name,Address 1,Address 2,City,State,Zip Code,Suborder,SKU,UPC,Quantity,"
          "Vendor Confirmation Number,Shipping Carrier,Shipping Tracking Number,Shipped Date,Delivered Date\n")


@pytest.fixture(autouse=True)
def quiet():
    with mock.patch("apps.integration.buyer_webhooks.publish"), \
         mock.patch("apps.notification.broadcast.broadcast_notification"):
        yield


@pytest.fixture
def endpoint(buyer_user):
    return BuyerWebhookEndpoint.objects.create(company=buyer_user.entity.company, url="https://buyer.example.com/hook",
                                               encrypted_secret=seal(new_secret()))


def import_row(admin_client, suborder, tracking, delivered=False):
    day = (timezone.now() - timedelta(days=1)).date().strftime("%m/%d/%Y")
    csv = HEADER + (f"Buyer Corp,Ada,Lovelace,1 Main Street,,Austin,TX,78701,{suborder.pk},LINE-SKU-1,810000000002,2,"
                    f"VND-1,FedEx,{tracking},{day},{day if delivered else ''}\n")
    file = io.BytesIO(csv.encode()); file.name = "shipping.csv"
    response = admin_client.post("/api/v1/routing/orders/import-shipping/", {"file": file, "confirm": "true"},
                                 format="multipart")
    assert response.status_code == 200, response.data


def events(kind):
    return list(BuyerWebhookDelivery.objects.filter(event_type=kind).order_by("created_at"))


def second_vendor(order):
    other = _make_company("Second Vendor", "vendor")
    return RoutedSuborder.objects.create(order=order, vendor_company_reference=other.pk, status="placed",
                                         routing_snapshot={"po_number": f"CX-{order.pk}-2", "order_lines": []})


def test_each_vendor_shipment_is_announced_at_once(accepted_order, admin_client, buyer_client, buyer_user, endpoint):  # noqa: F811
    first = accepted_order.routed_suborders.get()
    second_vendor(accepted_order)
    import_row(admin_client, first, "TRK-1")

    [shipped] = events("order.vendor_shipped")
    data = shipped.payload["data"]
    assert data["buyer_order_number"] == "LINES-1"
    assert (data["shipment"]["suborder_id"], data["shipment"]["shipping_carrier"], data["shipment"]["tracking_number"]) == (
        str(first.pk), "FedEx", "TRK-1")
    assert [(line["sku"], line["quantity"]) for line in data["shipment"]["lines"]] == [("LINE-SKU-1", 2)]
    assert "vendor_unit_price_snapshot" not in str(data)
    assert data["progress"] == {"vendor_count": 2, "shipped_vendor_count": 1, "delivered_vendor_count": 0}
    # The whole-order event still waits for the second vendor.
    assert events("order.shipment_complete") == []
    assert BuyerUpdateReadySignal.objects.get(order_reference=accepted_order.pk, update_kind="shipment").all_vendors_confirmed is False

    note = InAppNotification.objects.get(recipient=buyer_user, event_type="fulfillment.order.vendor_shipped")
    assert "FedEx TRK-1" in note.body and "1 of 2 shipments sent" in note.body
    assert "Vendor" not in note.body and "vendor_name" not in str(data["shipment"])
    assert note.link == f"/orders?order={accepted_order.pk}"

    order = buyer_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data
    assert order["shipment_progress"] == {"vendor_count": 2, "shipped_vendor_count": 1, "delivered_vendor_count": 0}


def test_repeats_are_quiet_and_corrections_and_delivery_are_announced(accepted_order, admin_client, buyer_user, endpoint):  # noqa: F811
    suborder = accepted_order.routed_suborders.get()
    import_row(admin_client, suborder, "TRK-1")
    import_row(admin_client, suborder, "TRK-1")
    assert len(events("order.vendor_shipped")) == 1
    assert InAppNotification.objects.filter(recipient=buyer_user, event_type="fulfillment.order.vendor_shipped").count() == 1

    import_row(admin_client, suborder, "TRK-2")
    assert [e.payload["data"]["shipment"]["tracking_number"] for e in events("order.vendor_shipped")] == ["TRK-1", "TRK-2"]

    import_row(admin_client, suborder, "TRK-2", delivered=True)
    [delivered] = events("order.vendor_delivered")
    assert delivered.payload["data"]["progress"]["delivered_vendor_count"] == 1
    assert InAppNotification.objects.filter(recipient=buyer_user, event_type="fulfillment.order.vendor_delivered").count() == 1


def test_no_endpoint_still_tells_buyer_users(accepted_order, admin_client, buyer_user):  # noqa: F811
    import_row(admin_client, accepted_order.routed_suborders.get(), "TRK-1")
    assert BuyerWebhookDelivery.objects.count() == 0
    note = InAppNotification.objects.get(recipient=buyer_user, event_type="fulfillment.order.vendor_shipped")
    assert "shipments sent" not in note.body  # single-vendor order: no "1 of 1"


def test_buyer_api_docs_list_the_vendor_events(client):
    schema = client.get("/api/v1/buyer-schema/").json()
    order = schema["components"]["schemas"]["Order"]["properties"]
    assert order["shipment_progress"]["allOf"][0]["$ref"].endswith("/ShipmentProgress")
