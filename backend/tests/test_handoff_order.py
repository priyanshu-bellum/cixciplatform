"""Handoffs are listed newest order first (the unpaginated list had no order)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.fulfillment.models import FulfillmentHandoff
from apps.routing.models import Order, RoutedSuborder

pytestmark = pytest.mark.django_db


def handoff(buyer_company, buyer_user, vendor_company, days_ago, created_offset):
    order = Order.objects.create(company_scope_reference=buyer_company.id, buyer_reference=buyer_user.id,
                                 buyer_entity_reference=buyer_user.entity_id, status="placed",
                                 placed_at=timezone.now() - timedelta(days=days_ago))
    sub = RoutedSuborder.objects.create(order=order, vendor_company_reference=vendor_company.id, status="placed", routing_snapshot={})
    return FulfillmentHandoff.objects.create(routed_suborder_reference=sub.id, vendor_company_reference=vendor_company.id,
                                             company_scope_reference=buyer_company.id, status="received",
                                             created_at=timezone.now() + timedelta(minutes=created_offset))


def test_handoffs_newest_order_first(admin_client, buyer_company, buyer_user, vendor_company):
    older = handoff(buyer_company, buyer_user, vendor_company, days_ago=5, created_offset=10)   # created later
    newer = handoff(buyer_company, buyer_user, vendor_company, days_ago=1, created_offset=0)
    data = admin_client.get("/api/v1/fulfillment/handoffs/", {"paginate": "false"}).data
    rows = data.get("results", data) if isinstance(data, dict) else data
    assert [row["id"] for row in rows][:2] == [str(newer.id), str(older.id)]
