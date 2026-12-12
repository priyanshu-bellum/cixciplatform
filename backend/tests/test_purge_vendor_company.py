"""purge_vendor_company: vendor companies leave every list; history and other companies stay."""
import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.audit.models import AuditRecord
from apps.tenant.models import (Company, CompanyEntity, CompanyRelationship, CompanyStatus, CompanyType,
                                CompanyUserMembership, User)

pytestmark = pytest.mark.django_db


def vendor(name):
    company = Company.objects.create(name=name, company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE,
                                     slug=name.lower().replace(" ", "-"))
    CompanyEntity.objects.create(company=company, name=f"{name} HQ")
    return company


def member(company, email, **extra):
    user = User.objects.create_user(email=email, entity=None, password="x-Pass-12345", **extra)
    CompanyUserMembership.objects.create(user=user, company=company, status="active")
    return user


def run(*names, apply=False, allow_orders=False):
    args = [arg for name in names for arg in ("--vendor", name)]
    call_command("purge_vendor_company", *args, *(["--apply"] if apply else []), *(["--allow-orders"] if allow_orders else []))


def test_dry_run_changes_nothing():
    vendor("Apple")
    run("Apple")
    assert Company.objects.filter(name="Apple").exists()


def test_apply_deletes_vendors_and_links_and_keeps_others(buyer_company):
    apple, other = vendor("Apple"), vendor("Keep Me")
    CompanyRelationship.objects.create(buyer_company=buyer_company, vendor_company=apple)
    lone = member(apple, "lone@example.com")
    admin = member(apple, "admin@example.com", is_cixci_admin=True)
    shared = member(apple, "shared@example.com")
    CompanyUserMembership.objects.create(user=shared, company=other, status="active")
    run("apple", apply=True)
    assert not Company.objects.filter(pk=apple.pk).exists()
    assert not CompanyEntity.objects.filter(company_id=apple.pk).exists()
    assert not CompanyRelationship.objects.filter(vendor_company_id=apple.pk).exists()
    assert Company.objects.filter(pk=other.pk).exists() and Company.objects.filter(pk=buyer_company.pk).exists()
    lone.refresh_from_db(); admin.refresh_from_db(); shared.refresh_from_db()
    assert lone.is_active is False                      # no company left
    assert admin.is_active is True                      # CIXCI admins are never touched
    assert shared.is_active is True                     # still a member of another vendor
    assert AuditRecord.objects.filter(event_code="TENANT_VENDOR_PURGED", company_scope_reference=apple.pk).exists()


def test_vendor_with_products_is_refused():
    from apps.catalog.models import Product
    apple = vendor("Apple")
    Product.objects.create(sku="A-1", name="Case", vendor_company_reference=apple.id, company_scope_reference=apple.id,
                           launch_date=timezone.now().date())
    run("Apple", apply=True)
    assert Company.objects.filter(pk=apple.pk).exists()


def test_vendor_named_on_an_order_needs_allow_orders():
    from unittest import mock
    from apps.tenant.management.commands.purge_vendor_company import Command
    apple = vendor("Apple")
    with mock.patch.object(Command, "_history", return_value={"products": 0, "routing.RoutedSuborder": 1}):
        run("Apple", apply=True)
        assert Company.objects.filter(pk=apple.pk).exists()
        run("Apple", apply=True, allow_orders=True)
    assert not Company.objects.filter(pk=apple.pk).exists()
