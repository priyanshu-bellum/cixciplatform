"""TASK-047: a buyer sees the vendor refusing its order and can correct the address and resend.

The buyer's order was accepted before the vendor was called; when the vendor refused it
(Balaji INVALID_ADDRESS: ZIP 20176 is in VA, not VT) only CIXCI admins could see it.
"""
import json
import secrets
from copy import deepcopy
from unittest import mock

import pytest
from rest_framework.test import APIClient

from apps.integration.commerce_config import BALAJI_COMMERCE_CONFIG
from apps.integration.commerce_models import SupplierOrderDispatch, VendorCommerceProfile
from apps.integration.order_dispatch import accepted_request_values, process_supplier_dispatch, request_supplier_dispatch
from apps.integration.order_submission import provider_refused
from apps.notification.models import InAppNotification
from apps.routing.models import ShippingCorrection
from tests.test_accepted_order_purchase_lines import accepted_order  # noqa: F401 (fixture)
from tests.test_outbound_webhook import _make_company, _make_connection, _make_entity, _make_user
from tests.test_vendor_activity import fake_vendor

pytestmark = pytest.mark.django_db
REFUSAL = {"success": False, "error": {"code": "INVALID_ADDRESS", "message": "ship_to.address.postal_code 20176 is in VA, not VT."}}
CORRECTED = {"first_name": "Richard", "last_name": "Houston", "address1": "585 Kalmia Sq", "city": "Leesburg",
             "state": "VA", "zip_code": "20176"}


@pytest.fixture
def balaji(accepted_order, admin_user):  # noqa: F811
    from apps.tenant.models import Company
    suborder = accepted_order.routed_suborders.get()
    vendor = Company.objects.get(pk=suborder.vendor_company_reference)
    vendor.external_id = '{"integration_mode": "api"}'
    vendor.save()
    config = deepcopy(BALAJI_COMMERCE_CONFIG)
    config["ship_to"] = {"mode": "address", "address_id": None, "store_id": ""}
    VendorCommerceProfile.objects.create(connection=_make_connection(vendor, endpoint="https://shop.balajibrands.com/api/v1/catalog"),
        vendor_company=vendor, adapter="balaji", mode="test", order_enabled=True, config=config, updated_by=admin_user)
    return suborder


@pytest.fixture(autouse=True)
def quiet_side_effects():
    with mock.patch("apps.integration.order_dispatch.publish_dispatch"), \
         mock.patch("apps.integration.order_dispatch._reserve_request"), \
         mock.patch("apps.integration.buyer_webhooks.publish"), \
         mock.patch("apps.notification.broadcast.broadcast_notification"):
        yield


def send(suborder, monkeypatch, status, answer, capture):
    fake_vendor(monkeypatch, status, answer)
    with capture(execute=True):
        dispatch = request_supplier_dispatch(suborder.pk, retry=True)
        process_supplier_dispatch(dispatch.pk)
    return SupplierOrderDispatch.objects.get(pk=dispatch.pk)


def company_admin(user):
    from apps.tenant.models import CompanyUserMembership
    CompanyUserMembership.objects.update_or_create(user=user, company=user.entity.company,
        defaults={"entity": user.entity, "status": "active", "is_company_admin": True})


def test_buyer_sees_the_vendor_refusal_and_is_told(balaji, accepted_order, buyer_client, buyer_user,  # noqa: F811
                                                   monkeypatch, django_capture_on_commit_callbacks):
    from apps.integration.buyer_webhooks import BuyerWebhookDelivery, BuyerWebhookEndpoint, new_secret, seal
    BuyerWebhookEndpoint.objects.create(company=buyer_user.entity.company, url="https://buyer.example.com/hook",
                                        encrypted_secret=seal(new_secret()))
    dispatch = send(balaji, monkeypatch, 400, REFUSAL, django_capture_on_commit_callbacks)
    assert dispatch.status == "failed"

    order = buyer_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data
    [item] = order["vendor_submissions"]
    assert (item["state"], item["test_mode"], item["reason_code"], item["can_correct_shipping"]) == ("action_needed", True, "INVALID_ADDRESS", True)
    assert "20176 is in VA, not VT" in item["vendor_message"] and "20176 is in VA" in item["message"]
    assert order["needs_attention"] is True
    assert order["can_correct_shipping"] is False  # a plain buyer user is not the company admin
    listed = buyer_client.get("/api/v1/routing/orders/").data
    listed = listed.get("results", listed) if isinstance(listed, dict) else listed
    assert [row["needs_attention"] for row in listed] == [True]

    note = InAppNotification.objects.get(recipient=buyer_user)
    assert note.event_type == "routing.order.vendor_rejected" and note.title.startswith("Test: ")
    assert note.link == f"/orders?order={accepted_order.pk}" and "20176 is in VA" in note.body
    delivery = BuyerWebhookDelivery.objects.get(event_type="order.vendor_rejected")
    assert delivery.payload["data"]["buyer_order_number"] == "LINES-1"
    assert delivery.payload["data"]["submission"]["state"] == "action_needed"


def test_technical_failure_shows_a_generic_message_and_tells_admins(balaji, accepted_order, buyer_client, buyer_user,  # noqa: F811
                                                                    admin_user, monkeypatch, django_capture_on_commit_callbacks):
    dispatch = send(balaji, monkeypatch, 401, {"success": False, "error": {"code": "UNAUTHORIZED", "message": "bad key k_123"}},
                    django_capture_on_commit_callbacks)
    assert dispatch.status == "failed"
    [item] = buyer_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data["vendor_submissions"]
    assert item["state"] == "issue" and item["vendor_message"] == "" and "k_123" not in json.dumps(item)
    assert item["can_correct_shipping"] is False
    assert not InAppNotification.objects.filter(recipient=buyer_user).exists()
    assert InAppNotification.objects.get(recipient=admin_user).event_type == "integration.supplier_order.failed"


def test_company_admin_corrects_the_address_and_the_order_is_sent_again(balaji, accepted_order, buyer_client, buyer_user,  # noqa: F811
                                                                         monkeypatch, django_capture_on_commit_callbacks):
    send(balaji, monkeypatch, 400, REFUSAL, django_capture_on_commit_callbacks)
    url = f"/api/v1/routing/orders/{accepted_order.pk}/correct-shipping/"
    assert buyer_client.post(url, CORRECTED, format="json").status_code == 403  # not a company admin
    company_admin(buyer_user)
    assert buyer_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data["can_correct_shipping"] is True
    bad = buyer_client.post(url, {**CORRECTED, "zip_code": "2017"}, format="json")
    assert bad.status_code == 400 and "Invalid US zip code" in str(bad.data)
    wrong_state = buyer_client.post(url, {**CORRECTED, "state": "VT"}, format="json")
    assert wrong_state.status_code == 400 and "20176 is in VA, not VT" in str(wrong_state.data)

    with django_capture_on_commit_callbacks(execute=True):
        response = buyer_client.post(url, CORRECTED, format="json")
    assert response.status_code == 200, response.data
    assert response.data["resent_po_numbers"] == [f"CX-{balaji.pk}"]
    assert response.data["vendor_submissions"][0]["state"] == "sending"

    balaji.refresh_from_db()
    assert balaji.routing_snapshot["customer_shipping"]["state"] == "TX"  # accepted evidence unchanged
    correction = ShippingCorrection.objects.get()
    assert (correction.source, correction.reason_code, correction.actor) == ("panel", "INVALID_ADDRESS", buyer_user)
    dispatch = SupplierOrderDispatch.objects.get(suborder=balaji)
    assert dispatch.status == "queued" and dispatch.request_hash == ""
    address = accepted_request_values(dispatch)["ship_to"]["address"]
    assert (address["name"], address["line1"], address["state"], address["postal_code"]) == ("Richard Houston", "585 Kalmia Sq", "VA", "20176")
    order = buyer_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data
    assert (order["address1"], order["state"]) == ("585 Kalmia Sq", "VA")
    from apps.audit.models import AuditRecord
    record = AuditRecord.objects.get(event_code="routing.order.shipping_corrected")
    assert "585 Kalmia" not in record.event_description

    # The vendor accepts the corrected order; nothing is left to correct.
    fake_vendor(monkeypatch, 200, {"success": True, "data": {"result": "dry_run", "order_number": "SO-1"}})
    with django_capture_on_commit_callbacks(execute=True):
        process_supplier_dispatch(dispatch.pk)
    assert buyer_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data["vendor_submissions"][0]["state"] in ("sent", "waiting")
    assert buyer_client.post(url, CORRECTED, format="json").status_code == 400


def test_buyer_api_key_can_correct_and_other_parties_cannot(balaji, accepted_order, buyer_user, vendor_client,  # noqa: F811
                                                            monkeypatch, django_capture_on_commit_callbacks):
    from apps.integration.models import CompanyAPIKey
    send(balaji, monkeypatch, 400, REFUSAL, django_capture_on_commit_callbacks)
    url = f"/api/v1/routing/orders/{accepted_order.pk}/correct-shipping/"
    assert vendor_client.post(url, CORRECTED, format="json").status_code in (403, 404)
    assert vendor_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data["vendor_submissions"] == []

    other = _make_user(_make_entity(_make_company("Other Buyer", "buyer")), "other@buyer.test")
    stranger = APIClient()
    stranger.force_authenticate(user=other)
    assert stranger.post(url, CORRECTED, format="json").status_code == 404

    key = CompanyAPIKey.objects.create(company_scope_reference=buyer_user.entity.company_id, label="Storefront",
                                       token=f"cixci_key_{secrets.token_hex(24)}")
    with django_capture_on_commit_callbacks(execute=True):
        response = APIClient().post(url, {"customer_first_name": "Richard", "customer_last_name": "Houston",
            "address_1": "585 Kalmia Sq", "city": "Leesburg", "state": "VA", "zip": "20176"}, format="json",
            HTTP_X_API_KEY=key.token)
    assert response.status_code == 200, response.data
    assert ShippingCorrection.objects.get().source == "api"


def test_only_a_definitive_refusal_counts_as_safe_to_resend():
    def dispatch(status, http=None):
        return SupplierOrderDispatch(status=status, response_summary={"http_status": http} if http else {})
    assert provider_refused(dispatch("failed", 400)) and provider_refused(dispatch("failed", 422))
    assert provider_refused(dispatch("configuration_required"))
    assert not provider_refused(dispatch("failed", 503)) and not provider_refused(dispatch("failed", 429))
    assert not provider_refused(dispatch("failed")) and not provider_refused(dispatch("accepted", 200))


def test_buyer_api_docs_list_the_correction_and_vendor_answers(client):
    schema = client.get("/api/v1/buyer-schema/").json()
    operation = schema["paths"]["/api/v1/routing/orders/{id}/correct-shipping/"]["post"]
    assert operation["tags"] == ["3. Orders (Customer Purchases)"]
    assert operation["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/CorrectShippingRequest")
    order = schema["components"]["schemas"]["Order"]["properties"]
    assert order["vendor_submissions"]["items"]["$ref"].endswith("/VendorSubmission")
    assert order["needs_attention"]["type"] == "boolean"
    assert "action_needed" in schema["components"]["schemas"]["StateEnum"]["enum"] or any(
        "action_needed" in (value.get("enum") or []) for value in schema["components"]["schemas"].values())
