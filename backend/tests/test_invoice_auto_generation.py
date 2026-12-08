"""Buyer invoices and vendor statements are generated from delivered order lines
(TASK-060): only delivered shipments, at the order's own price snapshots, never twice."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.audit.models import AuditRecord
from apps.fulfillment.models import FulfillmentHandoff
from apps.fulfillment.tracking import apply_progress
from apps.invoicing.models import Invoice, InvoiceExceptionRecord, InvoiceLine, InvoiceRun
from apps.routing.models import Order, RoutedSuborder
from apps.tenant.models import Company, CompanyStatus, CompanyType
from tests.test_accepted_order_purchase_lines import exported_product, place

pytestmark = pytest.mark.django_db

CREATE = "/api/v1/invoicing/invoices/create-from-orders/"
PREVIEW = "/api/v1/invoicing/invoices/preview-from-orders/"
TODAY = timezone.localdate()


def deliver(suborder, on=None):
    handoff = FulfillmentHandoff.objects.get(routed_suborder_reference=suborder.pk)
    assert apply_progress(handoff.pk, source="manual_csv", phase="delivered", delivered_on=on or TODAY)
    handoff.refresh_from_db()
    return handoff


def generate(client, company, invoice_type="buyer_invoice", start=None, end=None, **extra):
    return client.post(CREATE, {"invoice_type": invoice_type, "counterparty_reference": str(company.id),
        "period_start": (start or TODAY).isoformat(), "period_end": (end or TODAY).isoformat(), **extra}, format="json")


def grant(user, cap_factory, *codes):
    for code in codes:
        user.capabilities.add(cap_factory(code))
        user.company.capabilities.add(cap_factory(code))


@pytest.fixture
def order(settings, buyer_client, buyer_user, buyer_company, vendor_company):
    """One accepted order: 2 x LINE-SKU-1, Vendor Wholesale $5.00, MSRP $20.00, Buyer Wholesale $7.80."""
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    product = exported_product(buyer_user, buyer_company, vendor_company, "LINE-SKU-1", "810000000002")
    return place(buyer_client, "LINES-1", [{"sku": product.sku, "quantity": 2}])


@pytest.fixture
def second_vendor(db):
    return Company.objects.create(name="Second Vendor", company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE, slug="second-vendor")


@pytest.fixture
def two_vendor_order(settings, buyer_client, buyer_user, buyer_company, vendor_company, second_vendor):
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    mine = exported_product(buyer_user, buyer_company, vendor_company, "MINE-1", "810000000010")
    theirs = exported_product(buyer_user, buyer_company, second_vendor, "THEIRS-1", "810000000011")
    return place(buyer_client, "TWO-VENDORS", [{"sku": mine.sku, "quantity": 1}, {"sku": theirs.sku, "quantity": 3}])


def test_an_order_that_is_not_delivered_is_not_billed(order, buyer_company, admin_client):
    response = generate(admin_client, buyer_company)
    assert response.status_code == 400 and "No delivered" in response.data["error"]
    assert not Invoice.objects.exists() and not InvoiceRun.objects.exists()
    preview = admin_client.get(PREVIEW, {"buyer_id": str(buyer_company.id), "period_start": TODAY.isoformat(), "period_end": TODAY.isoformat()})
    assert preview.status_code == 200 and (preview.data["orders_count"], preview.data["estimated_total"]) == (0, 0.0)


def test_delivered_order_is_billed_at_buyer_wholesale_with_its_evidence(order, buyer_company, admin_client, admin_user):
    suborder = order.routed_suborders.get()
    accepted = suborder.accepted_lines.get()
    handoff = deliver(suborder)

    preview = admin_client.get(PREVIEW, {"buyer_id": str(buyer_company.id), "period_start": TODAY.isoformat(), "period_end": TODAY.isoformat()})
    assert (preview.data["orders_count"], preview.data["total_lines"], preview.data["estimated_total"]) == (1, 1, 15.6)

    response = generate(admin_client, buyer_company)
    assert response.status_code == 201, response.data
    invoice = Invoice.objects.get(id=response.data["id"])
    assert (invoice.invoice_type, invoice.status, invoice.counterparty_role) == ("buyer_invoice", "draft", "buyer")
    assert invoice.counterparty_reference == invoice.company_scope_reference == buyer_company.id
    assert (invoice.subtotal, invoice.commission_total, invoice.grand_total, invoice.currency) == (
        Decimal("15.60"), Decimal("0"), Decimal("15.60"), "USD")

    line = InvoiceLine.objects.get(invoice=invoice)
    assert (line.unit_price_snapshot, line.quantity, line.line_total) == (Decimal("7.80"), 2, Decimal("15.60"))
    assert (line.source_module, line.source_order_line_reference) == ("routing", accepted.pk)
    assert line.source_pricing_snapshot_reference == accepted.pricing_snapshot_reference
    assert (line.source_fulfillment_evidence_reference, line.source_order_reference, line.source_suborder_reference) == (
        handoff.pk, order.pk, suborder.pk)
    assert (line.sku, line.upc, line.buyer_order_number, line.delivered_date) == ("LINE-SKU-1", "810000000002", "LINES-1", TODAY)
    assert InvoiceRun.objects.get(id=invoice.run_id).status == "complete"
    record = AuditRecord.objects.get(event_code="invoicing.invoice.generated", source_record_id=invoice.pk)
    assert (record.actor_reference, record.company_scope_reference) == (admin_user.id, buyer_company.id)


def test_running_the_period_again_never_bills_a_line_twice(order, buyer_company, admin_client):
    deliver(order.routed_suborders.get())
    first = generate(admin_client, buyer_company)
    assert first.status_code == 201, first.data
    again = generate(admin_client, buyer_company)
    assert again.status_code == 400 and "No delivered, unbilled" in again.data["error"]
    assert Invoice.objects.count() == 1 and InvoiceLine.objects.count() == 1
    # A voided invoice releases its lines.
    Invoice.objects.filter(pk=first.data["id"]).update(status="void")
    assert generate(admin_client, buyer_company).status_code == 201
    assert InvoiceLine.objects.exclude(invoice__status="void").count() == 1


def test_only_deliveries_inside_the_period_are_billed(order, buyer_company, admin_client):
    deliver(order.routed_suborders.get(), on=TODAY - timedelta(days=40))
    assert generate(admin_client, buyer_company).status_code == 400
    earlier = TODAY - timedelta(days=45)
    billed = generate(admin_client, buyer_company, start=earlier, end=TODAY - timedelta(days=31))
    assert billed.status_code == 201 and InvoiceLine.objects.get().delivered_date == TODAY - timedelta(days=40)


def test_each_vendors_shipment_is_billed_when_it_is_delivered(two_vendor_order, buyer_company, vendor_company, second_vendor, admin_client):
    mine = two_vendor_order.routed_suborders.get(vendor_company_reference=vendor_company.id)
    theirs = two_vendor_order.routed_suborders.get(vendor_company_reference=second_vendor.id)
    deliver(mine)
    first = generate(admin_client, buyer_company)
    assert first.status_code == 201, first.data
    assert [(line.sku, line.quantity) for line in InvoiceLine.objects.filter(invoice_id=first.data["id"])] == [("MINE-1", 1)]
    deliver(theirs)
    second = generate(admin_client, buyer_company)
    assert second.status_code == 201, second.data
    assert [(line.sku, line.quantity, line.line_total) for line in InvoiceLine.objects.filter(invoice_id=second.data["id"])] == [
        ("THEIRS-1", 3, Decimal("23.40"))]


def test_invoice_uses_the_price_of_the_order_not_todays_mode(order, buyer_company, admin_client):
    # T08: the buyer was Standard at order time and becomes No Buyer Commission afterwards.
    type(buyer_company).objects.filter(pk=buyer_company.pk).update(buyer_pricing_mode="no_commission")
    deliver(order.routed_suborders.get())
    response = generate(admin_client, buyer_company)
    assert response.status_code == 201 and InvoiceLine.objects.get().unit_price_snapshot == Decimal("7.80")


def test_vendor_statement_is_at_vendor_wholesale_and_only_for_that_vendor(two_vendor_order, buyer_company, buyer_client,
        vendor_company, vendor_user, vendor_client, second_vendor, admin_client, cap_factory):
    for suborder in two_vendor_order.routed_suborders.all():
        deliver(suborder)
    response = generate(admin_client, vendor_company, "vendor_statement")
    assert response.status_code == 201, response.data
    statement = Invoice.objects.get(id=response.data["id"])
    assert (statement.invoice_type, statement.counterparty_role) == ("vendor_statement", "vendor")
    assert statement.counterparty_reference == statement.company_scope_reference == vendor_company.id
    assert (statement.subtotal, statement.commission_total, statement.grand_total) == (Decimal("5.00"), Decimal("0"), Decimal("5.00"))
    line = InvoiceLine.objects.get(invoice=statement)
    assert (line.sku, line.unit_price_snapshot, line.quantity, line.line_total) == ("MINE-1", Decimal("5.00"), 1, Decimal("5.00"))

    # The vendor reads its own statement once it is issued; no buyer price is in it. The buyer cannot open it.
    grant(vendor_user, cap_factory, "invoicing.invoice.list", "invoicing.invoice.read")
    assert vendor_client.get(f"/api/v1/invoicing/invoices/{statement.pk}/lines/").status_code == 404  # still a draft
    assert admin_client.post(f"/api/v1/invoicing/invoices/{statement.pk}/transition/", {"status": "ready"}, format="json").status_code == 200
    assert admin_client.post(f"/api/v1/invoicing/invoices/{statement.pk}/issue/").status_code == 200
    lines = vendor_client.get(f"/api/v1/invoicing/invoices/{statement.pk}/lines/")
    assert lines.status_code == 200 and "7.8" not in str(lines.data) and "THEIRS-1" not in str(lines.data)
    assert buyer_client.get(f"/api/v1/invoicing/invoices/{statement.pk}/").status_code in (403, 404)

    # The buyer invoice and the statement bill the same order line independently, each once.
    assert generate(admin_client, buyer_company).status_code == 201
    assert generate(admin_client, vendor_company, "vendor_statement").status_code == 400
    other = generate(admin_client, second_vendor, "vendor_statement")
    assert other.status_code == 201 and Invoice.objects.get(id=other.data["id"]).grand_total == Decimal("15.00")


def test_vendor_statement_deducts_the_vendor_commission_of_its_snapshots(settings, buyer_client, buyer_user, buyer_company,
        vendor_company, admin_client):
    from apps.pricing.models import VendorCommissionAgreement
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    VendorCommissionAgreement.objects.create(vendor_company_reference=vendor_company.id, commission_percentage=Decimal("10.00"), status="approved")
    product = exported_product(buyer_user, buyer_company, vendor_company, "COMM-1", "810000000020")
    placed = place(buyer_client, "COMM", [{"sku": product.sku, "quantity": 4}])
    deliver(placed.routed_suborders.get())
    response = generate(admin_client, vendor_company, "vendor_statement")
    assert response.status_code == 201, response.data
    statement = Invoice.objects.get(id=response.data["id"])
    # 4 x $5.00 = $20.00, less 10% vendor commission of $0.50 per unit.
    assert (statement.subtotal, statement.commission_total, statement.grand_total) == (Decimal("20.00"), Decimal("2.00"), Decimal("18.00"))


def test_an_order_without_line_price_evidence_is_reported_not_billed(order, buyer_company, buyer_entity, vendor_company, admin_client):
    deliver(order.routed_suborders.get())
    legacy = Order.objects.create(company_scope_reference=buyer_company.id, buyer_reference=buyer_company.id,
        buyer_entity_reference=buyer_entity.id, status="delivered")
    legacy_sub = RoutedSuborder.objects.create(order=legacy, vendor_company_reference=vendor_company.id, status="delivered",
        routing_snapshot={"po_number": "PO-LEGACY-1"})
    FulfillmentHandoff.objects.create(routed_suborder_reference=legacy_sub.pk, vendor_company_reference=vendor_company.id,
        company_scope_reference=buyer_company.id, status="delivered", delivered_date=TODAY)
    response = generate(admin_client, buyer_company)
    assert response.status_code == 201, response.data
    assert [row["reason"] for row in response.data["exceptions"]] == ["eligibility_failed"]
    assert InvoiceLine.objects.count() == 1
    record = InvoiceExceptionRecord.objects.get()
    assert (record.exception_kind, record.source_reference, record.is_blocking) == ("eligibility_failed", legacy_sub.pk, False)
    assert "PO-LEGACY-1" in record.description


def test_requests_that_cannot_produce_a_document_are_refused(order, buyer_company, vendor_company, vendor_user, vendor_client,
        admin_client, cap_factory):
    deliver(order.routed_suborders.get())
    assert generate(admin_client, buyer_company, "commission_report").status_code == 400
    assert generate(admin_client, vendor_company, "buyer_invoice").status_code == 400      # a vendor is not a buyer
    assert generate(admin_client, buyer_company, "vendor_statement").status_code == 400
    assert generate(admin_client, buyer_company, currency="EUR").status_code == 400         # no silent conversion
    assert generate(admin_client, buyer_company, start=TODAY, end=TODAY - timedelta(days=1)).status_code == 400
    missing = admin_client.post(CREATE, {"invoice_type": "buyer_invoice"}, format="json")
    assert missing.status_code == 400 and {"counterparty_reference", "period_start", "period_end"} <= set(missing.data["errors"])
    # Holding the capability is not enough: generation is for CIXCI admins.
    grant(vendor_user, cap_factory, "invoicing.invoice.create")
    assert generate(vendor_client, vendor_company, "vendor_statement").status_code == 403
    assert vendor_client.get(PREVIEW, {"buyer_id": str(buyer_company.id), "period_start": TODAY.isoformat(), "period_end": TODAY.isoformat()}).status_code == 403
    assert not Invoice.objects.exists()
