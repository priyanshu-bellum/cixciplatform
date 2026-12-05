"""Orders accepted through POST /routing/orders/ keep one purchase order per supplier
with its own id. Screens and jobs that looked up lines by the order id found none:
the order screen showed "No line items found", vendor shipping CSVs were rejected and
manual vendor exports skipped the suborder."""
import decimal
import io
from unittest import mock
from datetime import timedelta

import pytest
from django.db import transaction
from django.utils import timezone

from apps.catalog.models import Product, ProductStatus
from apps.catalog.offer_services import freeze_export_selection
from apps.fulfillment.models import FulfillmentHandoff
from apps.routing.acceptance import order_purchase_lines, suborder_purchase_lines
from apps.routing.models import Order
from tests.assortment import buyer_assortment_for

pytestmark = pytest.mark.django_db


def exported_product(buyer_user, buyer_company, vendor, sku, upc):
    product = Product.objects.create(sku=sku, name="Line Case", upc=upc, color="Black",
        vendor_wholesale_price_amount=decimal.Decimal("5.00"), msrp=decimal.Decimal("20.00"), selling_status="for_sale",
        vendor_company_reference=vendor.id, company_scope_reference=vendor.id, status=ProductStatus.ACTIVE,
        launch_date=timezone.now().date())
    buyer_assortment_for(buyer_user)(product)
    with transaction.atomic():
        selection = freeze_export_selection(product=product, company=buyer_company, entity=buyer_user.entity, actor=buyer_user)
    type(selection).objects.filter(pk=selection.pk).update(exported_at=timezone.now() - timedelta(days=5))
    return product


def place(buyer_client, number, lines):
    response = buyer_client.post("/api/v1/routing/orders/", {
        "first_name": "Ada", "last_name": "Lovelace", "address1": "1 Main Street", "city": "Austin", "state": "TX",
        "zip_code": "78701", "buyer_order_number": number, "order_date_time": (timezone.now() - timedelta(days=3)).isoformat(),
        "order_lines": lines}, format="json")
    assert response.status_code == 201, response.content
    return Order.objects.get(pk=response.data["id"])


@pytest.fixture
def accepted_order(settings, buyer_client, buyer_user, buyer_company, vendor_company):
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    product = exported_product(buyer_user, buyer_company, vendor_company, "LINE-SKU-1", "810000000002")
    return place(buyer_client, "LINES-1", [{"sku": product.sku, "quantity": 2}])


def test_order_screen_lists_the_accepted_lines(accepted_order, buyer_client, admin_client):
    for client in (buyer_client, admin_client):
        lines = client.get(f"/api/v1/routing/orders/{accepted_order.pk}/lines/").data
        assert [(line["sku"], line["product_name"], line["quantity"]) for line in lines] == [("LINE-SKU-1", "Line Case", 2)]


def test_suborder_and_order_lines_resolve_through_the_po_number(accepted_order):
    suborder = accepted_order.routed_suborders.get()
    assert [line.quantity for line in suborder_purchase_lines(suborder)] == [2]
    assert [line.quantity for line in order_purchase_lines(accepted_order)] == [2]


@pytest.mark.parametrize("url", ["/api/v1/routing/orders/import-shipping/", "/api/v1/fulfillment/handoffs/import-shipping/"])
def test_vendor_shipping_csv_matches_the_accepted_line(accepted_order, admin_client, url):
    suborder = accepted_order.routed_suborders.get()
    shipped = (timezone.now() - timedelta(days=1)).date().strftime("%m/%d/%Y")
    csv = ("Buyer,First Name,Last Name,Address 1,Address 2,City,State,Zip Code,Suborder,SKU,UPC,Quantity,"
           "Vendor Confirmation Number,Shipping Carrier,Shipping Tracking Number,Shipped Date,Delivered Date\n"
           f"Buyer Corp,Ada,Lovelace,1 Main Street,,Austin,TX,78701,{suborder.pk},LINE-SKU-1,810000000002,2,"
           f"VND-1,FedEx,TRK-1,{shipped},\n")
    file = io.BytesIO(csv.encode()); file.name = "shipping.csv"
    response = admin_client.post(url, {"file": file, "confirm": "true"}, format="multipart")
    assert response.status_code == 200, response.data
    assert "SKU/UPC mismatch" not in str(response.data)
    assert FulfillmentHandoff.objects.get(routed_suborder_reference=suborder.pk).status in ("shipped", "partially_shipped")


def test_vendor_order_export_carries_the_real_customer_and_line(accepted_order, vendor_company):
    """The manual/scheduled vendor CSV read the earlier shipping keys only: API orders were
    refused as missing a customer name, or would have been written with placeholder values."""
    from apps.routing.models import RoutedSuborder, VendorOrderExportLog
    from apps.routing.tasks import trigger_vendor_export
    suborder = accepted_order.routed_suborders.get()
    trigger_vendor_export(vendor_company, suborders_qs=RoutedSuborder.objects.filter(pk=suborder.pk))
    log = VendorOrderExportLog.objects.get(vendor_company_reference=vendor_company.id)
    assert log.suborder_count == 1
    assert "Ada,Lovelace,1 Main Street,,Austin,TX,78701" in log.csv_backup and "LINE-SKU-1" in log.csv_backup
    assert "John" not in log.csv_backup and "123 Main St" not in log.csv_backup



def test_vendor_sees_only_its_own_suborder_of_a_two_vendor_order(settings, buyer_client, buyer_user, buyer_company,
        vendor_company, vendor_client):
    from apps.tenant.models import Company, CompanyType, CompanyStatus
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    other = Company.objects.create(name="Other Vendor", company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE, slug="other-vendor")
    mine = exported_product(buyer_user, buyer_company, vendor_company, "MINE-1", "810000000010")
    theirs = exported_product(buyer_user, buyer_company, other, "THEIRS-1", "810000000011")
    order = place(buyer_client, "TWO-VENDORS", [{"sku": mine.sku, "quantity": 1}, {"sku": theirs.sku, "quantity": 1}])
    assert order.routed_suborders.count() == 2
    subs = vendor_client.get(f"/api/v1/routing/orders/{order.pk}/suborders/").data
    assert [row["vendor_company_reference"] for row in subs] == [vendor_company.id] or         [str(row["vendor_company_reference"]) for row in subs] == [str(vendor_company.id)]
    assert "THEIRS-1" not in str(subs)
    detail = vendor_client.get(f"/api/v1/routing/orders/{order.pk}/").data
    assert [row["vendor_name"] for row in detail["suborder_shipments"]] == [vendor_company.name]
    assert [line["sku"] for line in detail["order_lines"]] == ["MINE-1"]
    assert [line["sku"] for line in vendor_client.get(f"/api/v1/routing/orders/{order.pk}/lines/").data] == ["MINE-1"]
    # Manual export cannot reach another vendor's suborder.
    theirs_sub = order.routed_suborders.get(vendor_company_reference=other.id)
    response = vendor_client.post("/api/v1/routing/orders/manual-export/", {"suborder_ids": [str(theirs_sub.pk)]}, format="json")
    assert response.status_code in (400, 403) and "THEIRS-1" not in str(response.data)


def test_accepted_order_address_change_is_refused_not_a_server_error(accepted_order, admin_client):
    response = admin_client.patch(f"/api/v1/routing/orders/{accepted_order.pk}/update-shipping/", {"address_1": "2 Other St"}, format="json")
    assert response.status_code == 400 and "fixed at acceptance" in str(response.data)


def test_return_defaults_to_the_vendor_price_of_the_accepted_line(accepted_order, admin_client):
    suborder = accepted_order.routed_suborders.get()
    line = suborder.accepted_lines.get()
    response = admin_client.post("/api/v1/fulfillment/return-requests/", {"suborder_reference": str(suborder.pk), "sku": "LINE-SKU-1", "upc": "810000000002",
        "reason": "Defective", "return_quantity": 1}, format="json")
    assert response.status_code == 201, response.data
    assert decimal.Decimal(str(response.data["vendor_wholesale_price"])) == line.vendor_unit_price_snapshot


def test_retry_rereads_the_vendor_setup(accepted_order, admin_client):
    from apps.integration.commerce_models import SupplierOrderDispatch
    from apps.integration.order_dispatch import request_supplier_dispatch
    suborder = accepted_order.routed_suborders.get()
    dispatch = request_supplier_dispatch(suborder.pk)
    assert (dispatch.status, dispatch.last_error_code) == ("configuration_required", "SUPPLIER_ORDER_SETUP_REQUIRED")
    response = admin_client.post(f"/api/v1/integration/operations/dispatches/{dispatch.pk}/retry/")
    assert response.status_code == 200, response.data
    # Still no commerce profile: it says so instead of reporting "retrying" and failing in the worker.
    assert response.data["status"] == "configuration_required"
    assert SupplierOrderDispatch.objects.get(pk=dispatch.pk).status == "configuration_required"


def test_scheduled_vendor_export_runs_within_the_window_once(accepted_order, vendor_company):
    """Beat runs every 15 minutes from its own start, so 08:00 is rarely hit to the minute."""
    import json
    from django.core.cache import cache
    from apps.routing.models import VendorOrderExportLog
    from apps.routing.tasks import run_manual_vendor_exports
    cache.clear()
    vendor_company.external_id = json.dumps({"integration_mode": "manual", "daily_email_time": "08:00"})
    vendor_company.save()
    run_manual_vendor_exports(current_time="07:50")
    assert not VendorOrderExportLog.objects.filter(vendor_company_reference=vendor_company.id).exists()
    run_manual_vendor_exports(current_time="08:07")
    assert VendorOrderExportLog.objects.filter(vendor_company_reference=vendor_company.id).count() == 1
    run_manual_vendor_exports(current_time="08:12")
    assert VendorOrderExportLog.objects.filter(vendor_company_reference=vendor_company.id).count() == 1


def test_balaji_drop_ship_payload_uses_state_codes_and_documented_fields(settings, buyer_client, buyer_user, buyer_company,
        vendor_company, admin_user):
    """Balaji refused a dry run (400) for "state": "Texas" plus country and an empty line2."""
    from copy import deepcopy
    from apps.integration.commerce_config import BALAJI_COMMERCE_CONFIG
    from apps.integration.commerce_models import VendorCommerceProfile
    from apps.integration.order_dispatch import preview_dispatch, request_supplier_dispatch
    from tests.test_outbound_webhook import _make_connection
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    product = exported_product(buyer_user, buyer_company, vendor_company, "SPK-SCZ6-BLK", "810000000020")
    response = buyer_client.post("/api/v1/routing/orders/", {
        "first_name": "Ada", "last_name": "Lovelace", "address1": "1 Main Street", "address2": "", "city": "Houston",
        "state": "Texas", "zip_code": "77381", "buyer_order_number": "TX-1",
        "order_date_time": (timezone.now() - timedelta(days=3)).isoformat(), "order_lines": [{"sku": product.sku, "quantity": 2}]}, format="json")
    assert response.status_code == 201, response.content
    suborder = Order.objects.get(pk=response.data["id"]).routed_suborders.get()
    config = deepcopy(BALAJI_COMMERCE_CONFIG)
    config["ship_to"] = {"mode": "address", "address_id": None, "store_id": ""}
    VendorCommerceProfile.objects.create(connection=_make_connection(vendor_company, endpoint="https://shop.balajibrands.com/api/v1/catalog"),
        vendor_company=vendor_company, adapter="balaji", mode="test", order_enabled=True, config=config, updated_by=admin_user)
    with mock.patch("apps.integration.order_dispatch.publish_dispatch"):
        dispatch = request_supplier_dispatch(suborder.pk)
    address = preview_dispatch(dispatch)["ship_to"]["address"]
    assert address == {"name": "Ada Lovelace", "line1": "1 Main Street", "city": "Houston", "state": "TX", "postal_code": "77381"}
