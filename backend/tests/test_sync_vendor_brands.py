"""Vendors that sell under their own company name become approved brands."""
from datetime import date
from io import StringIO

import pytest
from django.core.management import call_command

from apps.catalog.models import Brand, DynamicDropdownConfig, Product, VendorBrandRelationship
from apps.tenant.models import Company, CompanyStatus, CompanyType

pytestmark = pytest.mark.django_db


def vendor_with_brand(name, brand):
    company = Company.objects.create(name=name, company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE, slug=name.lower().replace(" ", "-"))
    Product.objects.create(name=f"{brand} Case", sku=f"{name[:4]}-1", upc="012345678912", brand=brand, product_category="Cases",
                           vendor_company_reference=company.id, company_scope_reference=company.id, status="active",
                           msrp=10, launch_date=date(2024, 1, 1))
    return company


def run(*args):
    out = StringIO()
    call_command("sync_vendor_brands", *args, stdout=out)
    return out.getvalue()


def test_dry_run_then_apply_registers_own_brand_vendors_once(admin_user, admin_client):
    cell = vendor_with_brand("Cell Helmet", "Cell Helmet")
    other = vendor_with_brand("Balaji Wireless", "ZIZO")
    assert "Cell Helmet" in run() and "Balaji" not in run()
    assert not DynamicDropdownConfig.objects.filter(field_name="brand", value="Cell Helmet").exists()

    assert "Applied for 1 vendor" in run("--apply")
    assert DynamicDropdownConfig.objects.get(field_name="brand", value="Cell Helmet").status == "active"
    brand = Brand.objects.get(canonical_key="cell helmet")
    link = VendorBrandRelationship.objects.get(vendor_company=cell, brand=brand)
    assert link.relationship_type == "owned" and link.is_active and link.approved_by == admin_user
    assert not VendorBrandRelationship.objects.filter(vendor_company=other).exists()
    assert "Nothing to do" in run("--apply")

    brands = admin_client.get("/api/v1/catalog/products/filter-options/").data["brands"]
    assert {"Cell Helmet", "ZIZO"} <= set(brands)
