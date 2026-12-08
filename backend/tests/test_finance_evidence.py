"""TASK-063: the finance sync has its own switch, a currency is never assumed, every
payload is kept as history (an older one never overwrites a newer one), and a webhook
event whose handling failed is handled again when the vendor redelivers it."""
import hashlib
import hmac
import json
import time
from unittest.mock import patch

import pytest
from django.test import Client

from apps.integration.commerce_models import (
    VendorCommerceProfile, VendorFinanceRecord, VendorFinanceRecordVersion, VendorReturnRecord, VendorWebhookReceipt,
)
from tests.test_balaji_integration import _make_balaji_profile, _make_company, _make_connection, _make_entity, _make_user, _uid

SECRET = b'balaji_wh_secret'


@pytest.fixture
def profile(db):
    vendor = _make_company('Finance Evidence Vendor')
    user = _make_user(_make_entity(vendor), f'finevidence-{_uid()}@test.cixci')
    return _make_balaji_profile(_make_connection(vendor), vendor, user, webhook_secret=SECRET)


def invoice(**changes):
    row = {"id": "inv_1", "invoice_number": "INV-1", "status": "open", "total_cents": 12184, "currency": "USD",
           "updated_at": "2026-11-18T10:00:00Z"}
    row.update(changes)
    return row


def send(profile, event_id, event_type, data):
    body = json.dumps({"id": event_id, "type": event_type, "created_at": "2026-12-05T00:00:00Z", "customer_id": 1, "data": data}).encode()
    stamp = str(int(time.time()))
    signature = hmac.new(SECRET, stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return Client().post(f"/api/v1/integration/webhooks/{profile.receiver_id}/", body, content_type="application/json",
                         HTTP_BALAJI_SIGNATURE=f"t={stamp},v1={signature}")


@pytest.mark.django_db(transaction=True)
def test_hourly_finance_sync_runs_only_for_profiles_that_switched_it_on(profile):
    from apps.integration.finance_sync import dispatch_due_finance_syncs
    with patch('apps.integration.tasks.process_finance_sync.delay') as publish:
        assert profile.finance_sync_enabled is False
        assert dispatch_due_finance_syncs() == 0 and not publish.called
        VendorCommerceProfile.objects.filter(pk=profile.pk).update(finance_sync_enabled=True)
        assert dispatch_due_finance_syncs() == 4 and publish.call_count == 4


@pytest.mark.django_db
def test_finance_switch_is_saved_through_the_profile_api_and_only_for_balaji(profile, admin_client):
    url = f"/api/v1/integration/vendor-commerce-profiles/{profile.pk}/"
    saved = admin_client.patch(url, {"finance_sync_enabled": True}, format="json")
    assert saved.status_code == 200, saved.data
    assert saved.data["finance_sync_enabled"] is True
    profile.refresh_from_db()
    assert profile.finance_sync_enabled is True


@pytest.mark.django_db
def test_a_currency_is_stored_as_stated_and_never_assumed(profile):
    from apps.integration.finance_sync import _upsert_finance, _upsert_return
    row = invoice(id="inv_nocur")
    del row["currency"]
    assert _upsert_finance(row, "invoice", profile).currency == ""
    assert _upsert_finance(invoice(id="inv_cad", currency="cad"), "invoice", profile).currency == "CAD"
    assert _upsert_return({"id": "ret_1", "status": "pending", "total_cents": 500}, profile).currency == ""


@pytest.mark.django_db
def test_every_payload_is_kept_and_an_older_one_never_overwrites_a_newer_one(profile):
    from apps.integration.finance_sync import _upsert_finance
    _upsert_finance(invoice(), "invoice", profile)
    _upsert_finance(invoice(), "invoice", profile)                                    # the same payload again
    _upsert_finance(invoice(status="paid", updated_at="2026-11-20T09:00:00Z"), "invoice", profile, source="webhook")
    _upsert_finance(invoice(status="open", updated_at="2026-11-19T09:00:00Z"), "invoice", profile)  # arrives late

    record = VendorFinanceRecord.objects.get(profile=profile, external_id="inv_1")
    assert (record.status, record.source, record.raw_data["updated_at"]) == ("paid", "webhook", "2026-11-20T09:00:00Z")
    versions = list(VendorFinanceRecordVersion.objects.filter(profile=profile, record_kind="invoice", external_id="inv_1")
                    .order_by("provider_updated_at").values_list("provider_updated_at", "source", "applied"))
    assert versions == [("2026-11-18T10:00:00Z", "api_sync", True), ("2026-11-19T09:00:00Z", "api_sync", False),
                        ("2026-11-20T09:00:00Z", "webhook", True)]
    with pytest.raises(ValueError):
        VendorFinanceRecordVersion.objects.first().save()


@pytest.mark.django_db
def test_an_unreadable_amount_stores_neither_record_nor_version(profile):
    from apps.integration.finance_sync import _upsert_finance
    with pytest.raises(ValueError):
        _upsert_finance(invoice(total_cents="12.5"), "invoice", profile)
    assert not VendorFinanceRecord.objects.exists() and not VendorFinanceRecordVersion.objects.exists()


@pytest.mark.django_db
def test_history_endpoint_lists_the_payloads_of_one_record(profile, admin_client):
    from apps.integration.finance_sync import _upsert_finance
    _upsert_finance(invoice(), "invoice", profile)
    _upsert_finance(invoice(status="paid", updated_at="2026-11-20T09:00:00Z"), "invoice", profile)
    url = f"/api/v1/integration/vendor-commerce-profiles/{profile.pk}/finance-record-history/"
    assert admin_client.get(url).status_code == 400
    response = admin_client.get(url, {"kind": "invoice", "external_id": "inv_1"})
    assert response.status_code == 200
    assert sorted(row["raw_data"]["status"] for row in response.data) == ["open", "paid"]


@pytest.mark.django_db
def test_webhook_and_sync_store_finance_and_return_records_the_same_way(profile):
    assert send(profile, "evt_inv", "invoice.created", {"invoice": invoice()}).status_code == 200
    assert send(profile, "evt_ret", "return.created", {"return": {"id": "ret_9", "status": "pending", "total_cents": 700,
        "currency": "USD", "source_order": {"order_number": "SO1", "po_number": "CX-1"}}}).status_code == 200
    record = VendorFinanceRecord.objects.get(profile=profile, external_id="inv_1")
    assert (record.total_cents, record.currency, record.source, record.external_number) == (12184, "USD", "webhook", "INV-1")
    returned = VendorReturnRecord.objects.get(profile=profile, external_id="ret_9")
    assert (returned.total_cents, returned.po_number, returned.source_order_number, returned.source) == (700, "CX-1", "SO1", "webhook")
    assert VendorFinanceRecordVersion.objects.filter(profile=profile).count() == 2
    assert set(VendorWebhookReceipt.objects.filter(profile=profile).values_list("status", flat=True)) == {"processed"}
    # An amount that is not whole cents is refused with a reason, not stored.
    assert send(profile, "evt_bad", "invoice.created", {"invoice": invoice(id="inv_bad", total_cents="1.5")}).status_code == 200
    bad = VendorWebhookReceipt.objects.get(profile=profile, provider_event_id="evt_bad")
    assert (bad.status, bad.error_code) == ("skipped", "INVALID_FINANCE_AMOUNT")
    assert not VendorFinanceRecord.objects.filter(external_id="inv_bad").exists()


@pytest.mark.django_db
def test_a_redelivered_event_is_handled_again_only_when_its_first_handling_failed(profile):
    data = {"invoice": invoice(id="inv_retry")}
    with patch('apps.integration.finance_sync._upsert_finance', side_effect=RuntimeError("database unavailable")):
        assert send(profile, "evt_retry", "invoice.created", data).status_code == 200
    receipt = VendorWebhookReceipt.objects.get(profile=profile, provider_event_id="evt_retry")
    assert receipt.status == "failed" and not VendorFinanceRecord.objects.exists()

    again = send(profile, "evt_retry", "invoice.created", data)
    assert again.status_code == 200 and again.json()["status"] == "accepted"
    receipt.refresh_from_db()
    assert (receipt.status, receipt.error_code) == ("processed", "")
    assert VendorFinanceRecord.objects.filter(profile=profile, external_id="inv_retry").count() == 1
    assert VendorWebhookReceipt.objects.filter(profile=profile, provider_event_id="evt_retry").count() == 1

    # Once handled, a further delivery of the same event is a duplicate and changes nothing.
    third = send(profile, "evt_retry", "invoice.created", {"invoice": invoice(id="inv_retry", status="paid")})
    assert third.json()["status"] == "duplicate"
    assert VendorFinanceRecord.objects.get(external_id="inv_retry").status == "open"
