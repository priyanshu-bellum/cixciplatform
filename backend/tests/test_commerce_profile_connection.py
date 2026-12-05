"""A commerce profile must run on its own vendor's catalog API connection."""
import pytest

from tests.test_outbound_webhook import _make_company, _make_connection

pytestmark = pytest.mark.django_db
URL = "/api/v1/integration/vendor-commerce-profiles/"


def test_profile_refuses_another_vendors_connection_and_lists_the_vendors_own(admin_client):
    balaji, other = _make_company("Balaji Wireless"), _make_company("Other Vendor")
    own, foreign = _make_connection(balaji), _make_connection(other)
    listed = admin_client.get("/api/v1/integration/vendor-catalog-connections/", {"vendor_company": str(balaji.id), "paginate": "false"}).data
    listed = listed.get("results", listed) if isinstance(listed, dict) else listed
    assert [row["id"] for row in listed] == [str(own.id)] or [str(row["id"]) for row in listed] == [str(own.id)]

    body = {"vendor_company": str(balaji.id), "adapter": "generic_json", "mode": "preview"}
    refused = admin_client.post(URL, {**body, "connection": str(foreign.id)}, format="json")
    assert refused.status_code == 400 and "this vendor" in str(refused.data)
    created = admin_client.post(URL, {**body, "connection": str(own.id)}, format="json")
    assert created.status_code == 201, created.data
    # The URL is available before webhooks are on, so it can be registered with the vendor.
    url = created.data["webhook_url"]
    assert url.startswith("/api/v1/integration/webhooks/") and created.data["has_webhook_secret"] is False
    from django.test import Client
    assert Client().post(url, "{}", content_type="application/json").status_code == 404  # not accepting yet
    # Turning webhooks on needs the vendor's signing secret.
    profile = created.data["id"]
    assert admin_client.patch(f"{URL}{profile}/", {"webhook_enabled": True}, format="json").status_code == 400
    enabled = admin_client.patch(f"{URL}{profile}/", {"webhook_enabled": True, "webhook_secret": "from-balaji"}, format="json")
    assert enabled.status_code == 200 and enabled.data["has_webhook_secret"] is True and enabled.data["webhook_url"] == url


def test_balaji_profile_takes_the_balaji_template_and_the_chosen_ship_to(admin_client):
    balaji = _make_company("Balaji Wireless")
    connection = _make_connection(balaji, endpoint="https://shop.balajibrands.com/api/v1/catalog")
    created = admin_client.post(URL, {"vendor_company": str(balaji.id), "connection": str(connection.id), "adapter": "balaji",
                                      "mode": "test", "order_enabled": True, "polling_enabled": True}, format="json")
    assert created.status_code == 201, created.data
    config = created.data["config"]
    assert config["order"]["path"] == "/api/v1/orders" and config["order"]["dry_run_query"] == {"dry_run": "true"}
    assert config["ship_to"]["mode"] == "unconfigured"
    updated = admin_client.patch(f"{URL}{created.data['id']}/", {"ship_to": {"mode": "address"}}, format="json")
    assert updated.status_code == 200, updated.data
    assert updated.data["config"]["ship_to"] == {"mode": "address", "address_id": None, "store_id": ""}
    assert updated.data["config"]["order"]["path"] == "/api/v1/orders"


def test_register_rotate_and_test_the_balaji_webhook(admin_client):
    import hashlib, hmac, json, time
    from unittest import mock
    from apps.integration.commerce_models import VendorCommerceProfile
    balaji = _make_company("Balaji Wireless")
    connection = _make_connection(balaji, endpoint="https://shop.balajibrands.com/api/v1/catalog")
    profile_id = admin_client.post(URL, {"vendor_company": str(balaji.id), "connection": str(connection.id), "adapter": "balaji",
                                         "mode": "test"}, format="json").data["id"]
    register = f"{URL}{profile_id}/register-webhook/"
    assert admin_client.post(register, {"origin": "http://testnew.cixci.com"}, format="json").status_code == 400

    calls = []

    def vendor(transport, params=None, *, method="GET", body=None, accepted_statuses=(200,), extra_headers=None):
        calls.append((transport.endpoint_url, body))
        if transport.endpoint_url.endswith("/rotate-secret"):
            return 200, {"success": True, "data": {"endpoint": {"id": "cwe_1"}, "secret": "whsec_rotated_secret"}}
        if transport.endpoint_url.endswith("/test"):
            return 200, {"success": True, "data": {"event_id": "evt_1", "delivered": True, "status_code": 204, "error": None}}
        return 201, {"success": True, "data": {"endpoint": {"id": "cwe_1", "mode": "test"}, "secret": "whsec_first_secret"}}

    with mock.patch("apps.integration.catalog_transport.request_json", side_effect=vendor):
        done = admin_client.post(register, {"origin": "https://testnew.cixci.com"}, format="json")
        assert done.status_code == 200, done.data
        assert "whsec_first_secret" not in json.dumps(done.data), done.data
        assert done.data["secret_prefix"] == "whsec_firs"
        assert calls[0][0] == "https://shop.balajibrands.com/api/v1/webhooks"
        assert calls[0][1]["url"].endswith(f"/api/v1/integration/webhooks/{VendorCommerceProfile.objects.get(pk=profile_id).receiver_id}/")
        assert "shipment.created" in calls[0][1]["events"]
        profile = VendorCommerceProfile.objects.get(pk=profile_id)
        assert profile.webhook_enabled and profile.provider_webhook_id == "cwe_1" and profile.encrypted_webhook_secret
        assert admin_client.post(register, {"origin": "https://testnew.cixci.com"}, format="json").status_code == 400
        tested = admin_client.post(f"{URL}{profile_id}/test-webhook/", {"type": "shipment.created"}, format="json")
        assert tested.status_code == 200 and tested.data["delivered"] is True and calls[-1][0].endswith("/api/v1/webhooks/cwe_1/test")
        rotated = admin_client.post(f"{URL}{profile_id}/rotate-webhook-secret/", {}, format="json")
        assert rotated.status_code == 200 and rotated.data["secret_prefix"] == "whsec_rota"

    # An event signed by Balaji with the current secret is accepted by the receiver.
    from django.test import Client
    body = json.dumps({"id": "evt_9", "type": "shipment.created", "created_at": "2026-12-05T00:00:00Z", "test": True,
                       "customer_id": 1, "data": {"shipment": {"shipment_number": "IF1", "order_number": "SO1", "tracking": []}}}).encode()
    stamp = str(int(time.time()))
    signature = hmac.new(b"whsec_rotated_secret", stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    url = f"/api/v1/integration/webhooks/{VendorCommerceProfile.objects.get(pk=profile_id).receiver_id}/"
    accepted = Client().post(url, body, content_type="application/json", HTTP_BALAJI_SIGNATURE=f"t={stamp},v1={signature}")
    assert accepted.status_code in (200, 202), accepted.content
    refused = Client().post(url, body, content_type="application/json", HTTP_BALAJI_SIGNATURE=f"t={stamp},v1={'0' * 64}")
    assert refused.status_code == 401


def test_any_vendor_can_register_through_its_configured_webhook_api(admin_client):
    from copy import deepcopy
    from unittest import mock
    from apps.integration.commerce_models import VendorCommerceProfile
    vendor = _make_company("Acme Accessories")
    connection = _make_connection(vendor, endpoint="https://api.acme.example/catalog")
    created = admin_client.post(URL, {"vendor_company": str(vendor.id), "connection": str(connection.id), "adapter": "generic_json",
                                      "mode": "preview"}, format="json")
    profile_id = created.data["id"]
    config = deepcopy(created.data["config"])
    # A route without the {id} placeholder is refused by the config editor.
    config["webhook"].update(registration_path="/hooks", rotate_secret_route="/hooks/rotate")
    bad = admin_client.patch(f"{URL}{profile_id}/", {"config": config}, format="json")
    assert bad.status_code == 400 and "{id}" in str(bad.data)
    config["webhook"].update(registration_secret_path="result.signing_key", registration_id_path="result.hook_id",
                             rotate_secret_route="/hooks/{id}/new-key", test_event_route="", signature_header="Acme-Signature",
                             timestamp_header="Acme-Timestamp")
    saved = admin_client.patch(f"{URL}{profile_id}/", {"config": config}, format="json")
    assert saved.status_code == 200, saved.data
    assert saved.data["config"]["webhook"]["registration_path"] == "/hooks"

    calls = []

    def vendor_api(transport, params=None, *, method="GET", body=None, accepted_statuses=(200,), extra_headers=None):
        calls.append(transport.endpoint_url)
        return 201, {"result": {"hook_id": "hk_7", "signing_key": "acme-secret-123"}}

    with mock.patch("apps.integration.catalog_transport.request_json", side_effect=vendor_api):
        done = admin_client.post(f"{URL}{profile_id}/register-webhook/", {"origin": "https://testnew.cixci.com"}, format="json")
        assert done.status_code == 200, done.data
        assert calls[-1] == "https://api.acme.example/hooks" and done.data["endpoint_id"] == "hk_7"
        assert VendorCommerceProfile.objects.get(pk=profile_id).webhook_enabled
        assert admin_client.post(f"{URL}{profile_id}/rotate-webhook-secret/", {}, format="json").status_code == 200
        assert calls[-1] == "https://api.acme.example/hooks/hk_7/new-key"
        refused = admin_client.post(f"{URL}{profile_id}/test-webhook/", {"type": "shipment.created"}, format="json")
        assert refused.status_code == 400 and "no API for that action" in str(refused.data)


def test_supplier_error_message_and_request_id_are_kept(monkeypatch):
    import json as _json
    from apps.integration import catalog_transport as transport
    from apps.integration.catalog_transport import CatalogTransportError

    class Answer:
        status = 400
        def getheader(self, name, default=None):
            return {"X-Request-Id": "f9357ea2-68b7"}.get(name, default)
        def read(self, size=-1):
            return _json.dumps({"success": False, "error": {"code": "VALIDATION_ERROR",
                                "message": "ship_to.address.country is not a known field (key test_token_123)"}}).encode()

    class Connection:
        def __init__(self, *args, **kwargs): pass
        def request(self, *args, **kwargs): pass
        def getresponse(self): return Answer()
        def close(self): pass

    monkeypatch.setattr(transport, "PinnedHTTPSConnection", Connection)
    monkeypatch.setattr(transport, "public_target", lambda url, **kwargs: ("shop.balajibrands.com", "/api/v1/orders", ["203.0.113.5"]))
    connection = _make_connection(_make_company("Balaji Wireless"), endpoint="https://shop.balajibrands.com/api/v1/orders")
    with pytest.raises(CatalogTransportError) as raised:
        transport.request_json(connection, method="POST", body={"po_number": "X"}, accepted_statuses=(200, 201, 202))
    error = raised.value
    assert (error.status, error.provider_code, error.request_id) == (400, "VALIDATION_ERROR", "f9357ea2-68b7")
    assert "ship_to.address.country" in error.provider_message and "test_token_123" not in error.provider_message
