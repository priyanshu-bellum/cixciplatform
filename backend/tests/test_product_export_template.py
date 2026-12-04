"""Vendors export their products in the bulk upload template format and import the
same file again without remapping columns or losing data."""
import io
import uuid
from datetime import date
from decimal import Decimal

import openpyxl
import pytest

from apps.catalog.bulk_template import TEMPLATE_COLUMNS
from apps.catalog.models import DynamicDropdownConfig, Product, ProductCompatibilityAssertion, ProductStatus
from apps.devices.models import Device, DeviceType, Manufacturer
from apps.media.models import MediaAsset

pytestmark = pytest.mark.django_db
HEADERS = [name for name, _ in TEMPLATE_COLUMNS]


@pytest.fixture
def exported_setup(vendor_user, approve_supplier_brand):
    company = vendor_user.entity.company
    approve_supplier_brand(company, "TestBrand")
    DynamicDropdownConfig.objects.get_or_create(field_name="brand", value="TestBrand", display_name="TestBrand")
    kind, _ = DeviceType.objects.update_or_create(code="phone", defaults={"name": "Phone", "status": "active", "is_active": True})
    DynamicDropdownConfig.objects.update_or_create(field_name="product_category", value="Cases", defaults={
        "display_name": "Cases", "status": "active", "compatibility_mode": "device_specific", "eligible_device_types": ["phone"],
        "accessory_fields": [], "compatibility_rules": {"_eligible_type_ids": [str(kind.pk)]}})
    device = Device.objects.create(name="iPhone 12", manufacturer=Manufacturer.objects.create(name="Apple"),
                                   device_type=kind, launch_date=date(2020, 10, 1))
    product = Product.objects.create(name="Clear Case", sku="EXP-001", upc="012345678905", brand="TestBrand",
        product_category="Cases", color="Clear", system_color="White", system_colors=["White"], series="Clarity",
        vendor_wholesale_price_amount=Decimal("5.00"), msrp=Decimal("19.99"), map_price=Decimal("15.00"),
        length=Decimal("6.1"), width=Decimal("3.0"), height=Decimal("0.5"), weight=Decimal("0.2"), warranty="1 Year",
        short_description="Slim clear case.", description="A slim clear case.", inventory_level=40,
        vendor_company_reference=company.id, company_scope_reference=company.id, status=ProductStatus.ACTIVE,
        compatibility_mode="direct_device", launch_date=date(2024, 1, 15))
    asset = MediaAsset.objects.create(asset_type="product_image", status="ready", review_status="approved", owner_module="catalog",
        owner_record_id=product.pk, company_scope_reference=company.id, original_filename="primary.jpg", file_extension=".jpg",
        mime_type="image/jpeg", content_hash=uuid.uuid4().hex, storage_key=f"{company.id}/product_image/{uuid.uuid4()}/primary")
    Product.objects.filter(pk=product.pk).update(primary_image_reference=asset.pk)
    ProductCompatibilityAssertion.objects.create(product=product, device_reference=device.id, is_compatible=True,
        is_excluded=False, compatibility_basis="imported")
    product.refresh_from_db()
    return product


def read(response):
    sheet = openpyxl.load_workbook(io.BytesIO(response.content)).active
    rows = list(sheet.iter_rows(values_only=True))
    return list(rows[0]), [dict(zip(rows[0], row)) for row in rows[1:]]


def test_export_uses_the_template_headers_and_values(vendor_client, exported_setup):
    response = vendor_client.get("/api/v1/catalog/products/export-template/")
    assert response.status_code == 200, response.content[:300]
    headers, rows = read(response)
    template_headers, _ = read(vendor_client.get("/api/v1/catalog/products/bulk-upload-template/"))
    assert headers == template_headers == HEADERS
    row = rows[0]
    assert (row["SKU"], row["UPC"], row["Product Status"], row["Launch Date"]) == ("EXP-001", "012345678905", "Active", "01/15/2024")
    assert row["Device Compatibility"] == "Apple iPhone 12" and row["Universal Device Types"] is None
    assert row["Vendor Wholesale Price"] == 5 and row["Recommended Accessory"] == "No" and row["Image URL 1"]


def test_buyers_cannot_use_the_reimport_export(buyer_client):
    assert buyer_client.get("/api/v1/catalog/products/export-template/").status_code == 403


def test_exported_file_imports_back_without_changes(vendor_client, exported_setup):
    product = exported_setup
    assets_before = MediaAsset.objects.count()
    exported = vendor_client.get("/api/v1/catalog/products/export-template/").content
    upload = io.BytesIO(exported); upload.name = "CIXCI_Product_Export.xlsx"
    response = vendor_client.post("/api/v1/catalog/products/bulk_upload/", {"file": upload, "update_mode": "upsert"}, format="multipart")
    assert response.data.get("rows_failed", 0) == 0, response.data
    fresh = Product.objects.get(pk=product.pk)
    assert fresh.status == ProductStatus.ACTIVE, {k: v for k, v in response.data.items() if k != "compatibility_results"}
    assert fresh.primary_image_reference == product.primary_image_reference and MediaAsset.objects.count() == assets_before
    assert (fresh.name, fresh.msrp, fresh.map_price, fresh.inventory_level, fresh.upc) == (
        product.name, product.msrp, product.map_price, product.inventory_level, product.upc)
    assert ProductCompatibilityAssertion.objects.filter(product=fresh, is_compatible=True, is_excluded=False).count() == 1


def test_reimport_keeps_a_system_color_that_is_no_longer_approved(vendor_client, exported_setup):
    """Live data has products with "Multi-Color", which is not on the approved list."""
    product = exported_setup
    Product.objects.filter(pk=product.pk).update(system_color="Multi-Color", system_colors=["Multi-Color"], warranty="")
    exported = vendor_client.get("/api/v1/catalog/products/export-template/").content
    upload = io.BytesIO(exported); upload.name = "CIXCI_Product_Export.xlsx"
    response = vendor_client.post("/api/v1/catalog/products/bulk_upload/", {"file": upload, "update_mode": "upsert"}, format="multipart")
    assert response.data.get("rows_failed", 0) == 0, response.data.get("errors")
    assert Product.objects.get(pk=product.pk).system_color == "Multi-Color"
    # A new color that is not approved is still refused.
    sheet = openpyxl.load_workbook(io.BytesIO(exported))
    ws = sheet.active
    ws.cell(row=2, column=HEADERS.index("System Color") + 1, value="Rainbow")
    changed = io.BytesIO(); sheet.save(changed); changed.seek(0); changed.name = "CIXCI_Product_Export.xlsx"
    response = vendor_client.post("/api/v1/catalog/products/bulk_upload/", {"file": changed, "update_mode": "upsert"}, format="multipart")
    assert response.data.get("rows_failed") == 1 and "not on the approved list" in str(response.data.get("errors"))


def test_reimport_does_not_demote_an_active_product_missing_dimensions(vendor_client, exported_setup):
    product = exported_setup
    Product.objects.filter(pk=product.pk).update(length=None, width=None)
    exported = vendor_client.get("/api/v1/catalog/products/export-template/").content
    upload = io.BytesIO(exported); upload.name = "CIXCI_Product_Export.xlsx"
    response = vendor_client.post("/api/v1/catalog/products/bulk_upload/", {"file": upload, "update_mode": "upsert"}, format="multipart")
    assert response.data.get("rows_failed", 0) == 0, response.data.get("errors")
    assert Product.objects.get(pk=product.pk).status == ProductStatus.ACTIVE
    # An inactive product without dimensions still cannot be imported straight to Active.
    Product.objects.filter(pk=product.pk).update(status=ProductStatus.INACTIVE)
    upload = io.BytesIO(exported); upload.name = "CIXCI_Product_Export.xlsx"
    vendor_client.post("/api/v1/catalog/products/bulk_upload/", {"file": upload, "update_mode": "upsert"}, format="multipart")
    assert Product.objects.get(pk=product.pk).status == ProductStatus.INACTIVE


def test_reimport_accepts_a_blank_system_color_when_the_color_is_unchanged(vendor_client, exported_setup):
    product = exported_setup
    Product.objects.filter(pk=product.pk).update(system_color="", system_colors=[])
    exported = vendor_client.get("/api/v1/catalog/products/export-template/").content
    upload = io.BytesIO(exported); upload.name = "CIXCI_Product_Export.xlsx"
    response = vendor_client.post("/api/v1/catalog/products/bulk_upload/", {"file": upload, "update_mode": "upsert"}, format="multipart")
    assert response.data.get("rows_failed", 0) == 0, response.data.get("errors")
    # Changing the color still needs a system color.
    sheet = openpyxl.load_workbook(io.BytesIO(exported)); ws = sheet.active
    ws.cell(row=2, column=HEADERS.index("Color") + 1, value="Smoke")
    changed = io.BytesIO(); sheet.save(changed); changed.seek(0); changed.name = "CIXCI_Product_Export.xlsx"
    response = vendor_client.post("/api/v1/catalog/products/bulk_upload/", {"file": changed, "update_mode": "upsert"}, format="multipart")
    assert response.data.get("rows_failed") == 1 and "System Color is required" in str(response.data.get("errors"))
