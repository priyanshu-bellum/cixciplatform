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
