"""API Activity: requests made with a company API key are recorded for CIXCI admins."""
import secrets
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integration.api_activity import purge_old_request_logs
from apps.integration.models import ApiRequestLog, CompanyAPIKey

URL = "/api/v1/integration/operations/api-requests/"


def make_key(company_id, label="Storefront Key", active=True):
    return CompanyAPIKey.objects.create(company_scope_reference=company_id, label=label,
                                        token=f"cixci_key_{secrets.token_hex(24)}", is_active=active)


@pytest.mark.django_db
def test_key_requests_are_recorded_with_company_and_error_reason(buyer_user, client):
    key = make_key(buyer_user.entity.company_id)
    assert client.get("/api/v1/devices/portfolio/my_devices/?search=abc&token=leak", HTTP_X_API_KEY=key.token,
                      HTTP_USER_AGENT="lovable/1.0.0", HTTP_X_REAL_IP="185.41.150.14").status_code == 200
    row = ApiRequestLog.objects.get()
    assert (row.api_key_id, row.company_name, row.key_label) == (key.id, "Buyer Corp", "Storefront Key")
    assert row.key_prefix == key.token[:14] and key.token not in str(row.__dict__)
    assert (row.method, row.path, row.status_code, row.error_message) == ("GET", "/api/v1/devices/portfolio/my_devices/", 200, "")
    assert row.query_string == "search=abc&token=%2A%2A%2A"
    assert (row.user_agent, row.ip_address, row.entity_reference) == ("lovable/1.0.0", "185.41.150.14", buyer_user.entity_id)

    # An inactive key is rejected; the row still names its company and keeps the reason.
    key.is_active = False
    key.save()
    assert client.get("/api/v1/devices/portfolio/my_devices/", HTTP_AUTHORIZATION=f"Api-Key {key.token}").status_code == 401
    failed = ApiRequestLog.objects.order_by("-created_at").first()
    assert failed.status_code == 401 and failed.api_key_id == key.id and failed.company_name == "Buyer Corp"
    assert "Invalid or inactive API Key" in failed.error_message


@pytest.mark.django_db
def test_unknown_key_is_recorded_and_other_requests_are_not(buyer_client, client):
    client.get("/api/v1/devices/portfolio/my_devices/", HTTP_X_API_KEY="cixci_key_doesnotexist")
    buyer_client.get("/api/v1/devices/portfolio/my_devices/")  # signed-in user, no API key
    client.get("/api/v1/devices/portfolio/my_devices/", HTTP_AUTHORIZATION="Bearer not-a-cixci-key")
    row = ApiRequestLog.objects.get()
    assert (row.api_key_id, row.company_scope_reference, row.key_prefix, row.status_code) == (None, None, "cixci_key_does", 401)


@pytest.mark.django_db
def test_only_cixci_admins_can_read_activity_and_filters_work(admin_client, buyer_client, buyer_user, client):
    key = make_key(buyer_user.entity.company_id)
    client.get("/api/v1/devices/portfolio/my_devices/", HTTP_X_API_KEY=key.token)
    client.get("/api/v1/devices/portfolio/my_devices/", HTTP_X_API_KEY="cixci_key_unknown")

    assert buyer_client.get(URL).status_code == 403

    rows = admin_client.get(URL).data["results"]
    assert len(rows) == 2
    errors = admin_client.get(URL, {"status": "errors"}).data["results"]
    assert [row["status_code"] for row in errors] == [401]
    mine = admin_client.get(URL, {"company": str(buyer_user.entity.company_id)}).data["results"]
    assert [str(row["api_key"]) for row in mine] == [str(key.id)]
    assert admin_client.get(URL, {"company": "not-a-uuid"}).data["results"] == []
    unknown = admin_client.get(URL, {"unknown_key": "true", "key_prefix": "cixci_key_unkn"}).data["results"]
    assert [row["status_code"] for row in unknown] == [401]

    summary = admin_client.get(URL + "summary/", {"since_hours": 24}).data
    assert (summary["total"], summary["errors"], summary["retention_days"]) == (2, 1, 90)
    by_key = {row["key_prefix"]: row for row in summary["keys"]}
    assert by_key[key.token[:14]]["total"] == 1 and by_key[key.token[:14]]["last_error"] is None
    assert by_key["cixci_key_unkn"]["errors"] == 1 and by_key["cixci_key_unkn"]["last_error"]["status_code"] == 401


@pytest.mark.django_db
def test_rows_older_than_retention_are_purged(buyer_user):
    old = ApiRequestLog.objects.create(method="GET", path="/api/v1/x/", status_code=200,
                                       created_at=timezone.now() - timedelta(days=91))
    recent = ApiRequestLog.objects.create(method="GET", path="/api/v1/x/", status_code=200,
                                          created_at=timezone.now() - timedelta(days=89))
    assert purge_old_request_logs() == 1
    assert list(ApiRequestLog.objects.values_list("id", flat=True)) == [recent.id]
    assert not ApiRequestLog.objects.filter(pk=old.pk).exists()
