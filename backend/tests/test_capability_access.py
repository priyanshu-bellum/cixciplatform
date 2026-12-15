"""TASK-098 / BR-TEN-006: readable capabilities, company defaults and the Access & Permissions page."""
import json

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.tenant.capability_catalog import BUYER_DEFAULTS, CARRIER_DEFAULTS, CATALOG_ENTRIES, VENDOR_DEFAULTS
from apps.tenant.models import Capability, Company, CompanyUserMembership, User
from apps.tenant.services import check_access

pytestmark = pytest.mark.django_db


def codes(company):
    return set(company.capabilities.values_list("code", flat=True))


def make_company(name, kind, buyer_type=None):
    return Company.objects.create(name=name, slug=name.lower().replace(" ", "-"), company_type=kind, status="active",
                                  external_id=json.dumps({"buyer_type": buyer_type}) if buyer_type else "")


def member(company, email, admin=False):
    entity = company.entities.first() if hasattr(company, "entities") else None
    from apps.tenant.models import CompanyEntity
    entity = entity or CompanyEntity.objects.filter(company=company).first()
    user = User.objects.create_user(email=email, entity=entity, password="x-Password-1", is_active=True)
    membership = CompanyUserMembership.objects.create(user=user, company=company, entity=entity, status="active",
                                                      role_bundle="member", is_company_admin=admin)
    return user, membership


def as_user(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_new_companies_start_with_the_defaults_of_their_type():
    assert codes(make_company("Plain Buyer", "buyer")) == set(BUYER_DEFAULTS)
    assert codes(make_company("Carrier Buyer", "buyer", "mvno")) == set(BUYER_DEFAULTS + CARRIER_DEFAULTS)
    assert codes(make_company("Case Vendor", "vendor")) == set(VENDOR_DEFAULTS)


def test_a_switched_off_default_stays_off_and_a_new_carrier_gets_device_requests():
    company = make_company("Later Carrier", "buyer")
    company.capabilities.remove(Capability.objects.get(code="procurement.po.create"))
    company.name = "Later Carrier Inc"
    company.save()
    assert "procurement.po.create" not in codes(company)          # not switched back on by a save
    company.external_id = json.dumps({"buyer_type": "wireless_carrier"})
    company.save()
    assert set(CARRIER_DEFAULTS) <= codes(company)


def test_company_defaults_grant_access_and_switching_one_off_takes_it_away(admin_client):
    company = make_company("Access Buyer", "buyer")
    user, _ = member(company, "buyer.one@access.test")
    assert check_access(user, "procurement.po.create", company_id=company.id).granted
    assert not user.capabilities.exists()                          # nothing copied to the user
    assert admin_client.post(f"/api/v1/tenant/companies/{company.id}/remove_capability/",
                             {"capability_code": "procurement.po.create"}, format="json").status_code == 200
    assert not check_access(user, "procurement.po.create", company_id=company.id).granted
    assert not check_access(user, "devices.device.manage", company_id=company.id).granted


def test_only_capabilities_meant_for_the_company_type_can_be_switched_on(admin_client):
    buyer = make_company("Picky Buyer", "buyer")
    url = f"/api/v1/tenant/companies/{buyer.id}/assign_capability/"
    for code in ("devices.device.manage", "catalog.product.create", "devices.dqe.create"):   # admin-only, vendor-only, carrier-only
        response = admin_client.post(url, {"capability_code": code}, format="json")
        assert response.status_code == 400, code
        assert CATALOG_ENTRIES[code][0] in response.data["error"]
    assert admin_client.post(url, {"capability_code": "tenant.relationship.create"}, format="json").status_code == 200
    assert "tenant.relationship.create" in codes(buyer)
    assert AuditRecord.objects.filter(event_code="tenant.company.capability_assigned", company_scope_reference=buyer.id).exists()


def test_switching_off_a_company_grant_keeps_it_for_users_given_it_individually(admin_client):
    company = make_company("Mixed Buyer", "buyer")
    cap = Capability.objects.get(code="tenant.relationship.create")
    company.capabilities.add(cap)
    kept, kept_membership = member(company, "kept@mixed.test")
    copied, _ = member(company, "copied@mixed.test")
    kept_membership.assigned_capabilities.add(cap)
    kept.capabilities.add(cap)
    copied.capabilities.add(cap)                                   # copy left by the old company grant
    admin_client.post(f"/api/v1/tenant/companies/{company.id}/remove_capability/", {"capability_code": cap.code}, format="json")
    assert check_access(kept, cap.code, company_id=company.id).granted
    assert not check_access(copied, cap.code, company_id=company.id).granted


def test_reset_puts_back_exactly_the_defaults(admin_client):
    company = make_company("Reset Vendor", "vendor")
    company.capabilities.remove(Capability.objects.get(code="catalog.product.delete"))
    company.capabilities.add(Capability.objects.get(code="routing.export.list"))
    response = admin_client.post(f"/api/v1/tenant/companies/{company.id}/reset_capabilities/", {}, format="json")
    assert response.status_code == 200 and codes(company) == set(VENDOR_DEFAULTS)
    record = AuditRecord.objects.get(event_code="tenant.company.capabilities_reset", company_scope_reference=company.id)
    assert json.loads(record.event_description) == {"added": ["catalog.product.delete"], "removed": ["routing.export.list"]}


def test_the_access_page_reads_one_company_and_its_users(admin_client, buyer_client):
    company = make_company("Page Buyer", "buyer")
    user, membership = member(company, "page@buyer.test")
    membership.assigned_capabilities.add(Capability.objects.get(code="tenant.relationship.create"))
    data = admin_client.get(f"/api/v1/tenant/companies/{company.id}/access/").data
    assert set(data["granted"]) == set(BUYER_DEFAULTS) and data["defaults"] == BUYER_DEFAULTS
    assert "catalog.product.create" not in data["allowed"] and "devices.device.manage" not in data["allowed"]
    assert "procurement.po.create" in data["allowed"]
    row = next(row for row in data["users"] if row["email"] == user.email)
    assert row["membership_id"] == str(membership.id) and row["assigned"] == ["tenant.relationship.create"]
    assert buyer_client.get(f"/api/v1/tenant/companies/{company.id}/access/").status_code == 403


def test_the_catalog_names_every_capability_and_whom_it_is_for(buyer_client):
    data = buyer_client.get("/api/v1/tenant/capabilities/catalog/").data
    rows = {row["code"]: row for row in data["capabilities"]}
    assert set(CATALOG_ENTRIES) <= set(rows)
    assert rows["procurement.po.create"]["name"] == "Create purchase orders" and rows["procurement.po.create"]["audience"] == "buyer"
    assert "buyer" in rows["procurement.po.create"]["default_for"]
    assert rows["devices.device.manage"]["audience"] == "admin"
    listed = {row["code"]: row for row in buyer_client.get("/api/v1/tenant/capabilities/").data}
    assert listed["fulfillment.return.create"]["name"] == "Start returns"   # older dropdowns read names too


def test_individual_grants_follow_the_same_rules_and_are_audited(admin_client):
    company = make_company("Team Buyer", "buyer")
    lead, _ = member(company, "lead@team.test", admin=True)
    plain, plain_membership = member(company, "plain@team.test")
    url = f"/api/v1/tenant/memberships/{plain_membership.id}/assign-capability/"
    assert admin_client.post(url, {"capability_code": "catalog.product.create"}, format="json").status_code == 400
    # Team access is a company default; once switched off, only a Company Admin may still give grants.
    company.capabilities.remove(Capability.objects.get(code="company_user_management.manage_user_access"))
    assert as_user(plain).post(url, {"capability_code": "tenant.relationship.create"}, format="json").status_code == 403
    response = as_user(lead).post(url, {"capability_code": "tenant.relationship.create"}, format="json")   # company admin
    assert response.status_code == 200, response.data
    assert AuditRecord.objects.filter(event_code="tenant.user.capability_assigned", company_scope_reference=company.id).exists()


def test_me_lists_every_capability_the_user_has(buyer_user, buyer_client):
    mine = {row["code"] for row in buyer_client.get("/api/v1/tenant/users/me/").data["capabilities"]}
    assert set(BUYER_DEFAULTS) <= mine


def test_the_migration_gives_existing_companies_their_defaults():
    import importlib
    from django.apps import apps
    buyer, vendor = make_company("Old Buyer", "buyer", "mvno"), make_company("Old Vendor", "vendor")
    buyer.capabilities.clear()
    vendor.capabilities.set(Capability.objects.filter(code="analytics.metrics.list"))
    importlib.import_module("apps.tenant.migrations.0017_capability_defaults").seed(apps, None)
    assert codes(buyer) == set(BUYER_DEFAULTS + CARRIER_DEFAULTS)
    assert codes(vendor) == set(VENDOR_DEFAULTS) | {"analytics.metrics.list"}          # nothing removed


def test_a_company_admin_never_gets_cixci_only_capabilities():
    company = make_company("Admin Buyer", "buyer")
    lead, _ = member(company, "lead@admin-buyer.test", admin=True)
    assert check_access(lead, "tenant.relationship.create", company_id=company.id).granted     # meant for buyers
    for code in ("devices.device.manage", "pricing.profile.delete", "tenant.company.create", "catalog.product.create"):
        assert not check_access(lead, code, company_id=company.id).granted, code


def test_saving_a_whole_set_adds_what_changes_need_and_records_one_change(admin_client):
    company = make_company("Batch Buyer", "buyer")
    wanted = [code for code in BUYER_DEFAULTS if not code.startswith("procurement.")] + ["procurement.po.create", "tenant.relationship.create"]
    response = admin_client.post(f"/api/v1/tenant/companies/{company.id}/set_capabilities/", {"codes": wanted}, format="json")
    assert response.status_code == 200, response.data
    # Creating purchase orders needs seeing them; editing them was switched off.
    assert {"procurement.po.create", "procurement.po.list", "procurement.po.read"} <= codes(company)
    assert "procurement.po.update" not in codes(company)
    assert response.data["removed"] == ["procurement.po.update"]
    assert set(response.data["added"]) == {"tenant.relationship.create", "tenant.relationship.list", "tenant.relationship.read"}
    refused = admin_client.post(f"/api/v1/tenant/companies/{company.id}/set_capabilities/", {"codes": ["devices.device.manage"]}, format="json")
    assert refused.status_code == 400 and "Manage the device catalog" in refused.data["error"]
    history = admin_client.get(f"/api/v1/tenant/companies/{company.id}/access_history/").data
    assert history[0]["kind"] == "capabilities_set" and "Edit purchase orders" in history[0]["removed"]


def test_the_company_list_shows_which_companies_differ_from_defaults(admin_client):
    plain, custom = make_company("Plain Co", "vendor"), make_company("Custom Co", "vendor")
    custom.capabilities.remove(Capability.objects.get(code="catalog.product.delete"))
    custom.capabilities.add(Capability.objects.get(code="routing.export.list"))
    rows = {row["id"]: row for row in admin_client.get("/api/v1/tenant/companies/access_summary/").data}
    assert rows[str(plain.id)] == {"id": str(plain.id), "added": 0, "removed": 0}
    assert rows[str(custom.id)] == {"id": str(custom.id), "added": 1, "removed": 1}


def test_a_users_individual_set_is_saved_at_once(admin_client):
    company = make_company("Set Buyer", "buyer")
    user, membership = member(company, "set@buyer.test")
    url = f"/api/v1/tenant/memberships/{membership.id}/set-capabilities/"
    response = admin_client.post(url, {"codes": ["tenant.relationship.create"]}, format="json")
    assert response.status_code == 200, response.data
    membership.refresh_from_db()
    # Requesting a relationship needs seeing relationships, which buyer defaults do not include.
    assert {cap.code for cap in membership.assigned_capabilities.all()} == {
        "tenant.relationship.create", "tenant.relationship.list", "tenant.relationship.read"}
    assert check_access(user, "tenant.relationship.create", company_id=company.id).granted
    assert admin_client.post(url, {"codes": ["catalog.product.create"]}, format="json").status_code == 400
    admin_client.post(url, {"codes": []}, format="json")
    assert not check_access(user, "tenant.relationship.create", company_id=company.id).granted
    assert AuditRecord.objects.filter(event_code="tenant.user.capabilities_set", company_scope_reference=company.id).count() == 2


def test_the_catalog_says_which_permissions_only_show_data_and_what_others_need(buyer_client):
    rows = {row["code"]: row for row in buyer_client.get("/api/v1/tenant/capabilities/catalog/").data["capabilities"]}
    assert rows["procurement.po.list"]["kind"] == "view" and rows["procurement.po.create"]["kind"] == "change"
    assert rows["procurement.po.create"]["requires"] == ["procurement.po.list", "procurement.po.read"]
    assert rows["company_user_management.grant_company_admin"]["requires"] == ["company_user_management.read_users"]
