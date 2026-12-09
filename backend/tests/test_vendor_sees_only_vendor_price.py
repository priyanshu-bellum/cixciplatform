"""TASK-069: a vendor sees only its Vendor Wholesale price on an order (client answer to the
second follow-up question 3, 2026-12-09). The Buyer Wholesale price would show CIXCI's commission."""
import json
import re
from decimal import Decimal

import pytest

from apps.procurement.models import PurchaseOrder
from apps.routing.buyer_view import strip_buyer_price_keys
from tests.test_accepted_order_purchase_lines import accepted_order  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db

# The fixture's product: Vendor Wholesale 5.00, MSRP 20.00, Standard 14% -> Buyer Wholesale 7.80; quantity 2.
BUYER_PRICE, BUYER_TOTAL = "7.8", "15.6"
# The buyer's price or total as a number of its own, not as part of a timestamp (18:50:07.8).
BUYER_AMOUNT = re.compile(r"(?<![\d.:])(7\.8|15\.6)0*(?!\d)")


def order_reads(client, order):
    base = f"/api/v1/routing/orders/{order.pk}/"
    return {path: client.get(base + path) for path in ("", "lines/", "suborders/")} | {
        "list": client.get("/api/v1/routing/orders/")}


def test_vendor_order_reads_carry_no_buyer_price(accepted_order, vendor_client):  # noqa: F811
    for path, response in order_reads(vendor_client, accepted_order).items():
        assert response.status_code == 200, (path, response.status_code)
        text = json.dumps(response.data, default=str)
        assert "LINE-SKU-1" in text, path
        assert "unit_price_snapshot\"" not in text.replace("vendor_unit_price_snapshot\"", ""), path
        assert "buyer_wholesale_price" not in text, path
        assert not BUYER_AMOUNT.search(text), path


def test_vendor_gets_its_own_price_and_a_total_at_that_price(accepted_order, vendor_client):  # noqa: F811
    [line] = vendor_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/lines/").data
    assert line["vendor_wholesale_price"] == 5.0 and line["line_total"] == "10.0000" and line["msrp_snapshot"] == 20.0
    [line] = vendor_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data["order_lines"]
    assert Decimal(line["vendor_unit_price_snapshot"]) == Decimal("5") and line["line_total"] == "10.0000"
    [suborder] = vendor_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/suborders/").data
    assert suborder["routing_snapshot"]["order_lines"][0]["line_total"] == "10.0000"


def test_buyer_and_admin_still_get_the_buyer_price(accepted_order, buyer_client, admin_client):  # noqa: F811
    for client in (buyer_client, admin_client):
        [line] = client.get(f"/api/v1/routing/orders/{accepted_order.pk}/lines/").data
        assert line["buyer_wholesale_price"] == 7.8 and line["line_total"] == 15.6
        [line] = client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data["order_lines"]
        assert Decimal(line["unit_price_snapshot"]) == Decimal("7.8")


def test_vendor_purchase_order_reads_carry_no_buyer_total(accepted_order, vendor_client, vendor_user, buyer_client, cap_factory):  # noqa: F811
    for code in ("procurement.po.list", "procurement.po.read"):
        cap = cap_factory(code)
        vendor_user.capabilities.add(cap)
        vendor_user.company.capabilities.add(cap)
    po = PurchaseOrder.objects.get()
    for url in ("/api/v1/procurement/purchase-orders/", f"/api/v1/procurement/purchase-orders/{po.pk}/",
                f"/api/v1/procurement/purchase-orders/{po.pk}/lines/"):
        response = vendor_client.get(url)
        assert response.status_code == 200, (url, response.status_code)
        text = json.dumps(response.data, default=str)
        assert str(po.pk) in text or "product_reference" in text, url
        assert "total_amount" not in text and "unit_price_snapshot" not in text and "line_total" not in text, url
        assert not BUYER_AMOUNT.search(text), url
    assert Decimal(buyer_client.get(f"/api/v1/procurement/purchase-orders/{po.pk}/").data["total_amount"]) == Decimal("15.6")


def test_a_line_without_a_vendor_price_keeps_no_total():
    [line] = strip_buyer_price_keys([{"sku": "A", "quantity": 2, "unit_price_snapshot": "7.8000", "line_total": "15.6000"}])
    assert line == {"sku": "A", "quantity": 2}
