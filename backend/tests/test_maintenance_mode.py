"""Maintenance mode: admins keep working, everyone else gets 503 until the window ends."""
import secrets
from datetime import timedelta
from unittest import mock

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.audit.models import AuditRecord
from apps.integration.models import ApiRequestLog, CompanyAPIKey
from apps.tenant.maintenance import CACHE_KEY, MaintenanceAwareScheduler
from apps.tenant.models import PlatformMaintenance

URL = "/api/v1/maintenance/"
PROTECTED = "/api/v1/devices/portfolio/my_devices/"


@pytest.fixture(autouse=True)
def fresh_state():
    cache.delete(CACHE_KEY)
    yield
    cache.delete(CACHE_KEY)


def bearer(user):
    from rest_framework_simplejwt.tokens import RefreshToken
    return {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(user).access_token}"}


def turn_on(admin_client, minutes=30, message="Database upgrade"):
    ends_at = (timezone.now() + timedelta(minutes=minutes)).isoformat()
    return admin_client.put(URL, {"enabled": True, "ends_at": ends_at, "message": message}, format="json")


@pytest.mark.django_db
def test_admin_switches_maintenance_and_only_admins_get_through(admin_client, admin_user, buyer_client, buyer_user, client):
    assert client.get(URL).data["active"] is False
    assert buyer_client.put(URL, {"enabled": True, "ends_at": (timezone.now() + timedelta(hours=1)).isoformat()}, format="json").status_code == 403

    res = turn_on(admin_client)
    assert res.status_code == 200, res.data
    assert res.data["active"] is True and res.data["message"] == "Database upgrade"
    assert AuditRecord.objects.filter(event_code="platform.maintenance.enabled").exists()

    blocked = buyer_client.get(PROTECTED)
    assert blocked.status_code == 503 and int(blocked["Retry-After"]) > 0
    assert blocked.json()["code"] == "maintenance" and blocked.json()["maintenance"]["message"] == "Database upgrade"
    # Signed-in users as the browser sends them: a real JWT.
    assert client.get(PROTECTED, **bearer(buyer_user)).status_code == 503
    assert client.get(PROTECTED, **bearer(admin_user)).status_code != 503
    # The public status stays readable, even with a stale token.
    assert client.get(URL, HTTP_AUTHORIZATION="Bearer expired.token.value").data["active"] is True

    assert admin_client.put(URL, {"enabled": False}, format="json").data["active"] is False
    assert AuditRecord.objects.filter(event_code="platform.maintenance.disabled").exists()
    assert buyer_client.get(PROTECTED).status_code == 200


@pytest.mark.django_db
def test_api_keys_are_blocked_and_recorded(admin_client, buyer_user, client):
    key = CompanyAPIKey.objects.create(company_scope_reference=buyer_user.entity.company_id, label="Key",
                                       token=f"cixci_key_{secrets.token_hex(24)}")
    turn_on(admin_client)
    assert client.get(PROTECTED, HTTP_X_API_KEY=key.token).status_code == 503
    row = ApiRequestLog.objects.get()
    assert row.status_code == 503 and row.company_name == "Buyer Corp" and "Database upgrade" in row.error_message


@pytest.mark.django_db
def test_non_admin_sign_in_is_refused_but_admin_sign_in_works(admin_client, admin_user, buyer_user, client):
    turn_on(admin_client)
    refused = client.post("/api/v1/auth/login/", {"email": "buyer@buyer.test", "password": "buyerpass123"}, format="json")
    assert refused.status_code == 503 and "Database upgrade" in str(refused.json())
    assert client.post("/api/v1/auth/login/", {"email": "admin@cixci.test", "password": "adminpass123"}, format="json").status_code == 200


@pytest.mark.django_db
def test_window_ends_by_itself(admin_client, buyer_client):
    turn_on(admin_client)
    PlatformMaintenance.objects.filter(pk=1).update(ends_at=timezone.now() - timedelta(seconds=1))
    cache.delete(CACHE_KEY)
    assert buyer_client.get(PROTECTED).status_code == 200
    status = admin_client.get(URL).data
    assert status["active"] is False and status["enabled"] is True


@pytest.mark.django_db
def test_end_time_is_required_and_must_be_future(admin_client):
    assert admin_client.put(URL, {"enabled": True}, format="json").status_code == 400
    past = (timezone.now() - timedelta(minutes=5)).isoformat()
    assert admin_client.put(URL, {"enabled": True, "ends_at": past}, format="json").status_code == 400


@pytest.mark.django_db
def test_signed_webhooks_still_reach_their_view(admin_client, client):
    import uuid
    turn_on(admin_client)
    # Not 503: the receiver itself answers (unknown receiver here).
    assert client.post(f"/api/v1/integration/webhooks/{uuid.uuid4()}/", "{}", content_type="application/json").status_code != 503
    assert client.post(f"/api/v1/fulfillment/carrier-webhooks/easypost/{uuid.uuid4()}/", "{}", content_type="application/json").status_code != 503


@pytest.mark.django_db
def test_beat_skips_scheduled_jobs_during_maintenance(admin_client):
    scheduler = MaintenanceAwareScheduler.__new__(MaintenanceAwareScheduler)
    entry = mock.Mock()
    entry.name = "dispatch_vendor_catalog_syncs"
    with mock.patch("django_celery_beat.schedulers.DatabaseScheduler.apply_entry") as parent:
        scheduler.apply_entry(entry)
        assert parent.call_count == 1
        turn_on(admin_client)
        scheduler.apply_entry(entry)
        assert parent.call_count == 1
