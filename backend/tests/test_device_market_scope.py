"""TASK-099 / BR-DEV-010: device market scope and buyer eligibility per portfolio use.

Numbers in test names refer to the client's acceptance list (DM-xx).
"""
import importlib
import io
import json

import pytest
from django.apps import apps
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.catalog.models import ProductCompatibilityAssertion
from apps.devices.models import BuyerDevicePortfolioReference, Device, DevicePurposePolicy, MarketOwner
from apps.tenant.models import Company, CompanyEntity, User
from tests.assortment import buyer_assortment_for, give_ready_image
from tests.test_buyer_profit_estimate import make_product

pytestmark = pytest.mark.django_db
DEVICES = "/api/v1/devices/devices/"


def set_buyer_type(company, buyer_type):
    Company.objects.filter(pk=company.pk).update(external_id=json.dumps({"buyer_type": buyer_type}) if buyer_type else "")
    company.refresh_from_db()


def other_buyer(name, buyer_type):
    company = Company.objects.create(name=name, slug=name.lower().replace(" ", "-"), company_type="buyer", status="active",
                                     external_id=json.dumps({"buyer_type": buyer_type}) if buyer_type else "")
    entity = CompanyEntity.objects.filter(company=company).first()
    user = User.objects.create_user(email=f"{name.split()[0].lower()}@buyer.test", entity=entity, password="x-Password-1")
    client = APIClient()
    client.force_authenticate(user)
    return company, user, client


@pytest.fixture
def celero(buyer_user):
    """A Boost-branded phone in the catalog, plus the assortment helper's device and type."""
    offered = buyer_assortment_for(buyer_user)
    boost = MarketOwner.objects.create(name="Boost Mobile", kind="carrier")
    device = Device.objects.create(name="Celero 5G", manufacturer=offered.device.manufacturer, device_type=offered.device.device_type,
                                   lifecycle_status="available", market_scope="CARRIER_BUYER_SPECIFIC", market_owner=boost)
    return device, boost, offered


def listed(client, device):
    rows = client.get(DEVICES, {"paginate": "false"}).data
    rows = rows if isinstance(rows, list) else rows.get("results", [])
    return str(device.pk) in {row["id"] for row in rows}


def add(client, device, use=None):
    body = {"device_id": str(device.pk)}
    if use:
        body["portfolio_use"] = use
    return client.post("/api/v1/devices/portfolio/add/", body, format="json")


def test_dm21_22_the_baseline_marks_every_device_global_once(celero):
    device, _, _ = celero
    module = importlib.import_module("apps.devices.migrations.0008_market_scope_global_baseline")
    AuditRecord.objects.filter(event_code=module.EVENT).delete()
    module.baseline(apps, None)
    assert Device.objects.exclude(market_scope="GLOBAL").count() == 0
    device.refresh_from_db()
    assert device.market_owner is None and Device.objects.filter(pk=device.pk).exists()    # same ID, no copy
    record = json.loads(AuditRecord.objects.get(event_code=module.EVENT).event_description)
    assert record["updated_rows"] == 1 and record["after"]["invalid"] == 0
    module.baseline(apps, None)                                                             # second run: no-op
    assert AuditRecord.objects.filter(event_code=module.EVENT).count() == 1


def test_dm24_26_admin_creates_a_carrier_specific_device_with_a_brand_and_no_tenant(admin_client, celero):
    _, boost, offered = celero
    companies = Company.objects.count()
    body = {"manufacturer": str(offered.device.manufacturer_id), "name": "Celero 3 Plus", "device_type": str(offered.device.device_type_id),
            "launch_date": "01/15/2025", "market_scope": "CARRIER_BUYER_SPECIFIC"}
    missing = admin_client.post(DEVICES, body, format="json")
    assert missing.status_code == 400 and "market_owner" in str(missing.data)
    assert admin_client.post(DEVICES, {**body, "market_scope": "SOMEWHERE"}, format="json").status_code == 400
    created = admin_client.post(DEVICES, {**body, "market_owner": str(boost.pk),
                                          "purpose_policies": {"ACCESSORY_SUPPORT": {"rule": "owner_and_retailers", "reason": "Boost exclusive"}}}, format="json")
    assert created.status_code == 201, created.data
    assert created.data["market_owner_name"] == "Boost Mobile" and Company.objects.count() == companies
    assert DevicePurposePolicy.objects.filter(device_id=created.data["id"], purpose="ACCESSORY_SUPPORT", superseded_at__isnull=True).exists()
    assert AuditRecord.objects.filter(event_code="devices.device.market_scope_set", source_record_id=created.data["id"]).exists()


def test_dm29_buyers_and_vendors_cannot_set_scope_or_brands(buyer_client, vendor_client, celero):
    device, boost, _ = celero
    for client in (buyer_client, vendor_client):
        # 404 for a buyer who may not see the device at all, 403 otherwise.
        assert client.patch(f"{DEVICES}{device.pk}/", {"market_scope": "GLOBAL"}, format="json").status_code in (403, 404)
        assert client.post("/api/v1/devices/market-owners/", {"name": "Fake Brand"}, format="json").status_code == 403
    device.refresh_from_db()
    assert device.market_scope == "CARRIER_BUYER_SPECIFIC"


def test_dm03_12_a_retailer_finds_and_adds_a_carrier_device_without_affiliation(buyer_user, buyer_client, celero):
    device, _, _ = celero
    set_buyer_type(buyer_user.entity.company, "retailer")
    assert listed(buyer_client, device)
    assert add(buyer_client, device).status_code == 201
    ref = BuyerDevicePortfolioReference.objects.get(device=device, company_scope_reference=buyer_user.entity.company_id)
    assert ref.portfolio_use == "ACCESSORY_SUPPORT"
    mine = buyer_client.get("/api/v1/devices/portfolio/my_devices/").data
    row = next(row for row in mine if str(row["device"]) == str(device.pk))
    assert row["market_owner_name"] == "Boost Mobile" and row["accessory_support"]["allowed"] is True


def test_another_carrier_or_an_untyped_buyer_does_not_see_the_brand_device(celero):
    device, _, _ = celero
    for name, kind in (("Telco Cellular", "mvno"), ("Plain Buyer", None)):
        _, _, client = other_buyer(name, kind)
        assert not listed(client, device)
        response = add(client, device)
        assert response.status_code == 400 and "Boost Mobile" in response.data["error"]
    assert AuditRecord.objects.filter(event_code="devices.portfolio.add_denied").count() == 2


def test_the_brands_own_company_sees_its_device_once_linked(admin_client, celero, vendor_company):
    device, boost, _ = celero
    company, _, client = other_buyer("Boost Buyer", "wireless_carrier")
    assert not listed(client, device)
    url = f"/api/v1/devices/market-owners/{boost.pk}/"
    assert admin_client.patch(url, {"linked_company": str(vendor_company.pk)}, format="json").status_code == 400
    linked = admin_client.patch(url, {"linked_company": str(company.pk)}, format="json")
    assert linked.status_code == 200 and linked.data["linked_company_name"] == "Boost Buyer"
    assert AuditRecord.objects.filter(event_code="devices.market_owner.updated").exists()
    assert listed(client, device)


def test_dm05_06_20_accessory_support_never_grants_device_sales_or_byod(buyer_user, buyer_client, celero):
    device, _, _ = celero
    set_buyer_type(buyer_user.entity.company, "retailer")
    add(buyer_client, device)
    sales = add(buyer_client, device, "DEVICE_SALES")
    assert sales.status_code == 400 and "Device Sales subscription" in sales.data["error"]
    assert add(buyer_client, device, "BYOD_SUPPORT").status_code == 400
    assert not BuyerDevicePortfolioReference.objects.filter(device=device, portfolio_use__in=["DEVICE_SALES", "BYOD_SUPPORT"]).exists()


def test_dm11_a_policy_changes_only_the_use_it_names(admin_client, buyer_user, celero):
    device, _, _ = celero
    _, _, telco = other_buyer("Telco Cellular", "mvno")
    admin_client.patch(f"{DEVICES}{device.pk}/", {"purpose_policies": {"ACCESSORY_SUPPORT": {"rule": "allow_all"}}}, format="json")
    assert listed(telco, device)
    admin_client.patch(f"{DEVICES}{device.pk}/", {"purpose_policies": {"ACCESSORY_SUPPORT": {"rule": "deny", "reason": "Contract hold"}}}, format="json")
    assert not listed(telco, device)
    history = DevicePurposePolicy.objects.filter(device=device, purpose="ACCESSORY_SUPPORT").order_by("effective_from")
    assert [row.rule for row in history] == ["allow_all", "deny"] and history[0].superseded_at is not None
    summary = {row["purpose"]: row for row in admin_client.get(f"{DEVICES}{device.pk}/").data["purpose_policies"]}
    assert summary["ACCESSORY_SUPPORT"]["rule"] == "deny" and summary["BYOD_SUPPORT"]["is_default"] is True


def test_dm32_08_10_reclassifying_a_device_hides_its_only_accessories_but_keeps_my_devices(admin_client, buyer_user, buyer_client, celero, vendor_company):
    _, boost, offered = celero
    phone = offered.device
    only_here = make_product(vendor_company, "SCOPE-ONLY", "20.00", "40.00")
    give_ready_image(only_here)
    offered(only_here)
    def visible():
        rows = buyer_client.get("/api/v1/catalog/products/", {"search": only_here.sku}).data["results"]
        return [row["id"] for row in rows] == [str(only_here.pk)]
    assert visible()
    changed = admin_client.patch(f"{DEVICES}{phone.pk}/", {"market_scope": "CARRIER_BUYER_SPECIFIC", "market_owner": str(boost.pk)}, format="json")
    assert changed.status_code == 200, changed.data
    assert not visible()                                                         # untyped buyer: not a retailer
    assert BuyerDevicePortfolioReference.objects.filter(device=phone, active_flag=True).exists()   # My Devices kept
    row = next(row for row in buyer_client.get("/api/v1/devices/portfolio/my_devices/").data if str(row["device"]) == str(phone.pk))
    assert row["accessory_support"]["allowed"] is False and "Boost Mobile" in row["accessory_support"]["reason"]
    assert ProductCompatibilityAssertion.objects.filter(device_reference=phone.pk, product=only_here).exists()   # mapping kept
    set_buyer_type(buyer_user.entity.company, "retailer")
    assert visible()                                                             # retailers support it
    admin_client.patch(f"{DEVICES}{phone.pk}/", {"market_scope": "GLOBAL"}, format="json")
    set_buyer_type(buyer_user.entity.company, None)
    assert visible()
    phone.refresh_from_db()
    assert phone.market_owner is None                                            # Global keeps no brand


def test_dm30_an_import_without_scope_keeps_a_carrier_classification(admin_client, celero):
    device, _, _ = celero
    csv_text = ("Device Manufacturer,Device Name,Device Type,Launch Date,Compatible Charging Interface,Storage Expansion Compatibility,"
                "Maximum Supported Storage,Headphone Jack Compatibility,Bluetooth Compatibility,Wireless Charging Compatibility,"
                f"Compatible Watch Case Size\n{device.manufacturer.name},{device.name},{device.device_type.name},01/15/2025,Type-C,"
                "Not Compatible,,Type-C,Yes,Not Compatible,Not Compatible\n")
    upload = io.BytesIO(csv_text.encode())
    upload.name = "devices.csv"
    admin_client.post(f"{DEVICES}bulk_import/", {"file": upload, "import_mode": "Update Existing"}, format="multipart")
    device.refresh_from_db()
    assert device.market_scope == "CARRIER_BUYER_SPECIFIC" and device.market_owner.name == "Boost Mobile"


def test_brands_are_managed_by_admins_and_searchable_by_buyers(admin_client, buyer_user, buyer_client, celero):
    device, boost, _ = celero
    created = admin_client.post("/api/v1/devices/market-owners/", {"name": "Cricket  Wireless", "kind": "carrier"}, format="json")
    assert created.status_code == 201 and created.data["name"] == "Cricket Wireless"
    assert admin_client.post("/api/v1/devices/market-owners/", {"name": "cricket wireless"}, format="json").status_code == 400
    assert AuditRecord.objects.filter(event_code="devices.market_owner.created").exists()
    set_buyer_type(buyer_user.entity.company, "retailer")
    rows = buyer_client.get(DEVICES, {"search": "Boost", "paginate": "false"}).data
    rows = rows if isinstance(rows, list) else rows.get("results", [])
    assert [row["id"] for row in rows] == [str(device.pk)] and rows[0]["market_owner_name"] == "Boost Mobile"


def test_missing_devices_can_add_a_carrier_specific_device(admin_client, celero, vendor_company):
    _, boost, offered = celero
    from apps.catalog.missing_devices import record_missing
    record_missing(vendor_company.id, {"Boost Celero 3 Max": set()})
    url = "/api/v1/catalog/missing-devices/add_device/"
    body = {"vendor_device_name": "Boost Celero 3 Max", "vendor_company_id": str(vendor_company.id),
            "manufacturer_id": str(offered.device.manufacturer_id), "device_name": "Celero 3 Max",
            "device_type_code": offered.device.device_type.code, "market_scope": "CARRIER_BUYER_SPECIFIC"}
    assert admin_client.post(url, body, format="json").status_code == 400                     # brand required
    response = admin_client.post(url, {**body, "market_owner_id": str(boost.pk)}, format="json")
    assert response.status_code in (200, 201), response.data
    device = Device.objects.get(name="Celero 3 Max")
    assert device.market_scope == "CARRIER_BUYER_SPECIFIC" and device.market_owner == boost
