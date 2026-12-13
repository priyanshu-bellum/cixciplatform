"""BR-TEN-004: a CIXCI admin removes a company (deleted, or archived when history names it) and users."""
import pytest
from django.utils import timezone

from apps.audit.models import AuditRecord
from apps.tenant.models import (Company, CompanyEntity, CompanyRelationship, CompanyStatus, CompanyType,
                                CompanyUserMembership, RelationshipStatus, User)
from apps.tenant.removal import REMOVED_EMAIL_DOMAIN

pytestmark = pytest.mark.django_db


def person(entity, email):
    return User.objects.create_user(email=email, entity=entity, password="x-Pass-12345")


def with_history(user):
    AuditRecord.objects.create(event_code="test.action", event_description="did something", status="success",
                               actor_reference=user.id, company_scope_reference=user.entity.company_id,
                               source_module="test", source_record_type="Test", source_record_id=user.id)
    return user


def product(company, sku):
    from apps.catalog.models import Product
    return Product.objects.create(sku=sku, name=f"Case {sku}", vendor_company_reference=company.id,
                                  company_scope_reference=company.id, launch_date=timezone.now().date())


def order(buyer, entity):
    from apps.routing.models import Order
    return Order.objects.create(company_scope_reference=buyer.id, buyer_reference=buyer.id, buyer_entity_reference=entity.id)


def test_buyer_without_history_is_deleted_with_its_users(admin_client, admin_user, buyer_company, buyer_entity):
    fresh = person(buyer_entity, "fresh@buyer.test")
    worked = with_history(person(buyer_entity, "worked@buyer.test"))
    preview = admin_client.get(f"/api/v1/tenant/companies/{buyer_company.id}/removal-preview/").json()
    assert preview["mode"] == "delete" and preview["users"] == 2 and preview["refused"] is None

    response = admin_client.delete(f"/api/v1/tenant/companies/{buyer_company.id}/")
    assert response.status_code == 200 and response.json()["mode"] == "delete"
    assert not Company.objects.filter(pk=buyer_company.pk).exists()
    assert not CompanyEntity.objects.filter(company_id=buyer_company.pk).exists()
    assert not User.objects.filter(pk=fresh.pk).exists()
    worked.refresh_from_db()
    assert worked.is_active is False and worked.email.endswith(REMOVED_EMAIL_DOMAIN) and worked.entity_id is None
    assert not worked.has_usable_password()
    admin_user.refresh_from_db()
    assert admin_user.is_active is True
    assert AuditRecord.objects.filter(event_code="tenant.company.deleted", company_scope_reference=buyer_company.pk).exists()


def test_buyer_named_on_an_order_is_archived_and_leaves_lists(admin_client, buyer_company, buyer_entity, vendor_company):
    from apps.integration.models import CompanyAPIKey
    order(buyer_company, buyer_entity)
    user = with_history(person(buyer_entity, "keep@buyer.test"))
    idle = person(buyer_entity, "idle@buyer.test")
    key = CompanyAPIKey.objects.create(company_scope_reference=buyer_company.id, label="ERP", token="t" * 40)
    link = CompanyRelationship.objects.create(buyer_company=buyer_company, vendor_company=vendor_company,
                                              status=RelationshipStatus.ACTIVE)
    assert admin_client.get(f"/api/v1/tenant/companies/{buyer_company.id}/removal-preview/").json()["mode"] == "archive"

    response = admin_client.delete(f"/api/v1/tenant/companies/{buyer_company.id}/")
    assert response.status_code == 200 and response.json()["mode"] == "archive"
    buyer_company.refresh_from_db(); user.refresh_from_db(); key.refresh_from_db(); link.refresh_from_db()
    assert buyer_company.status == CompanyStatus.ARCHIVED
    assert user.is_active is False and user.email.endswith(REMOVED_EMAIL_DOMAIN)
    assert not User.objects.filter(pk=idle.pk).exists()
    assert key.is_active is False and link.status == RelationshipStatus.TERMINATED

    def listed(**params):
        rows = admin_client.get("/api/v1/tenant/companies/", {"paginate": "false", **params}).json()
        rows = rows["results"] if isinstance(rows, dict) else rows
        return {row["id"] for row in rows}
    assert str(buyer_company.id) not in listed()
    assert str(buyer_company.id) in listed(include_archived="true")
    assert admin_client.get(f"/api/v1/tenant/companies/{buyer_company.id}/").status_code == 200   # history resolves it


def test_vendor_without_history_is_deleted_with_its_products(admin_client, vendor_company, vendor_entity):
    from apps.catalog.models import Product
    product(vendor_company, "RM-1")
    product(vendor_company, "RM-2")
    response = admin_client.delete(f"/api/v1/tenant/companies/{vendor_company.id}/")
    assert response.json()["mode"] == "delete" and response.json()["counts"]["products"] == 2
    assert not Product.objects.filter(vendor_company_reference=vendor_company.id).exists()
    assert not Company.objects.filter(pk=vendor_company.pk).exists()


def test_vendor_with_history_keeps_its_products_archived(admin_client, vendor_company, vendor_entity, buyer_company):
    from apps.catalog.models import Product, ProductStatus, SellingStatus
    from apps.procurement.models import PurchaseOrder
    item = product(vendor_company, "RM-3")
    PurchaseOrder.objects.create(company_scope_reference=buyer_company.id, buyer_reference=buyer_company.id,
                                 vendor_company_reference=vendor_company.id)
    assert admin_client.delete(f"/api/v1/tenant/companies/{vendor_company.id}/").json()["mode"] == "archive"
    item = Product.objects.get(pk=item.pk)
    assert item.status == ProductStatus.ARCHIVED and item.selling_status == SellingStatus.NOT_FOR_SALE


def test_cixci_internal_and_parents_with_children_are_refused(admin_client, buyer_company):
    internal = Company.objects.create(name="CIXCI Ops", company_type=CompanyType.CIXCI_INTERNAL,
                                      status=CompanyStatus.ACTIVE, slug="cixci-ops")
    assert admin_client.delete(f"/api/v1/tenant/companies/{internal.id}/").status_code == 400
    Company.objects.filter(pk=buyer_company.pk).update(is_parent=True)
    Company.objects.create(name="Child Store", company_type=CompanyType.BUYER, status=CompanyStatus.ACTIVE,
                           slug="child-store", parent_company=Company.objects.get(pk=buyer_company.pk))
    response = admin_client.delete(f"/api/v1/tenant/companies/{buyer_company.id}/")
    assert response.status_code == 400 and "child" in response.json()["error"]
    assert Company.objects.filter(pk=internal.pk).exists() and Company.objects.filter(pk=buyer_company.pk).exists()


def test_a_shared_user_only_loses_the_removed_company(admin_client, buyer_company, buyer_entity, vendor_company):
    user = person(buyer_entity, "shared@buyer.test")
    CompanyUserMembership.objects.create(user=user, company=vendor_company, status="active")
    admin_client.delete(f"/api/v1/tenant/companies/{buyer_company.id}/")
    user.refresh_from_db()
    assert user.is_active is True and user.email == "shared@buyer.test"


def test_user_removal_deletes_or_keeps_for_history_and_frees_the_email(admin_client, buyer_entity):
    fresh = person(buyer_entity, "new@buyer.test")
    assert admin_client.delete(f"/api/v1/tenant/users/{fresh.id}/").json()["result"] == "deleted"
    assert not User.objects.filter(pk=fresh.pk).exists()

    worked = with_history(person(buyer_entity, "old@buyer.test"))
    assert admin_client.delete(f"/api/v1/tenant/users/{worked.id}/").json()["result"] == "deactivated"
    worked.refresh_from_db()
    assert worked.is_active is False and worked.entity_id == buyer_entity.id      # history still shows the company
    rows = admin_client.get("/api/v1/tenant/users/", {"page_size": 100}).json()
    rows = rows["results"] if isinstance(rows, dict) else rows
    assert str(worked.id) not in {row["id"] for row in rows}
    assert person(buyer_entity, "old@buyer.test").is_active                       # the address can be used again
    assert AuditRecord.objects.filter(event_code="tenant.user.removed", source_record_id=worked.id).exists()


def test_admin_cannot_remove_themselves(admin_client, admin_user):
    response = admin_client.delete(f"/api/v1/tenant/users/{admin_user.id}/")
    assert response.status_code == 400
    assert User.objects.filter(pk=admin_user.pk, is_active=True).exists()


def test_cixci_admin_may_remove_the_last_company_admin(admin_client, buyer_entity, cap_factory):
    boss = with_history(person(buyer_entity, "boss@buyer.test"))
    boss.capabilities.add(cap_factory("tenant.company.update"))
    assert admin_client.delete(f"/api/v1/tenant/users/{boss.id}/").status_code == 200


def test_buyer_with_a_device_portfolio_is_still_deleted(admin_client, buyer_company, buyer_entity):
    # The portfolio change log protects the portfolio rows: they must be removed in order, not fall back to archive.
    from apps.devices.models import (BuyerDevicePortfolioChangeRecord, BuyerDevicePortfolioReference, Device, DeviceType,
                                     Manufacturer)
    from apps.devices.services import add_device_to_portfolio
    device = Device.objects.create(name="Phone X", model_number="PX-1", manufacturer=Manufacturer.objects.create(name="Mfr"),
                                   device_type=DeviceType.objects.create(name="Phone", code="phone", status="active"))
    add_device_to_portfolio(person(buyer_entity, "devices@buyer.test"), device.id)
    assert BuyerDevicePortfolioChangeRecord.objects.filter(company_scope_reference=buyer_company.id).exists()
    assert admin_client.delete(f"/api/v1/tenant/companies/{buyer_company.id}/").json()["mode"] == "delete"
    assert not BuyerDevicePortfolioReference.objects.filter(company_scope_reference=buyer_company.id).exists()
