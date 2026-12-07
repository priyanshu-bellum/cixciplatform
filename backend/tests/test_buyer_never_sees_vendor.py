"""TASK-052: a buyer user (panel or API key) never sees a vendor's name or vendor price."""
import json
import secrets
from unittest import mock

import pytest
from rest_framework.test import APIClient

from apps.integration.commerce_models import SupplierOrderDispatch
from apps.integration.order_submission import submission
from tests.test_accepted_order_purchase_lines import accepted_order  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db


def refuse(order, vendor_company):
    suborder = order.routed_suborders.get()
    return SupplierOrderDispatch.objects.create(suborder=suborder, vendor_company_id=vendor_company.pk,
        po_number=suborder.routing_snapshot["po_number"], status="failed", mode="test",
        response_summary={"http_status": 422, "provider_error": f"{vendor_company.name.upper()} says: ZIP 20176 is in VA, not VT."})


def order_reads(client, order):
    base = f"/api/v1/routing/orders/{order.pk}/"
    return {path: client.get(base + path).data for path in ("", "lines/", "suborders/")} | {
        "list": client.get("/api/v1/routing/orders/").data}


def test_buyer_reads_carry_no_vendor_name_or_vendor_price(accepted_order, buyer_client, admin_client, vendor_company):  # noqa: F811
    refuse(accepted_order, vendor_company)
    for path, body in order_reads(buyer_client, accepted_order).items():
        text = json.dumps(body, default=str)
        assert vendor_company.name not in text and vendor_company.name.upper() not in text, path
        assert "vendor_name" not in text and "vendor_unit_price" not in text and "vendor_wholesale_price" not in text, path
    order = buyer_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data
    [answer] = order["vendor_submissions"]
    assert answer["message"].startswith("The vendor refused this order") and "the vendor says" in answer["vendor_message"]
    assert order["order_lines"][0]["vendor_id"] == str(vendor_company.pk)  # lines still match shipments by ID

    admin_order = admin_client.get(f"/api/v1/routing/orders/{accepted_order.pk}/").data
    assert admin_order["suborder_shipments"][0]["vendor_name"] == vendor_company.name


def test_buyer_api_key_sees_no_vendor_name(accepted_order, buyer_user, vendor_company):  # noqa: F811
    from apps.integration.models import CompanyAPIKey
    key = CompanyAPIKey.objects.create(company_scope_reference=buyer_user.entity.company_id, label="Storefront",
                                       token=f"cixci_key_{secrets.token_hex(24)}")
    body = APIClient().get(f"/api/v1/routing/orders/{accepted_order.pk}/", HTTP_X_API_KEY=key.token).data
    assert body["id"] == str(accepted_order.pk)
    assert vendor_company.name not in json.dumps(body, default=str)


def test_refusal_webhook_and_notice_carry_no_vendor_name(accepted_order, buyer_user, vendor_company):  # noqa: F811
    from apps.integration.buyer_webhooks import BuyerWebhookDelivery, BuyerWebhookEndpoint, new_secret, seal
    from apps.integration.order_submission import notify_submission_problem
    from apps.notification.models import InAppNotification
    BuyerWebhookEndpoint.objects.create(company=buyer_user.entity.company, url="https://buyer.example.com/hook",
                                        encrypted_secret=seal(new_secret()))
    dispatch = refuse(accepted_order, vendor_company)
    with mock.patch("apps.integration.buyer_webhooks.publish"), mock.patch("apps.notification.broadcast.broadcast_notification"):
        notify_submission_problem(dispatch.pk)
    payload = json.dumps(BuyerWebhookDelivery.objects.get(event_type="order.vendor_rejected").payload)
    note = InAppNotification.objects.get(recipient=buyer_user)
    for text in (payload, note.title + note.body):
        assert vendor_company.name.lower() not in text.lower() and "vendor_name" not in text


def test_admin_view_keeps_the_vendor_name():
    view = submission(SupplierOrderDispatch(status="failed", mode="live", response_summary={"http_status": 400}), "Balaji")
    assert view["vendor_name"] == "Balaji" and "Balaji" not in view["message"]


@pytest.mark.parametrize("url", [
    "/api/v1/fulfillment/buyer-shipments/", "/api/v1/tenant/relationships/", "/api/v1/media/buyer-product-images/",
    "/api/v1/catalog/vendor-category-mappings/", "/api/v1/catalog/vendor-color-mappings/",
    "/api/v1/catalog/export-jobs/list_jobs/",
])
def test_other_buyer_reads_carry_no_vendor_name(accepted_order, buyer_client, buyer_company, vendor_company, url):  # noqa: F811
    from apps.catalog.mapping_api import VendorColorMapping
    from apps.tenant.models import CompanyRelationship
    CompanyRelationship.objects.get_or_create(buyer_company=buyer_company, vendor_company=vendor_company,
                                              defaults={"status": "active"})
    VendorColorMapping.objects.create(vendor_company_reference=vendor_company.pk, vendor_color="Jet", system_color="Black")
    response = buyer_client.get(url)
    assert response.status_code in (200, 403), (url, response.status_code)
    text = json.dumps(response.data, default=str) if response.status_code == 200 else ""
    assert vendor_company.name not in text and "vendor_name" not in text, url


def test_buyer_cannot_probe_vendor_names(accepted_order, buyer_client, vendor_company):  # noqa: F811
    for url in ("/api/v1/media/buyer-product-images/", "/api/v1/catalog/products/"):
        everything = buyer_client.get(url).data
        probed = buyer_client.get(url, {"vendor": vendor_company.name, "vendor_name": "zz-no-such-vendor"}).data
        count = lambda body: body.get("count", len(body.get("results", []))) if isinstance(body, dict) else len(body)  # noqa: E731
        assert count(probed) == count(everything), url
