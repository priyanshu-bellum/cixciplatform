"""TASK-063: the Standard Buyer Commission rate is a CIXCI admin setting with history.
Vendors and buyers can neither see nor change it; orders already placed keep their price."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.audit.models import AuditRecord
from apps.catalog.models import Product, ProductStatus
from apps.pricing.models import StandardCommissionRate
from apps.pricing.services import (
    buyer_wholesale_price, create_effective_price_snapshot, reset_standard_rate_cache, standard_buyer_commission_percentage,
)

pytestmark = pytest.mark.django_db
URL = "/api/v1/pricing/standard-commission-rates/"


@pytest.fixture
def product(vendor_company):
    return Product.objects.create(sku="RATE-1", name="Rate Case", upc="810000000301", color="Black",
        vendor_wholesale_price_amount=Decimal("25.00"), msrp=Decimal("50.00"), selling_status="for_sale",
        vendor_company_reference=vendor_company.id, company_scope_reference=vendor_company.id, status=ProductStatus.ACTIVE,
        launch_date=timezone.now().date())


def test_without_a_saved_rate_the_approved_14_percent_applies(admin_client):
    assert standard_buyer_commission_percentage() == Decimal("14.00")
    response = admin_client.get(URL)
    assert response.status_code == 200
    assert (response.data["current_percentage"], response.data["default_percentage"], response.data["history"]) == ("14.00", "14.00", [])


def test_admin_sets_a_new_rate_and_prices_follow_it(admin_client, admin_user, product, buyer_company):
    saved = admin_client.post(URL, {"percentage": "12.50", "note": "Board decision"}, format="json")
    assert saved.status_code == 201, saved.data
    assert standard_buyer_commission_percentage() == Decimal("12.50")
    assert buyer_wholesale_price(Decimal("25.00"), Decimal("50.00"), buyer_company) == Decimal("31.2500")
    assert product.buyer_wholesale_price == Decimal("31.2500")
    assert create_effective_price_snapshot(product, buyer_company, "buyer_storefront").buyer_commission_percentage == Decimal("12.50")

    listed = admin_client.get(URL).data
    assert listed["current_percentage"] == "12.50" and [row["percentage"] for row in listed["history"]] == ["12.50"]
    assert listed["history"][0]["note"] == "Board decision" and listed["history"][0]["created_by"] == str(admin_user.id)
    record = AuditRecord.objects.get(event_code="pricing.standard_commission_rate.set")
    assert record.actor_reference == admin_user.id and "12.50%" in record.event_description and "before: 14.00%" in record.event_description


def test_no_commission_and_custom_buyers_are_not_touched_by_the_standard_rate(admin_client, buyer_company):
    assert admin_client.post(URL, {"percentage": "20.00"}, format="json").status_code == 201
    type(buyer_company).objects.filter(pk=buyer_company.pk).update(buyer_pricing_mode="no_commission")
    buyer_company.refresh_from_db()
    assert buyer_wholesale_price(Decimal("25.00"), Decimal("50.00"), buyer_company) == Decimal("25.00")
    type(buyer_company).objects.filter(pk=buyer_company.pk).update(buyer_pricing_mode="custom", commission_percentage=Decimal("10.00"))
    buyer_company.refresh_from_db()
    assert buyer_wholesale_price(Decimal("25.00"), Decimal("50.00"), buyer_company) == Decimal("30.0000")


def test_a_future_rate_waits_for_its_start_time_and_history_is_kept(admin_client, admin_user):
    assert admin_client.post(URL, {"percentage": "13.00"}, format="json").status_code == 201
    later = timezone.now() + timedelta(days=30)
    assert admin_client.post(URL, {"percentage": "15.00", "effective_from": later.isoformat()}, format="json").status_code == 201
    assert standard_buyer_commission_percentage() == Decimal("13.00")
    listed = admin_client.get(URL).data
    assert listed["current_percentage"] == "13.00" and [row["percentage"] for row in listed["history"]] == ["15.00", "13.00"]
    # When its time comes, the later rate is the one in force.
    StandardCommissionRate.objects.filter(percentage=Decimal("15.00")).update(effective_from=timezone.now())
    reset_standard_rate_cache()
    assert standard_buyer_commission_percentage() == Decimal("15.00")


def test_invalid_rates_and_past_start_times_are_refused(admin_client):
    for body in ({"percentage": "100"}, {"percentage": "-1"}, {"percentage": "abc"}, {},
                 {"percentage": "12.00", "effective_from": (timezone.now() - timedelta(days=1)).isoformat()}):
        assert admin_client.post(URL, body, format="json").status_code == 400, body
    assert not StandardCommissionRate.objects.exists() and standard_buyer_commission_percentage() == Decimal("14.00")


def test_a_saved_rate_cannot_be_edited_or_deleted(admin_client):
    created = admin_client.post(URL, {"percentage": "12.00"}, format="json")
    assert admin_client.patch(f"{URL}{created.data['id']}/", {"percentage": "1.00"}, format="json").status_code in (404, 405)
    assert admin_client.delete(f"{URL}{created.data['id']}/").status_code in (404, 405)
    with pytest.raises(ValueError):
        StandardCommissionRate.objects.get().save()


def test_vendors_and_buyers_can_neither_see_nor_change_the_rate(vendor_client, buyer_client):
    for client in (vendor_client, buyer_client):
        assert client.get(URL).status_code == 403
        assert client.post(URL, {"percentage": "1.00"}, format="json").status_code == 403
    assert not StandardCommissionRate.objects.exists()


def test_an_order_placed_before_a_rate_change_keeps_its_price(settings, admin_client, buyer_client, buyer_user, buyer_company, vendor_company):
    from tests.test_accepted_order_purchase_lines import exported_product, place
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    item = exported_product(buyer_user, buyer_company, vendor_company, "RATE-KEEP", "810000000302")  # $5.00 / MSRP $20.00
    order = place(buyer_client, "RATE-KEEP-1", [{"sku": item.sku, "quantity": 1}])
    assert admin_client.post(URL, {"percentage": "20.00"}, format="json").status_code == 201
    line = order.routed_suborders.get().accepted_lines.get()
    assert line.unit_price_snapshot == Decimal("7.80")                      # 5.00 + 14% of 20.00, unchanged
    assert item.price_for_buyer(buyer_company) == Decimal("9.0000")          # the catalog now shows 5.00 + 20% of 20.00
