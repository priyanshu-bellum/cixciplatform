"""TASK-056: buyers never get the vendor wholesale price on returns; reconciliation
results stay inside the caller's own job; an invoice is editable only as a draft."""
import uuid
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.fulfillment.models import ReturnRequest
from apps.invoicing.models import (
    Invoice, InvoiceLine, InvoicePeriod, InvoiceRun, InvoiceStatus, InvoiceType,
    VendorReconciliationMatchResult, VendorReconciliationUploadJob,
)
from apps.routing.models import Order, RoutedSuborder
from apps.tenant.models import Company, CompanyEntity, CompanyStatus, CompanyType, User

RETURNS = "/api/v1/fulfillment/return-requests/"
INVOICES = "/api/v1/invoicing/invoices/"
MATCH_RESULTS = "/api/v1/invoicing/match-results/"


def grant(user, cap_factory, *codes):
    for code in codes:
        cap = cap_factory(code)
        user.capabilities.add(cap)
        user.company.capabilities.add(cap)


@pytest.fixture
def return_request(buyer_company, buyer_entity, vendor_company):
    order = Order.objects.create(company_scope_reference=buyer_company.id, buyer_reference=buyer_company.id,
        buyer_entity_reference=buyer_entity.id, status="delivered")
    suborder = RoutedSuborder.objects.create(order=order, vendor_company_reference=vendor_company.id, status="delivered")
    return ReturnRequest.objects.create(ran="RAN-PRICE01", suborder_reference=suborder.id, buyer_reference=buyer_company.id,
        sku="RET-SKU-1", upc="810000000101", return_quantity=2, reason="Defective",
        return_initiation_date=timezone.now(), vendor_wholesale_price=Decimal("15.50"))


@pytest.fixture
def returns_access(buyer_user, vendor_user, cap_factory):
    codes = ("fulfillment.return.list", "fulfillment.return.read", "fulfillment.return.create", "fulfillment.return.update")
    grant(buyer_user, cap_factory, *codes)
    grant(vendor_user, cap_factory, *codes)


def rows(response):
    return response.data.get("results", response.data) if isinstance(response.data, dict) else response.data


def test_buyer_return_list_and_detail_carry_no_vendor_price(returns_access, return_request, buyer_client):
    listed = buyer_client.get(RETURNS)
    assert listed.status_code == 200 and len(rows(listed)) == 1
    assert "vendor_wholesale_price" not in rows(listed)[0]
    detail = buyer_client.get(f"{RETURNS}{return_request.pk}/")
    assert detail.status_code == 200 and "vendor_wholesale_price" not in detail.data
    assert "15.50" not in str(detail.data) and "15.5" not in str(listed.data)


def test_vendor_and_admin_still_see_the_vendor_price(returns_access, return_request, vendor_client, admin_client):
    for client in (vendor_client, admin_client):
        detail = client.get(f"{RETURNS}{return_request.pk}/")
        assert detail.status_code == 200
        assert Decimal(str(detail.data["vendor_wholesale_price"])) == Decimal("15.50")


def test_buyer_return_export_leaves_the_vendor_price_empty(returns_access, return_request, buyer_client, vendor_client):
    buyer_file = buyer_client.get(f"{RETURNS}export-csv/").content.decode()
    header, row = buyer_file.strip().splitlines()
    assert "Vendor Wholesale Price" in header  # the file format is unchanged
    assert "RAN-PRICE01" in row and "15.5" not in row
    assert "15.50" in vendor_client.get(f"{RETURNS}export-csv/").content.decode()


def test_buyer_cannot_set_or_change_the_vendor_price(returns_access, return_request, buyer_client):
    suborder_id = return_request.suborder_reference
    created = buyer_client.post(RETURNS, {"suborder_reference": str(suborder_id), "sku": "RET-SKU-2", "upc": "810000000102",
        "reason": "Wrong item", "return_quantity": 1, "vendor_wholesale_price": "0.01"}, format="json")
    assert created.status_code == 201, created.data
    assert "vendor_wholesale_price" not in created.data
    assert ReturnRequest.objects.get(pk=created.data["id"]).vendor_wholesale_price != Decimal("0.01")
    patched = buyer_client.patch(f"{RETURNS}{return_request.pk}/", {"vendor_wholesale_price": "999.00"}, format="json")
    assert patched.status_code == 200, patched.data
    return_request.refresh_from_db()
    assert return_request.vendor_wholesale_price == Decimal("15.50")


def test_buyer_refund_limit_message_does_not_quote_the_vendor_amount(returns_access, return_request, buyer_client, admin_client):
    refused = buyer_client.patch(f"{RETURNS}{return_request.pk}/", {"return_refunded_amount": "500.00"}, format="json")
    assert refused.status_code == 400 and "31" not in str(refused.data)
    refused = admin_client.patch(f"{RETURNS}{return_request.pk}/", {"return_refunded_amount": "500.00"}, format="json")
    assert refused.status_code == 400 and "31.00" in str(refused.data)


# ── Invoices ─────────────────────────────────────────────────────────────────

def make_invoice(company, role, invoice_type, status=InvoiceStatus.DRAFT):
    run = InvoiceRun.objects.create(company_scope_reference=company.id, run_label="Access run",
        idempotency_key=f"run-{uuid.uuid4()}", created_by=uuid.uuid4())
    period = InvoicePeriod.objects.create(run=run, company_scope_reference=company.id,
        period_start=timezone.now().date(), period_end=timezone.now().date())
    invoice = Invoice.objects.create(run=run, period=period, company_scope_reference=company.id, counterparty_role=role,
        counterparty_reference=company.id, invoice_type=invoice_type, status=status,
        subtotal=Decimal("50.00"), grand_total=Decimal("50.00"))
    line = InvoiceLine.objects.create(invoice=invoice, line_description="Line", quantity=1, unit_price_snapshot=Decimal("50.00"),
        line_total=Decimal("50.00"), currency="USD", source_module="test", source_order_line_reference=uuid.uuid4(),
        source_pricing_snapshot_reference=uuid.uuid4(), idempotency_key=f"line-{uuid.uuid4()}")
    return invoice, line


@pytest.fixture
def other_vendor(db, cap_factory):
    company = Company.objects.create(name="Other Vendor", company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE, slug="other-vendor")
    entity = CompanyEntity.objects.create(company=company, name="Other Vendor HQ", status="active")
    user = User.objects.create_user(email="other@vendor.test", entity=entity, password="othervendor123")
    client = APIClient()
    client.force_authenticate(user=user)
    return {"company": company, "user": user, "client": client}


def test_vendor_cannot_write_a_match_result_into_another_vendors_job(vendor_company, vendor_user, vendor_client, other_vendor):
    theirs, their_line = make_invoice(other_vendor["company"], "vendor", InvoiceType.VENDOR_STATEMENT, InvoiceStatus.ISSUED)
    their_job = VendorReconciliationUploadJob.objects.create(invoice=theirs, vendor_company_reference=other_vendor["company"].id)
    response = vendor_client.post(MATCH_RESULTS, {"upload_job": str(their_job.pk), "invoice_line": str(their_line.pk),
        "match_result_status": "matched"}, format="json")
    assert response.status_code == 400, response.data
    assert VendorReconciliationMatchResult.objects.count() == 0


def test_match_result_line_must_belong_to_the_reconciled_invoice(vendor_company, vendor_client, buyer_company, admin_client):
    mine, my_line = make_invoice(vendor_company, "vendor", InvoiceType.VENDOR_STATEMENT, InvoiceStatus.ISSUED)
    _, buyer_line = make_invoice(buyer_company, "buyer", InvoiceType.BUYER_INVOICE, InvoiceStatus.ISSUED)
    my_job = VendorReconciliationUploadJob.objects.create(invoice=mine, vendor_company_reference=vendor_company.id)
    for client in (vendor_client, admin_client):
        refused = client.post(MATCH_RESULTS, {"upload_job": str(my_job.pk), "invoice_line": str(buyer_line.pk),
            "match_result_status": "matched"}, format="json")
        assert refused.status_code == 400, refused.data
    accepted = vendor_client.post(MATCH_RESULTS, {"upload_job": str(my_job.pk), "invoice_line": str(my_line.pk),
        "match_result_status": "matched"}, format="json")
    assert accepted.status_code == 201, accepted.data


def test_issued_invoice_cannot_be_edited_or_deleted(buyer_company, vendor_company, admin_client):
    invoice, _ = make_invoice(buyer_company, "buyer", InvoiceType.BUYER_INVOICE, InvoiceStatus.ISSUED)
    for body in ({"grand_total": "1.00"}, {"counterparty_reference": str(vendor_company.id)},
                 {"company_scope_reference": str(vendor_company.id)}, {"invoice_type": "vendor_statement"}, {"currency": "EUR"}):
        refused = admin_client.patch(f"{INVOICES}{invoice.pk}/", body, format="json")
        assert refused.status_code == 400, (body, refused.data)
    assert admin_client.delete(f"{INVOICES}{invoice.pk}/").status_code == 400
    invoice.refresh_from_db()
    assert (invoice.grand_total, invoice.counterparty_reference, invoice.company_scope_reference, invoice.invoice_type, invoice.currency) == \
        (Decimal("50.00"), buyer_company.id, buyer_company.id, "buyer_invoice", "USD")
    # The state machine still works, and the change is audited.
    moved = admin_client.patch(f"{INVOICES}{invoice.pk}/", {"status": "sent"}, format="json")
    assert moved.status_code == 200, moved.data
    assert AuditRecord.objects.filter(event_code="invoicing.invoice.updated", source_record_id=invoice.pk).count() == 1


def test_draft_invoice_is_still_editable(buyer_company, admin_client):
    invoice, _ = make_invoice(buyer_company, "buyer", InvoiceType.BUYER_INVOICE)
    assert admin_client.patch(f"{INVOICES}{invoice.pk}/", {"currency": "CAD"}, format="json").status_code == 200
    invoice.refresh_from_db()
    assert invoice.currency == "CAD"


def test_issuing_needs_the_issue_capability_on_every_path(buyer_company, vendor_company, vendor_user, vendor_client, admin_client, cap_factory):
    # A counterparty holding update cannot issue: a document that is not issued yet is not even visible to it.
    grant(vendor_user, cap_factory, "invoicing.invoice.list", "invoicing.invoice.read", "invoicing.invoice.update")
    invoice, _ = make_invoice(vendor_company, "vendor", InvoiceType.VENDOR_STATEMENT, InvoiceStatus.READY)
    assert vendor_client.post(f"{INVOICES}{invoice.pk}/transition/", {"status": "issued"}, format="json").status_code == 404
    assert vendor_client.patch(f"{INVOICES}{invoice.pk}/", {"status": "issued"}, format="json").status_code == 404
    # An admin cannot issue by PATCH either: issuing goes through the issue rule.
    assert admin_client.patch(f"{INVOICES}{invoice.pk}/", {"status": "issued"}, format="json").status_code == 400
    invoice.refresh_from_db()
    assert invoice.status == "ready" and invoice.issued_at is None
    # An admin issuing through transition gets the issue time and an audit record.
    issued = admin_client.post(f"{INVOICES}{invoice.pk}/transition/", {"status": "issued"}, format="json")
    assert issued.status_code == 200, issued.data
    invoice.refresh_from_db()
    assert invoice.status == "issued" and invoice.issued_at is not None
    assert AuditRecord.objects.filter(event_code="invoicing.invoice.status_changed", source_record_id=invoice.pk).count() == 1


def test_issue_action_is_audited(buyer_company, admin_client, admin_user):
    invoice, _ = make_invoice(buyer_company, "buyer", InvoiceType.BUYER_INVOICE, InvoiceStatus.READY)
    assert admin_client.post(f"{INVOICES}{invoice.pk}/issue/").status_code == 200
    record = AuditRecord.objects.get(event_code="invoicing.invoice.issued", source_record_id=invoice.pk)
    assert (record.actor_reference, record.company_scope_reference) == (admin_user.id, buyer_company.id)
