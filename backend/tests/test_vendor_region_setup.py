"""BR-REG-002: the onboarding distribution center, the Add Region flow and By Product shipping fees."""
import importlib
import json

import pytest
from django.apps import apps as django_apps
from django.utils import timezone

from apps.audit.models import AuditRecord
from apps.catalog.models import Product
from apps.pricing.models import VendorProductShippingFee, VendorRegionalShippingFee
from apps.pricing.services import create_shipping_fee_snapshot, product_shipping_fee
from apps.tenant.models import Company, DistributionCenter, OperatingRegion, RegionChangeEvent

pytestmark = pytest.mark.django_db

ADDRESS = {"address_line1": "100 Warehouse Way", "address_line2": "Dock 4", "city": "Atlanta",
           "region_code": "GA", "zip": "30301", "country_code": "USA"}


def onboard_vendor(admin_client, name="Sahara Case", address=ADDRESS, **extra):
    payload = {"name": name, "slug": name.lower().replace(" ", "-"), "company_type": "vendor", "status": "draft",
               "country_code": "USA", "primary_contact_name": "Dana Lee", "primary_contact_email": "dana@sahara.test",
               "phone_number": "555-0100", "return_address": json.dumps(address) if address else "", **extra}
    response = admin_client.post("/api/v1/tenant/companies/", payload, format="json")
    assert response.status_code == 201, response.data
    return response


def product_of(vendor, sku):
    return Product.objects.create(name=f"Product {sku}", sku=sku, product_type="case", company_scope_reference=vendor.id,
                                  vendor_company_reference=vendor.id, launch_date=timezone.localdate())


@pytest.fixture
def sahara(admin_client):
    response = onboard_vendor(admin_client)
    OperatingRegion.objects.create(code="CA", name="Canada")
    return Company.objects.get(pk=response.data["id"])


def add_region(admin_client, vendor, **payload):
    return admin_client.post(f"/api/v1/tenant/companies/{vendor.id}/add-region/", {"region_code": "CA", **payload}, format="json")


NEW_CENTER = {"name": "Sahara Toronto", "address_line1": "5 King St W", "city": "Toronto", "state": "ON",
              "zip_code": "M5H 1A1", "country_code": "CA", "contact_name": "Ravi Shah",
              "contact_email": "ravi@sahara.test", "contact_phone": "416-555-0100"}


def test_new_vendor_gets_its_distribution_center_and_home_region(admin_client):
    response = onboard_vendor(admin_client)
    assert response.data["approved_regions"] == ["US"]
    vendor = Company.objects.get(pk=response.data["id"])
    center = DistributionCenter.objects.get(vendor_company=vendor)
    assert center.is_primary and center.status == "active"
    assert (center.address_line1, center.address_line2, center.city, center.state, center.zip_code) == (
        "100 Warehouse Way", "Dock 4", "Atlanta", "GA", "30301")
    assert (center.country_code, center.region_code, center.served_regions) == ("US", "US", ["US"])
    assert (center.contact_name, center.contact_email, center.contact_phone) == ("Dana Lee", "dana@sahara.test", "555-0100")
    assert not center.region_configuration_required
    assert OperatingRegion.objects.get(code="US").is_active
    event = RegionChangeEvent.objects.get(vendor_company=vendor)
    assert (event.region_code, event.action, event.regions_after) == ("US", "region_activated", ["US"])
    # The home region comes without a fee; the fee stays a separate, deliberate entry.
    assert not VendorRegionalShippingFee.objects.filter(vendor_company_reference=vendor.id).exists()
    for code in ("tenant.distribution_center.created", "tenant.distribution_center.region_linked", "tenant.vendor.region_activated"):
        assert AuditRecord.objects.filter(event_code=code, company_scope_reference=vendor.id).exists(), code
    listed = admin_client.get("/api/v1/tenant/distribution-centers/", {"vendor_company": str(vendor.id)})
    assert [row["name"] for row in listed.data["results"]] == ["Sahara Case Distribution Center"]


def test_no_center_or_region_without_an_address_or_for_a_buyer(admin_client):
    vendor = onboard_vendor(admin_client, name="No Address Vendor", address=None)
    assert vendor.data["approved_regions"] == []
    buyer = admin_client.post("/api/v1/tenant/companies/", {"name": "Plain Buyer", "slug": "plain-buyer",
        "company_type": "buyer", "status": "draft", "country_code": "USA"}, format="json")
    assert buyer.status_code == 201, buyer.data
    assert not DistributionCenter.objects.exists()
    assert not RegionChangeEvent.objects.exists()


def test_a_retired_home_region_is_not_reopened_by_onboarding(admin_client):
    OperatingRegion.objects.create(code="US", name="United States", is_active=False)
    response = onboard_vendor(admin_client)
    assert response.data["approved_regions"] == []
    center = DistributionCenter.objects.get()
    assert center.served_regions == [] and center.region_configuration_required
    assert not OperatingRegion.objects.get(code="US").is_active


def test_editing_the_onboarding_address_updates_the_same_center_and_grants_nothing(admin_client):
    created = onboard_vendor(admin_client, name="Late Address Vendor", address=None)
    vendor_id = created.data["id"]
    first = admin_client.patch(f"/api/v1/tenant/companies/{vendor_id}/", {"return_address": json.dumps(ADDRESS)}, format="json")
    assert first.status_code == 200, first.data
    center = DistributionCenter.objects.get(vendor_company_id=vendor_id)
    assert center.is_primary and center.city == "Atlanta"
    # An existing vendor is never given a region by saving its address.
    assert Company.objects.get(pk=vendor_id).approved_regions == []
    moved = admin_client.patch(f"/api/v1/tenant/companies/{vendor_id}/", {"return_address": json.dumps(
        {**ADDRESS, "address_line1": "9 New Road", "city": "Dallas", "region_code": "TX", "zip": "75001"})}, format="json")
    assert moved.status_code == 200, moved.data
    center.refresh_from_db()
    assert DistributionCenter.objects.filter(vendor_company_id=vendor_id).count() == 1
    assert (center.address_line1, center.city, center.state) == ("9 New Road", "Dallas", "TX")
    assert AuditRecord.objects.filter(event_code="tenant.distribution_center.updated", source_record_id=center.id).exists()


def test_add_region_with_the_current_center_and_a_flat_fee(admin_client, sahara):
    center = DistributionCenter.objects.get(vendor_company=sahara)
    response = add_region(admin_client, sahara, reason="Ships to Canada from Atlanta",
                          distribution_center={"id": str(center.id)},
                          shipping_fee={"fee_type": "flat", "fee_amount": "12.50", "currency": "USD"})
    assert response.status_code == 200, response.data
    sahara.refresh_from_db(); center.refresh_from_db()
    assert sahara.approved_regions == ["US", "CA"]
    assert center.served_regions == ["US", "CA"]
    assert DistributionCenter.objects.filter(vendor_company=sahara).count() == 1
    fee = VendorRegionalShippingFee.objects.get(vendor_company_reference=sahara.id, region_code="CA")
    assert (fee.fee_type, str(fee.fee_amount), fee.currency, fee.status) == ("flat", "12.5000", "USD", "active")
    assert response.data["event"]["reason"] == "Ships to Canada from Atlanta"
    assert response.data["shipping_fee"]["vendor_name"] == "Sahara Case"
    # Adding the same region again is refused.
    again = add_region(admin_client, sahara, distribution_center={"id": str(center.id)}, shipping_fee={"keep_existing": True})
    assert again.status_code == 400


def test_add_region_with_a_new_center_and_fees_by_product(admin_client, sahara):
    protector, speaker, unlisted = (product_of(sahara, sku) for sku in ("SCREEN-1", "SPEAKER-1", "CABLE-1"))
    fees = {"fee_type": "per_product", "fee_amount": "7", "currency": "USD", "product_fees": [
        {"product_reference": str(protector.id), "fee_amount": "5"},
        {"product_reference": str(speaker.id), "fee_amount": "10"}]}
    response = add_region(admin_client, sahara, distribution_center=NEW_CENTER, shipping_fee=fees)
    assert response.status_code == 200, response.data
    center = DistributionCenter.objects.get(vendor_company=sahara, is_primary=False)
    assert (center.name, center.country_code, center.region_code, center.served_regions) == ("Sahara Toronto", "CA", "CA", ["CA"])
    assert (center.contact_name, center.contact_email, center.contact_phone) == ("Ravi Shah", "ravi@sahara.test", "416-555-0100")
    # The home center keeps shipping to its own region only.
    assert DistributionCenter.objects.get(vendor_company=sahara, is_primary=True).served_regions == ["US"]
    fee = VendorRegionalShippingFee.objects.get(vendor_company_reference=sahara.id, region_code="CA")
    assert [(row["sku"], row["fee_amount"]) for row in response.data["shipping_fee"]["product_fees"]] == [
        ("SCREEN-1", "5.0000"), ("SPEAKER-1", "10.0000")]
    assert [str(product_shipping_fee(fee, product.id)) for product in (protector, speaker, unlisted)] == ["5.0000", "10.0000", "7.0000"]
    assert AuditRecord.objects.filter(event_code="pricing.shipping_fee.product_fees_set", source_record_id=fee.id).exists()
    # How one shipment combines several products is not decided: nothing is frozen for an order.
    assert create_shipping_fee_snapshot(sahara.id, "CA", order_reference=protector.id) is None
    sahara.refresh_from_db()
    assert sahara.approved_regions == ["US", "CA"]


@pytest.mark.parametrize("change,field", [
    ({"distribution_center": {**NEW_CENTER, "contact_email": ""}}, "distribution_center"),
    ({"distribution_center": {**NEW_CENTER, "contact_email": "not-an-email"}}, "distribution_center"),
    ({"distribution_center": None}, "distribution_center"),
    ({"shipping_fee": {"fee_type": "flat", "fee_amount": "5"}}, "shipping_fee"),
    ({"shipping_fee": {"fee_type": "flat", "fee_amount": "-1", "currency": "USD"}}, "shipping_fee"),
    ({"shipping_fee": {"keep_existing": True}}, "shipping_fee"),
    ({"region_code": "MX"}, "region_code"),
])
def test_add_region_saves_nothing_when_a_part_is_refused(admin_client, sahara, change, field):
    payload = {"distribution_center": NEW_CENTER, "shipping_fee": {"fee_type": "flat", "fee_amount": "5", "currency": "USD"}, **change}
    response = add_region(admin_client, sahara, **payload)
    assert response.status_code == 400, response.data
    assert field in response.data["detail"]
    sahara.refresh_from_db()
    assert sahara.approved_regions == ["US"]
    assert DistributionCenter.objects.filter(vendor_company=sahara).count() == 1
    assert not VendorRegionalShippingFee.objects.filter(vendor_company_reference=sahara.id).exists()


def test_add_region_refuses_another_vendors_center_and_products(admin_client, sahara, vendor_company):
    foreign_center = DistributionCenter.objects.create(vendor_company=vendor_company, name="Other vendor center")
    flat = {"fee_type": "flat", "fee_amount": "5", "currency": "USD"}
    assert add_region(admin_client, sahara, distribution_center={"id": str(foreign_center.id)}, shipping_fee=flat).status_code == 400
    assert add_region(admin_client, sahara, distribution_center={"id": "not-an-id"}, shipping_fee=flat).status_code == 400
    foreign_product = product_of(vendor_company, "FOREIGN-1")
    own_center = DistributionCenter.objects.get(vendor_company=sahara)
    response = add_region(admin_client, sahara, distribution_center={"id": str(own_center.id)}, shipping_fee={
        "fee_type": "per_product", "fee_amount": "5", "currency": "USD",
        "product_fees": [{"product_reference": str(foreign_product.id), "fee_amount": "9"}]})
    assert response.status_code == 400, response.data
    own_center.refresh_from_db(); sahara.refresh_from_db()
    assert own_center.served_regions == ["US"] and sahara.approved_regions == ["US"]
    assert not VendorProductShippingFee.objects.exists()


def test_add_region_keeps_or_protects_an_existing_fee(admin_client, sahara):
    center = DistributionCenter.objects.get(vendor_company=sahara)
    existing = VendorRegionalShippingFee.objects.create(vendor_company_reference=sahara.id, region_code="CA", fee_amount="8", currency="USD", status="active")
    clash = add_region(admin_client, sahara, distribution_center={"id": str(center.id)},
                       shipping_fee={"fee_type": "flat", "fee_amount": "5", "currency": "USD"})
    assert clash.status_code == 400 and "shipping_fee" in clash.data["detail"]
    kept = add_region(admin_client, sahara, distribution_center={"id": str(center.id)}, shipping_fee={"keep_existing": True})
    assert kept.status_code == 200, kept.data
    assert kept.data["shipping_fee"]["id"] == str(existing.id)
    assert VendorRegionalShippingFee.objects.filter(vendor_company_reference=sahara.id).count() == 1


def test_add_region_is_for_cixci_admins_only(sahara, vendor_client, buyer_client):
    payload = {"region_code": "CA", "distribution_center": NEW_CENTER, "shipping_fee": {"fee_type": "flat", "fee_amount": "5", "currency": "USD"}}
    for client in (vendor_client, buyer_client):
        assert client.post(f"/api/v1/tenant/companies/{sahara.id}/add-region/", payload, format="json").status_code == 403
    sahara.refresh_from_db()
    assert sahara.approved_regions == ["US"]


def test_product_fees_are_replaced_and_dropped_with_the_fee_type(admin_client, sahara):
    protector, speaker = product_of(sahara, "SCREEN-1"), product_of(sahara, "SPEAKER-1")
    created = admin_client.post("/api/v1/pricing/shipping-fees/", {"vendor_company_reference": str(sahara.id), "region_code": "CA",
        "fee_type": "per_product", "fee_amount": "7", "currency": "USD", "status": "draft",
        "product_fees": [{"product_reference": str(protector.id), "fee_amount": "5"}]}, format="json")
    assert created.status_code == 201, created.data
    url = f"/api/v1/pricing/shipping-fees/{created.data['id']}/"
    # Saving other fields leaves the product rows as they are.
    assert admin_client.patch(url, {"fee_amount": "8"}, format="json").data["product_fees"][0]["sku"] == "SCREEN-1"
    replaced = admin_client.patch(url, {"product_fees": [{"product_reference": str(speaker.id), "fee_amount": "10"}]}, format="json")
    assert [(row["sku"], row["fee_amount"]) for row in replaced.data["product_fees"]] == [("SPEAKER-1", "10.0000")]
    twice = admin_client.patch(url, {"product_fees": [{"product_reference": str(speaker.id), "fee_amount": "1"},
                                                     {"product_reference": str(speaker.id), "fee_amount": "2"}]}, format="json")
    assert twice.status_code == 400
    on_flat = admin_client.post("/api/v1/pricing/shipping-fees/", {"vendor_company_reference": str(sahara.id), "region_code": "CA",
        "fee_type": "flat", "fee_amount": "7", "currency": "USD", "status": "draft",
        "product_fees": [{"product_reference": str(protector.id), "fee_amount": "5"}]}, format="json")
    assert on_flat.status_code == 400
    flat = admin_client.patch(url, {"fee_type": "flat"}, format="json")
    assert flat.status_code == 200 and flat.data["product_fees"] == []
    assert not VendorProductShippingFee.objects.exists()


def test_distribution_center_belongs_to_one_vendor(admin_client, vendor_client, vendor_user, vendor_company, buyer_company, sahara, cap_factory):
    for code in ("tenant.distribution_center.create", "tenant.distribution_center.update", "tenant.distribution_center.list"):
        vendor_user.capabilities.add(cap_factory(code))
    foreign = vendor_client.post("/api/v1/tenant/distribution-centers/", {"vendor_company": str(sahara.id), "name": "Injected"}, format="json")
    assert foreign.status_code == 400
    assert not DistributionCenter.objects.filter(name="Injected").exists()
    assert vendor_client.get("/api/v1/tenant/distribution-centers/").data["results"] == []
    on_buyer = admin_client.post("/api/v1/tenant/distribution-centers/", {"vendor_company": str(buyer_company.id), "name": "On a buyer"}, format="json")
    assert on_buyer.status_code == 400
    made = admin_client.post("/api/v1/tenant/distribution-centers/", {"vendor_company": str(vendor_company.id), "name": "Vendor Inc East",
        "country_code": "USA", "contact_name": "Kim", "contact_email": "kim@vendor.test", "contact_phone": "555-0111"}, format="json")
    assert made.status_code == 201, made.data
    assert (made.data["country_code"], made.data["region_code"], made.data["is_primary"]) == ("US", "US", False)
    moved = admin_client.patch(f"/api/v1/tenant/distribution-centers/{made.data['id']}/", {"vendor_company": str(sahara.id)}, format="json")
    assert moved.status_code == 400
    unknown = admin_client.patch(f"/api/v1/tenant/distribution-centers/{made.data['id']}/", {"served_regions": ["ZZ"]}, format="json")
    assert unknown.status_code == 400
    renamed = admin_client.patch(f"/api/v1/tenant/distribution-centers/{made.data['id']}/", {"name": "Vendor Inc East Coast", "served_regions": ["CA"]}, format="json")
    assert renamed.status_code == 200, renamed.data
    assert AuditRecord.objects.filter(event_code="tenant.distribution_center.updated", source_record_id=made.data["id"]).exists()


def test_rollout_backfill_lists_existing_onboarding_addresses_once(vendor_company, buyer_company):
    backfill = importlib.import_module("apps.tenant.migrations.0019_primary_distribution_centers").backfill
    Company.objects.filter(pk=vendor_company.pk).update(return_address=json.dumps(ADDRESS), approved_regions=["US"],
                                                       primary_contact_name="Pat", phone_number="555-0199")
    typed = Company.objects.create(name="Typed Address Vendor", company_type="vendor", status="draft", slug="typed-address-vendor",
                                   return_address=json.dumps({**ADDRESS, "address_line1": "77 Typed St", "country_code": "CAN"}))
    already = DistributionCenter.objects.create(vendor_company=typed, name="Typed by hand", address_line1="77 typed st")
    Company.objects.create(name="Empty Vendor", company_type="vendor", status="draft", slug="empty-vendor")
    Company.objects.filter(pk=buyer_company.pk).update(return_address=json.dumps(ADDRESS))
    backfill(django_apps, None)
    center = DistributionCenter.objects.get(vendor_company=vendor_company)
    assert center.is_primary and center.served_regions == ["US"] and center.region_code == "US"
    assert (center.contact_name, center.contact_phone) == ("Pat", "555-0199")
    already.refresh_from_db()
    assert already.is_primary and DistributionCenter.objects.filter(vendor_company=typed).count() == 1
    assert DistributionCenter.objects.count() == 2
    typed.refresh_from_db(); vendor_company.refresh_from_db()
    # The rollout gives no vendor a region.
    assert typed.approved_regions == [] and vendor_company.approved_regions == ["US"]
    record = AuditRecord.objects.get(event_code="tenant.distribution_center.onboarding_backfill")
    assert json.loads(record.event_description) == {"vendors": 3, "created": 1, "marked_primary": 1, "without_address": 1}
    backfill(django_apps, None)
    assert DistributionCenter.objects.count() == 2
    assert AuditRecord.objects.filter(event_code="tenant.distribution_center.onboarding_backfill").count() == 1
