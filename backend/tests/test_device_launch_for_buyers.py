"""Client video 2026-12-22: a device with a future launch date stays hidden from buyers until it launches;
on its launch date every buyer user allowed to use it gets one dashboard notification."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.devices.models import Device, DeviceType, Manufacturer, MarketOwner
from apps.devices.tasks import update_device_lifecycle_statuses
from apps.notification.models import InAppNotification
from tests.test_device_market_scope import DEVICES, listed, other_buyer

pytestmark = pytest.mark.django_db
LAUNCHED = "devices.device.launched"


@pytest.fixture
def iphone_18e(db):
    kind, _ = DeviceType.objects.update_or_create(code="phone", defaults={"name": "Phone", "status": "active", "is_active": True})
    maker, _ = Manufacturer.objects.get_or_create(name="Apple")
    return Device.objects.create(name="iPhone 18e", manufacturer=maker, device_type=kind,
                                 launch_date=timezone.localdate() + timedelta(days=70))


def launch(device):
    Device.objects.filter(pk=device.pk).update(launch_date=timezone.localdate() - timedelta(days=1))
    update_device_lifecycle_statuses()
    device.refresh_from_db()


def test_a_future_device_is_hidden_from_buyers_until_it_launches(iphone_18e, buyer_user, buyer_client, admin_client, vendor_user):
    assert iphone_18e.lifecycle_status == "inactive"
    assert not listed(buyer_client, iphone_18e)
    assert buyer_client.get(f"{DEVICES}{iphone_18e.pk}/").status_code == 404
    launching = buyer_client.get(DEVICES, {"lifecycle_status": "launching", "paginate": "false"}).data
    assert not (launching if isinstance(launching, list) else launching.get("results", []))
    assert listed(admin_client, iphone_18e)                                  # CIXCI admins prepare it beforehand
    assert not InAppNotification.objects.filter(event_type=LAUNCHED).exists()

    launch(iphone_18e)
    assert iphone_18e.lifecycle_status == "available" and listed(buyer_client, iphone_18e)
    sent = InAppNotification.objects.filter(event_type=LAUNCHED, source_record_id=iphone_18e.pk)
    assert list(sent.values_list("recipient_id", flat=True)) == [buyer_user.pk]   # buyers only, not vendors
    assert "iPhone 18e" in sent.get().body and sent.get().link == f"/devices?device={iphone_18e.pk}"

    iphone_18e.save()                                                        # later saves send nothing again
    update_device_lifecycle_statuses()
    assert sent.count() == 1


def test_a_carrier_device_launch_is_told_only_to_buyers_allowed_to_use_it(iphone_18e, buyer_user):
    """BR-DEV-010: an MVNO does not hear about another carrier's device it may not use."""
    Device.objects.filter(pk=iphone_18e.pk).update(market_scope="CARRIER_BUYER_SPECIFIC",
                                                   market_owner=MarketOwner.objects.create(name="Cricket", kind="carrier"))
    _, retailer_user, _ = other_buyer("Kaseory Retail", "retailer")
    _, mvno_user, _ = other_buyer("Telco Cellular", "mvno")
    launch(iphone_18e)
    recipients = set(InAppNotification.objects.filter(event_type=LAUNCHED).values_list("recipient_id", flat=True))
    assert retailer_user.pk in recipients
    assert mvno_user.pk not in recipients and buyer_user.pk not in recipients   # buyer_user has no buyer type
