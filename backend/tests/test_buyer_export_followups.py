"""TASK-101 (client video 2026-12-17): when each device was added, finding a SKU's add job, and
products added before the per-device rule recorded for every device they fit (BR-EXP-002)."""
import importlib
from datetime import datetime, timezone as dt_timezone

import pytest
from django.apps import apps as django_apps
from django.db import connection

from apps.audit.models import AuditRecord
from apps.catalog.models import BuyerProductExportDate
from tests.test_buyer_device_scoped_add import add, added_for, two_devices  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db
DEVICES = "/api/v1/catalog/export-jobs/product_devices/"
JOBS = "/api/v1/catalog/export-jobs/list_jobs/"
EDITOR = type("Editor", (), {"connection": connection})()             # what RunPython hands the migration


def test_the_picker_says_when_each_device_was_added(two_devices, buyer_client):
    product, iphone18, iphone16 = two_devices
    add(buyer_client, product, iphone18)
    rows = {row["device_id"]: row for row in buyer_client.get(DEVICES, {"product_id": str(product.pk)}).data["devices"]}
    assert rows[str(iphone18.pk)]["added"] is True and rows[str(iphone18.pk)]["added_at"] is not None
    assert rows[str(iphone16.pk)]["added"] is False and rows[str(iphone16.pk)]["added_at"] is None


def test_a_sku_finds_the_job_that_added_it(two_devices, buyer_client):
    product, iphone18, _ = two_devices
    job = add(buyer_client, product, iphone18).data["id"]
    found = buyer_client.get(JOBS, {"search": product.sku.lower()[:6]}).data
    assert [row["id"] for row in found] == [str(job)] and found[0]["matched_skus"] == [product.sku]
    assert found[0]["products_snapshot"][0]["device_compatibility"] == [str(iphone18)]
    assert buyer_client.get(JOBS, {"search": "NO-SUCH-SKU"}).data == []
    assert len(buyer_client.get(JOBS).data) == 1                       # no search: the latest jobs as before


def test_a_product_added_before_the_rule_counts_as_added_for_every_device_it_fits(two_devices, buyer_user, buyer_client):
    """Live: CL-VLT-IPH18PMX-OR was added from the iPhone 18 Pro Max (one row) on 2026-12-07 while the
    storefront got both Pro Max devices; it then showed as not added for the iPhone 17 Pro Max."""
    product, iphone18, iphone16 = two_devices
    before_rule = datetime(2026, 12, 7, tzinfo=dt_timezone.utc)
    BuyerProductExportDate.objects.create(company_scope_reference=buyer_user.entity.company_id,
        buyer_entity_reference=buyer_user.entity_id, buyer_reference=buyer_user.id, product=product,
        device_reference=iphone18.pk, exported_at=before_rule)
    AuditRecord.objects.filter(event_code="catalog.export.pre_rule_added_devices").delete()   # ran on the empty test DB
    backfill = importlib.import_module("apps.catalog.migrations.0055_pre_rule_added_devices").backfill
    backfill(django_apps, EDITOR)
    backfill(django_apps, EDITOR)                                          # idempotent

    assert added_for(buyer_user, product) == {str(iphone18.pk), str(iphone16.pk)}
    assert BuyerProductExportDate.objects.get(product=product, device_reference=iphone16.pk).exported_at == before_rule
    assert AuditRecord.objects.filter(event_code="catalog.export.pre_rule_added_devices").count() == 1
    rows = buyer_client.get(DEVICES, {"product_id": str(product.pk)}).data["devices"]
    assert all(row["added"] for row in rows)
    assert add(buyer_client, product, iphone16).status_code == 409


def test_adds_after_the_rule_are_left_as_they_are(two_devices, buyer_user, buyer_client):
    product, iphone18, iphone16 = two_devices
    add(buyer_client, product, iphone18)                                   # dated now, after 0054
    AuditRecord.objects.filter(event_code="catalog.export.pre_rule_added_devices").delete()
    backfill = importlib.import_module("apps.catalog.migrations.0055_pre_rule_added_devices").backfill
    backfill(django_apps, EDITOR)
    assert added_for(buyer_user, product) == {str(iphone18.pk)}


def test_the_selection_drawer_reads_each_products_devices_without_adding(two_devices, buyer_user, buyer_client, admin_client):
    """Client 2026-12-22: the drawer shows, per chosen product, the devices it fits and those already added."""
    product, iphone18, iphone16 = two_devices
    add(buyer_client, product, iphone18)
    url = "/api/v1/catalog/export-jobs/selection_devices/"
    rows = buyer_client.post(url, {"product_ids": [str(product.pk)]}, format="json").data["products"]
    assert rows[0]["available"] and rows[0]["sku"] == product.sku and "vendor" not in str(rows[0]).lower()
    assert rows[0]["price"] is not None and rows[0]["stock"] in ("ok", "low", "unknown") and "category" in rows[0]
    assert all("launch_date" in device and device["device_type"] == "phone" for device in rows[0]["devices"])
    devices = {row["device_id"]: row for row in rows[0]["devices"]}
    assert devices[str(iphone18.pk)]["added"] and devices[str(iphone18.pk)]["added_at"]
    assert not devices[str(iphone16.pk)]["added"]
    before = BuyerProductExportDate.objects.count()
    buyer_client.post(url, {"product_ids": [str(product.pk)]}, format="json")
    assert BuyerProductExportDate.objects.count() == before                 # read only
    assert buyer_client.post(url, {"product_ids": ["nope"]}, format="json").status_code == 400
    assert admin_client.post(url, {"product_ids": [str(product.pk)]}, format="json").status_code == 403
