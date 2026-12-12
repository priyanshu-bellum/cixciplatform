"""purge_vendor_products: one vendor's products and images go; everything else stays."""
from decimal import Decimal
from unittest import mock

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.audit.models import AuditRecord
from apps.catalog.models import Product, ProductCompatibilityAssertion, ProductStatus
from apps.media.models import MediaAsset, Rendition
from apps.tenant.models import Company, CompanyStatus, CompanyType
from tests.assortment import give_ready_image

pytestmark = pytest.mark.django_db

COMMAND = "apps.catalog.management.commands.purge_vendor_products"


def make(vendor, sku):
    product = Product.objects.create(sku=sku, name=f"Case {sku}", upc=f"81000{abs(hash(sku)) % 10**7:07d}",
        vendor_wholesale_price_amount=Decimal("5"), msrp=Decimal("20"), status=ProductStatus.ACTIVE,
        vendor_company_reference=vendor.id, company_scope_reference=vendor.id, launch_date=timezone.now().date())
    asset = give_ready_image(product)
    Rendition.objects.create(asset=asset, rendition_type="thumbnail_200", storage_key=f"{asset.storage_key}.thumb.webp",
                             mime_type="image/webp", is_ready=True)
    return product, asset


@pytest.fixture
def setup(vendor_company):
    other = Company.objects.create(name="Other Vendor", company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE,
                                   slug="other-vendor")
    from apps.devices.models import Device, DeviceType, Manufacturer
    device = Device.objects.create(name="Phone X", manufacturer=Manufacturer.objects.create(name="Maker"),
        device_type=DeviceType.objects.create(code="phone", name="Phone"), lifecycle_status="available",
        launch_date=timezone.now().date())
    gone, gone_asset = make(vendor_company, "GONE-1")
    ProductCompatibilityAssertion.objects.create(product=gone, device_reference=device.id, is_compatible=True,
                                                 compatibility_basis="manual_assertion")
    ordered, _ = make(vendor_company, "ORDERED-1")
    kept, kept_asset = make(other, "KEEP-1")
    return {"gone": gone, "gone_asset": gone_asset, "ordered": ordered, "kept": kept, "kept_asset": kept_asset}


def run(*args, ordered=()):
    with mock.patch(f"{COMMAND}.Command._ordered_ids", return_value=set(ordered)), \
         mock.patch("django.core.files.storage.default_storage") as storage:
        storage.exists.return_value = True
        call_command("purge_vendor_products", "--vendor", "vendor inc", *args)
    return storage


def test_dry_run_changes_nothing(setup):
    storage = run(ordered=[setup["ordered"].id])
    assert Product.objects.count() == 3 and MediaAsset.objects.count() == 3
    assert not storage.delete.called
    assert not AuditRecord.objects.filter(event_code="CATALOG_PRODUCT_PURGED").exists()


def test_apply_deletes_the_vendors_products_images_and_files_only(setup):
    storage = run("--apply", ordered=[setup["ordered"].id])
    assert set(Product.objects.values_list("sku", flat=True)) == {"ORDERED-1", "KEEP-1"}  # ordered one skipped
    assert not MediaAsset.objects.filter(pk=setup["gone_asset"].pk).exists()
    assert MediaAsset.objects.filter(pk=setup["kept_asset"].pk).exists()
    assert not ProductCompatibilityAssertion.objects.filter(product_id=setup["gone"].pk).exists()
    removed = {call.args[0] for call in storage.delete.call_args_list}
    assert removed == {setup["gone_asset"].storage_key, setup["gone_asset"].storage_key + ".thumb.webp"}
    audit = AuditRecord.objects.get(event_code="CATALOG_PRODUCT_PURGED")
    assert audit.source_record_id == str(setup["gone"].pk) or str(audit.source_record_id) == str(setup["gone"].pk)


def test_include_ordered_deletes_those_too(setup):
    run("--apply", "--include-ordered", ordered=[setup["ordered"].id])
    assert set(Product.objects.values_list("sku", flat=True)) == {"KEEP-1"}


def test_apply_turns_off_the_vendor_sync_schedule(setup, vendor_company):
    from apps.integration.models import VendorCatalogConnection
    connection = VendorCatalogConnection.objects.create(vendor_company=vendor_company, label="Feed",
        endpoint_url="https://vendor.example.com/feed", schedule_enabled=True)
    run("--apply")
    connection.refresh_from_db()
    assert connection.schedule_enabled is False


def test_unknown_vendor_is_refused(setup):
    from django.core.management.base import CommandError
    with pytest.raises(CommandError):
        call_command("purge_vendor_products", "--vendor", "nobody")
