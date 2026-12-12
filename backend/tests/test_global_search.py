"""TASK-082: global search returns only what each role's own pages show, best match first."""
import json
import uuid
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.catalog.models import Product, ProductStatus
from apps.fulfillment.models import FulfillmentHandoff
from apps.routing.models import Order
from apps.tenant.models import Company, CompanyStatus, CompanyType
from tests.test_accepted_order_purchase_lines import accepted_order  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db
URL = "/api/v1/search/"


def groups(client, q, **params):
    response = client.get(URL, {"q": q, **params})
    assert response.status_code == 200, response.data
    return {group["type"]: group for group in response.data["groups"]}


def product(vendor, sku, name, upc=""):
    return Product.objects.create(sku=sku, name=name, upc=upc, brand="Acme", status=ProductStatus.ACTIVE,
        vendor_wholesale_price_amount=Decimal("5"), msrp=Decimal("20"), vendor_company_reference=vendor.id,
        company_scope_reference=vendor.id, launch_date=timezone.now().date())


def test_short_or_empty_query_returns_nothing(admin_client):
    assert admin_client.get(URL, {"q": "a"}).data["groups"] == []
    assert admin_client.get(URL, {"q": "   "}).data["groups"] == []
    assert admin_client.get(URL, {"q": "abc", "type": "nope"}).status_code == 400


def test_exact_sku_ranks_first_and_admin_sees_the_vendor(admin_client, vendor_company):
    product(vendor_company, "CASE-100-XL", "Big Case for CASE-100")
    product(vendor_company, "CASE-100", "Case")
    items = groups(admin_client, "case-100")["products"]["items"]
    assert items[0]["title"] == "Case"                      # exact SKU before prefix matches
    assert vendor_company.name in items[0]["subtitle"]
    upc = product(vendor_company, "UPC-1", "Upc Case", upc="888488002156")
    assert groups(admin_client, "888488002156")["products"]["items"][0]["id"] == str(upc.id)


def test_every_word_must_match(admin_client, vendor_company):
    product(vendor_company, "W-1", "Clear Case iPhone 17")
    product(vendor_company, "W-2", "Clear Case Galaxy")
    titles = [i["title"] for i in groups(admin_client, "clear 17")["products"]["items"]]
    assert titles == ["Clear Case iPhone 17"]


def test_vendor_sees_only_its_own_products(vendor_client, vendor_user, vendor_company):
    other = Company.objects.create(name="Rival Co", company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE,
                                   slug="rival-co")
    product(vendor_company, "MINE-1", "Shared Word Case")
    product(other, "THEIRS-1", "Shared Word Case Rival")
    found = groups(vendor_client, "shared word")
    assert [i["title"] for i in found["products"]["items"]] == ["Shared Word Case"]
    assert "companies" not in groups(vendor_client, "rival")


def test_buyer_finds_its_own_order_but_never_another_buyers(accepted_order, buyer_client, admin_client):  # noqa: F811
    Order.objects.create(company_scope_reference=uuid.uuid4(), buyer_reference=uuid.uuid4(),
                         buyer_entity_reference=uuid.uuid4(), order_id="LINES-OTHER-9")
    own = groups(buyer_client, "LINES")["orders"]["items"]
    assert [i["id"] for i in own] == [str(accepted_order.id)]
    assert {i["title"] for i in groups(admin_client, "LINES")["orders"]["items"]} >= {"LINES-OTHER-9"}


def test_shipments_link_to_their_order_and_hide_the_vendor_number_from_buyers(
        accepted_order, buyer_client, vendor_client, vendor_company, buyer_company):  # noqa: F811
    suborder = accepted_order.routed_suborders.get()
    FulfillmentHandoff.objects.update_or_create(routed_suborder_reference=suborder.pk, defaults=dict(
        vendor_company_reference=vendor_company.id, company_scope_reference=buyer_company.id,
        tracking_number="1Z999AA10123456784", shipping_carrier="UPS", vendor_order_number="VND-SECRET-1",
        status="shipped"))
    [hit] = groups(buyer_client, "1Z999AA1")["shipments"]["items"]
    assert hit["order_id"] == str(accepted_order.id) and hit["title"] == "1Z999AA10123456784"
    assert "shipments" not in groups(buyer_client, "VND-SECRET")
    assert "VND-SECRET" not in json.dumps(groups(buyer_client, "1Z999AA1"))
    assert groups(vendor_client, "VND-SECRET")["shipments"]["items"][0]["order_id"] == str(accepted_order.id)


def test_buyer_results_never_name_a_vendor(accepted_order, buyer_client, vendor_company):  # noqa: F811
    text = json.dumps([groups(buyer_client, q) for q in ("LINE", "Line Case", "LINES")])
    assert vendor_company.name not in text


def test_companies_and_all_users_are_admin_only(admin_client, buyer_client, buyer_company, buyer_user):
    assert groups(admin_client, buyer_company.name[:4])["companies"]["items"]
    assert "companies" not in groups(buyer_client, buyer_company.name[:4])
    assert groups(buyer_client, buyer_user.email[:5])["users"]["items"][0]["email"] == buyer_user.email


def test_type_and_limit_narrow_the_answer(admin_client, vendor_company):
    for n in range(8):
        product(vendor_company, f"LIM-{n}", f"Limit Case {n}")
    found = groups(admin_client, "limit case", type="products", limit=7)
    assert list(found) == ["products"] and len(found["products"]["items"]) == 7 and found["products"]["count"] == 8


def test_a_group_with_a_better_match_comes_first(accepted_order, admin_client, vendor_company):  # noqa: F811
    Order.objects.filter(pk=accepted_order.pk).update(order_id="7731-telco")
    product(vendor_company, "P-UPC", "Upc Case", upc="81007731000")
    assert list(groups(admin_client, "7731"))[:2] == ["orders", "products"]   # order starts with it, UPC only contains it
