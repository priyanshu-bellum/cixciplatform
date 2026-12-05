"""Vendor Activity records CIXCI -> vendor requests and vendor -> CIXCI webhooks with masked bodies."""
import hashlib
import hmac
import json
import time

import pytest
from django.test import Client

from apps.integration import catalog_transport as transport
from apps.integration.catalog_transport import CatalogTransportError
from apps.integration.models import VendorRequestLog
from apps.integration.vendor_activity import mask, vendor_activity
from tests.test_accepted_order_purchase_lines import accepted_order  # noqa: F401 (fixture)
from tests.test_outbound_webhook import _make_company, _make_connection

pytestmark = pytest.mark.django_db
URL = "/api/v1/integration/operations/vendor-requests/"


def fake_vendor(monkeypatch, status, payload, request_id="req-1"):
    body = json.dumps(payload).encode()

    class Answer:
        def __init__(self):
            self.status, self._chunks = status, [body, b""]
        def getheader(self, name, default=None):
            return {"X-Request-Id": request_id, "Content-Type": "application/json"}.get(name, default)
        def read(self, size=-1):
            return self._chunks.pop(0) if self._chunks else b""

    class Connection:
        sock = None
        def __init__(self, *args, **kwargs): pass
        def request(self, *args, **kwargs): pass
        def getresponse(self): return Answer()
        def close(self): pass

    monkeypatch.setattr(transport, "PinnedHTTPSConnection", Connection)
    monkeypatch.setattr(transport, "public_target", lambda url, **kwargs: ("shop.balajibrands.com", "/api/v1/orders", ["203.0.113.5"]))


ORDER = {"po_number": "CX-1", "ship_to": {"address": {"name": "Ada Lovelace", "line1": "1 Main St", "city": "Houston", "state": "TX",
         "postal_code": "77381"}}, "lines": [{"sku": "SPK-1", "quantity": 2}]}


def test_mask_hides_personal_fields_and_secrets():
    masked = mask({"name": "Ada", "city": "Houston", "token": "abc", "data": {"secret": "whsec_1", "email": "a@b.c", "state": "TX"}})
    assert masked == {"name": "***", "city": "Houston", "token": "[REDACTED]", "data": {"secret": "[REDACTED]", "email": "***", "state": "TX"}}


def test_refused_order_is_recorded_with_the_vendor_message(monkeypatch):
    vendor = _make_company("Balaji Wireless")
    connection = _make_connection(vendor, endpoint="https://shop.balajibrands.com/api/v1/orders")
    fake_vendor(monkeypatch, 400, {"success": False, "error": {"code": "VALIDATION_ERROR", "message": "ship_to.address.state must be a 2-letter code"}})
    with vendor_activity("order_dispatch", vendor_company_id=vendor.id, po_number="CX-1", buyer_order_number="TELCO-1"):
        with pytest.raises(CatalogTransportError):
            transport.request_json(connection, {"dry_run": "true"}, method="POST", body=ORDER, accepted_statuses=(200, 201, 202))
    row = VendorRequestLog.objects.get()
    assert (row.direction, row.kind, row.status_code, row.error_code, row.provider_request_id) == ("outbound", "order_dispatch", 400, "VALIDATION_ERROR", "req-1")
    assert "2-letter code" in row.error_message and row.vendor_name == "Balaji Wireless"
    assert row.url == "https://shop.balajibrands.com/api/v1/orders" and "dry_run" in row.query
    sent = json.loads(row.request_body)
    assert sent["ship_to"]["address"] == {"name": "***", "line1": "***", "city": "Houston", "state": "TX", "postal_code": "77381"}
    assert "VALIDATION_ERROR" in row.response_body and "test_token_123" not in row.request_body + row.response_body
    assert (row.po_number, row.buyer_order_number) == ("CX-1", "TELCO-1")


def test_successful_call_is_recorded_and_calls_without_a_context_are_not(monkeypatch):
    vendor = _make_company("Balaji Wireless")
    connection = _make_connection(vendor, endpoint="https://shop.balajibrands.com/api/v1/orders")
    fake_vendor(monkeypatch, 200, {"success": True, "data": {"result": "dry_run", "ship_to": {"addressee": "Store 17"}}})
    transport.request_json(connection, method="POST", body=ORDER, accepted_statuses=(200,))
    assert not VendorRequestLog.objects.exists()
    fake_vendor(monkeypatch, 200, {"success": True, "data": {"result": "dry_run", "ship_to": {"addressee": "Store 17"}}})
    with vendor_activity("order_dispatch", vendor_company_id=vendor.id):
        transport.request_json(connection, method="POST", body=ORDER, accepted_statuses=(200,))
    row = VendorRequestLog.objects.get()
    assert row.status_code == 200 and row.error_code == "" and '"addressee": "***"' in row.response_body


def test_webhooks_are_recorded_accepted_and_refused(admin_client):
    from apps.integration.commerce_models import VendorCommerceProfile
    vendor = _make_company("Balaji Wireless")
    connection = _make_connection(vendor, endpoint="https://shop.balajibrands.com/api/v1/catalog")
    created = admin_client.post("/api/v1/integration/vendor-commerce-profiles/", {"vendor_company": str(vendor.id),
        "connection": str(connection.id), "adapter": "balaji", "mode": "test"}, format="json")
    profile_id = created.data["id"]
    assert admin_client.patch(f"/api/v1/integration/vendor-commerce-profiles/{profile_id}/",
                              {"webhook_enabled": True, "webhook_secret": "whsec_test"}, format="json").status_code == 200
    url = f"/api/v1/integration/webhooks/{VendorCommerceProfile.objects.get(pk=profile_id).receiver_id}/"
    body = json.dumps({"id": "evt_1", "type": "shipment.created", "test": True, "data": {"shipment": {
        "shipment_number": "IF1", "po_number": "CX-9", "tracking": [{"number": "1Z"}]}}}).encode()
    stamp = str(int(time.time()))
    good = hmac.new(b"whsec_test", stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    assert Client().post(url, body, content_type="application/json", HTTP_BALAJI_SIGNATURE=f"t={stamp},v1={good}").status_code == 200
    assert Client().post(url, body, content_type="application/json", HTTP_BALAJI_SIGNATURE=f"t={stamp},v1={'0' * 64}").status_code == 401
    rows = list(VendorRequestLog.objects.filter(direction="inbound").order_by("created_at"))
    assert [(row.status_code, row.event_type, row.po_number) for row in rows] == [(200, "shipment.created", "CX-9"), (401, "shipment.created", "CX-9")]
    assert rows[1].error_code == "invalid_signature" and rows[0].vendor_name == "Balaji Wireless"


def test_admin_list_filters_summary_and_access(admin_client, buyer_client, monkeypatch):
    vendor = _make_company("Balaji Wireless")
    connection = _make_connection(vendor, endpoint="https://shop.balajibrands.com/api/v1/orders")
    fake_vendor(monkeypatch, 400, {"success": False, "error": {"code": "VALIDATION_ERROR", "message": "bad"}})
    with vendor_activity("order_dispatch", vendor_company_id=vendor.id, po_number="CX-77"):
        with pytest.raises(CatalogTransportError):
            transport.request_json(connection, method="POST", body=ORDER, accepted_statuses=(200,))
    assert buyer_client.get(URL).status_code == 403
    assert [row["po_number"] for row in admin_client.get(URL, {"status": "errors"}).data["results"]] == ["CX-77"]
    assert admin_client.get(URL, {"search": "CX-77"}).data["results"][0]["error_code"] == "VALIDATION_ERROR"
    summary = admin_client.get(URL + "summary/").data
    assert summary["errors"] == 1 and summary["vendors"][0]["vendor_name"] == "Balaji Wireless"


def test_order_trace_shows_the_buyer_order_and_its_vendor_requests(admin_client, accepted_order, monkeypatch):  # noqa: F811
    suborder = accepted_order.routed_suborders.get()
    VendorRequestLog.objects.create(direction="outbound", kind="order_dispatch", order_id=accepted_order.pk, status_code=200,
                                    po_number="CX-T", method="POST", url="https://shop.balajibrands.com/api/v1/orders")
    trace = admin_client.get(URL + "order-trace/", {"order": "LINES-1"}).data
    assert trace["order"]["buyer_order_number"] == "LINES-1" and trace["order"]["lines"][0]["sku"] == "LINE-SKU-1"
    assert trace["order"]["shipping"]["first_name"] == "***" and trace["order"]["shipping"]["city"] == "Austin"
    assert [row["kind"] for row in trace["vendor_requests"]] == ["order_dispatch"]
    assert trace["suborders"][0]["suborder_id"] == str(suborder.pk)
    assert admin_client.get(URL + "order-trace/", {"order": "NOPE"}).status_code == 404


def test_every_order_attempt_is_visible_even_when_nothing_was_sent(accepted_order, admin_user):  # noqa: F811
    """Setup missing, preview mode and invalid data used to leave no trace in Vendor Activity."""
    from copy import deepcopy
    from unittest import mock
    from apps.integration.commerce_config import BALAJI_COMMERCE_CONFIG
    from apps.integration.commerce_models import SupplierOrderDispatch, VendorCommerceProfile
    from apps.integration.order_dispatch import process_supplier_dispatch, request_supplier_dispatch
    suborder = accepted_order.routed_suborders.get()
    with mock.patch("apps.integration.order_dispatch.publish_dispatch"):
        dispatch = request_supplier_dispatch(suborder.pk)  # no commerce profile yet
    row = VendorRequestLog.objects.get(kind="order_not_sent")
    assert (row.error_code, row.order_id, row.dispatch_id) == ("SUPPLIER_ORDER_SETUP_REQUIRED", accepted_order.pk, dispatch.pk)

    vendor_company_id = suborder.vendor_company_reference
    from apps.tenant.models import Company
    vendor = Company.objects.get(pk=vendor_company_id)
    vendor.external_id = '{"integration_mode": "api"}'; vendor.save()
    config = deepcopy(BALAJI_COMMERCE_CONFIG)
    config["ship_to"] = {"mode": "address", "address_id": None, "store_id": ""}
    profile = VendorCommerceProfile.objects.create(connection=_make_connection(vendor, endpoint="https://shop.balajibrands.com/api/v1/catalog"),
        vendor_company=vendor, adapter="balaji", mode="preview", order_enabled=True, config=config, updated_by=admin_user)
    with mock.patch("apps.integration.order_dispatch.publish_dispatch"):
        dispatch = request_supplier_dispatch(suborder.pk, retry=True)
    process_supplier_dispatch(dispatch.pk)
    preview = VendorRequestLog.objects.filter(kind="order_not_sent", error_code="PREVIEW_ONLY").get()
    assert '"state": "TX"' in preview.request_body and '"line1": "***"' in preview.request_body

    # A test-mode attempt with no ship-to is stopped before any request reaches the vendor.
    config["ship_to"] = {"mode": "unconfigured", "address_id": None, "store_id": ""}
    VendorCommerceProfile.objects.filter(pk=profile.pk).update(mode="test", config=config)
    SupplierOrderDispatch.objects.filter(pk=dispatch.pk).update(status="failed", config_snapshot={}, profile=None)
    with mock.patch("apps.integration.order_dispatch.publish_dispatch"):
        dispatch = request_supplier_dispatch(suborder.pk, retry=True)
    process_supplier_dispatch(dispatch.pk)
    stopped = VendorRequestLog.objects.filter(kind="order_not_sent", error_code="SUPPLIER_CONFIGURATION_REQUIRED").get()
    assert "ship-to" in stopped.error_message
