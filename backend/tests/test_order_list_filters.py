"""TASK-050: the order list can be searched and filtered by status, placed date, vendor
answer, vendor and buyer, each within the caller's own order scope."""
from datetime import datetime, timezone as dt_timezone

import pytest
from rest_framework.test import APIClient

from apps.integration.commerce_models import SupplierOrderDispatch
from apps.routing.models import Order, ShippingCorrection
from tests.test_accepted_order_purchase_lines import accepted_order  # noqa: F401 (fixture)
from tests.test_outbound_webhook import _make_company, _make_entity, _make_user

pytestmark = pytest.mark.django_db
URL = "/api/v1/routing/orders/"


def ids(client, **params):
    response = client.get(URL, {"paginate": "false", **params})
    assert response.status_code == 200, response.data
    rows = response.data.get("results", response.data) if isinstance(response.data, dict) else response.data
    return [row["id"] for row in rows]


def refuse(order, http_status):
    suborder = order.routed_suborders.get()
    SupplierOrderDispatch.objects.create(suborder=suborder, vendor_company_id=suborder.vendor_company_reference,
        po_number=suborder.routing_snapshot["po_number"], status="failed", mode="test",
        response_summary={"http_status": http_status})


def test_search_finds_order_number_po_and_customer(accepted_order, buyer_client):  # noqa: F811
    me = [str(accepted_order.pk)]
    po = accepted_order.routed_suborders.get().routing_snapshot["po_number"]
    for text in ("LINES-1", "lines", "lovelace", "Ada Lovelace", po[-8:], str(accepted_order.pk), accepted_order.order_id):
        assert ids(buyer_client, search=text) == me, text
    assert ids(buyer_client, search="Ada Byron") == []


def test_search_uses_the_corrected_customer(accepted_order, buyer_client):  # noqa: F811
    suborder = accepted_order.routed_suborders.get()
    ShippingCorrection.objects.create(order=accepted_order, suborder=suborder, source="admin",
        customer_shipping={"first_name": "Richard", "last_name": "Houston", "address1": "585 Kalmia Sq",
                           "city": "Leesburg", "state": "VA", "zip_code": "20176"})
    assert ids(buyer_client, search="houston") == [str(accepted_order.pk)]


def test_status_and_placed_date_filters(accepted_order, buyer_client):  # noqa: F811
    Order.objects.filter(pk=accepted_order.pk).update(placed_at=datetime(2026, 11, 10, 12, tzinfo=dt_timezone.utc))
    me = [str(accepted_order.pk)]
    status = Order.objects.get(pk=accepted_order.pk).status
    assert ids(buyer_client, status=f"cancelled,{status}") == me
    assert ids(buyer_client, status="cancelled") == []
    assert ids(buyer_client, placed_from="2026-11-10", placed_to="2026-11-10") == me
    assert ids(buyer_client, placed_from="2026-11-10T11:00:00Z", placed_to="2026-11-10T13:00:00Z") == me
    assert ids(buyer_client, placed_from="2026-11-11") == []
    assert ids(buyer_client, placed_to="2026-11-09") == []
    for params in ({"status": "bogus"}, {"placed_from": "10/11/2026"},
                   {"placed_from": "2026-11-12", "placed_to": "2026-11-10"}, {"attention": "maybe"}):
        assert buyer_client.get(URL, params).status_code == 400, params


def test_attention_filter_matches_the_vendor_answer(accepted_order, buyer_client):  # noqa: F811
    me = [str(accepted_order.pk)]
    assert ids(buyer_client, attention="any") == []
    refuse(accepted_order, 422)
    assert ids(buyer_client, attention="vendor_refused") == me
    assert ids(buyer_client, attention="any") == me
    assert ids(buyer_client, attention="vendor_issue") == []
    SupplierOrderDispatch.objects.update(response_summary={"http_status": 401})
    assert ids(buyer_client, attention="vendor_issue") == me
    assert ids(buyer_client, attention="vendor_refused") == []


def test_vendor_and_buyer_filters_stay_inside_the_caller_scope(accepted_order, buyer_client, admin_client,  # noqa: F811
                                                               vendor_client, vendor_company, buyer_company):
    me = [str(accepted_order.pk)]
    # Buyers never see vendor names, so they have no vendor filter (TASK-052).
    assert buyer_client.get(URL, {"vendor_company": str(vendor_company.pk)}).status_code == 400
    assert ids(admin_client, buyer_company=str(buyer_company.pk), vendor_company=str(vendor_company.pk)) == me
    other_buyer = _make_company("Other Buyer", "buyer")
    assert ids(admin_client, buyer_company=str(other_buyer.pk)) == []
    assert buyer_client.get(URL, {"buyer_company": str(other_buyer.pk)}).status_code == 400
    assert admin_client.get(URL, {"vendor_company": "not-an-id"}).status_code == 400

    assert ids(vendor_client, search="lovelace") == me
    for params in ({"attention": "any"}, {"vendor_company": str(vendor_company.pk)}, {"buyer_company": str(buyer_company.pk)}):
        assert vendor_client.get(URL, params).status_code == 400, params

    stranger = APIClient()
    stranger.force_authenticate(user=_make_user(_make_entity(other_buyer), "other@buyer.test"))
    assert ids(stranger, search="lovelace") == []


def test_filter_options_list_only_what_the_caller_sees(accepted_order, buyer_client, admin_client, vendor_client,  # noqa: F811
                                                       vendor_company, buyer_company):
    url = URL + "filter-options/"
    buyer = buyer_client.get(url).data
    assert (buyer["vendors"], buyer["buyers"], buyer["attention"]) == ([], [], True)
    assert "shipped" in [row["value"] for row in buyer["statuses"]]
    admin = admin_client.get(url).data
    assert [row["id"] for row in admin["buyers"]] == [str(buyer_company.pk)]
    assert [row["id"] for row in admin["vendors"]] == [str(vendor_company.pk)]
    vendor = vendor_client.get(url).data
    assert (vendor["vendors"], vendor["buyers"], vendor["attention"]) == ([], [], False)


def test_buyer_api_docs_list_the_filters(client):
    schema = client.get("/api/v1/buyer-schema/").json()
    names = {param["name"] for param in schema["paths"]["/api/v1/routing/orders/"]["get"]["parameters"]}
    assert {"search", "status", "placed_from", "placed_to", "attention"} <= names
    assert "vendor_company" not in names
    assert "get" in schema["paths"]["/api/v1/routing/orders/filter-options/"]
