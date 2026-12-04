"""Orders accepted through POST /routing/orders/ keep one purchase order per supplier
with its own id. Screens and jobs that looked up lines by the order id found none:
the order screen showed "No line items found", vendor shipping CSVs were rejected and
manual vendor exports skipped the suborder."""
import decimal
import io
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


@pytest.fixture
def accepted_order(settings, buyer_client, buyer_user, buyer_company, vendor_company):
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    product = Product.objects.create(sku="LINE-SKU-1", name="Line Case", upc="810000000002", color="Black",
        vendor_wholesale_price_amount=decimal.Decimal("5.00"), msrp=decimal.Decimal("20.00"), selling_status="for_sale",
        vendor_company_reference=vendor_company.id, company_scope_reference=vendor_company.id, status=ProductStatus.ACTIVE,
        launch_date=timezone.now().date())
    buyer_assortment_for(buyer_user)(product)
    with transaction.atomic():
        selection = freeze_export_selection(product=product, company=buyer_company, entity=buyer_user.entity, actor=buyer_user)
    type(selection).objects.filter(pk=selection.pk).update(exported_at=timezone.now() - timedelta(days=5))
    response = buyer_client.post("/api/v1/routing/orders/", {
        "first_name": "Ada", "last_name": "Lovelace", "address1": "1 Main Street", "city": "Austin", "state": "TX",
        "zip_code": "78701", "buyer_order_number": "LINES-1", "order_date_time": (timezone.now() - timedelta(days=3)).isoformat(), "order_lines": [{"sku": product.sku, "quantity": 2}]}, format="json")
    assert response.status_code == 201, response.content
    return Order.objects.get(pk=response.data["id"])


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
