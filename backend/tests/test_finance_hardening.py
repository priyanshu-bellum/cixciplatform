"""TASK-062: price changes are audited, a feed null does not clear a price, approvals stay
with CIXCI admins, purchase order facts are fixed, counterparties see only issued
documents, and the Balaji finance sync is incremental and honest about what it read."""
import json
import uuid
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.catalog.models import Product
from apps.invoicing.models import (
    Invoice, InvoiceExceptionRecord, InvoicePeriod, InvoiceRun, InvoiceStatus, InvoiceType, VendorReconciliationUploadJob,
)
from apps.pricing.models import MapException, VendorCommissionAgreement
from apps.procurement.models import PurchaseOrder
from apps.tenant.models import Company, CompanyEntity, CompanyStatus, CompanyType, User
from tests.test_vendor_audit_followups import FeedTestCase

AGREEMENTS = "/api/v1/pricing/agreements/"
EXCEPTIONS = "/api/v1/pricing/exceptions/"


def grant(user, cap_factory, *codes):
    for code in codes:
        user.capabilities.add(cap_factory(code))
        user.company.capabilities.add(cap_factory(code))


# ── Price changes are audited; a feed null keeps the price ───────────────────

class PriceEvidenceTests(FeedTestCase):
    def test_a_manual_price_change_writes_an_audit_record_with_old_and_new(self):
        self.ingest([self.row('PRICE-AUD', category='Cases')])
        product = Product.objects.get(sku='PRICE-AUD')
        before = AuditRecord.objects.filter(event_code='catalog.product.updated', source_record_id=product.pk).count()
        product.msrp = Decimal('99.99')
        product.map_price = Decimal('99.99')
        product.save(actor_id=self.admin.id)
        records = AuditRecord.objects.filter(event_code='catalog.product.updated', source_record_id=product.pk)
        self.assertEqual(records.count(), before + 1)
        payload = json.loads(records.order_by('-created_at').first().event_description)
        changed = {row['field']: (row['old_value'], row['new_value']) for row in payload['changes']}
        self.assertEqual(changed['msrp'], ('89.9900', '99.99'))
        self.assertEqual(changed['map_price'], ('89.9900', '99.99'))
        self.assertIn('MSRP changed from 89.9900 to 99.99', payload['legacy_description'])
        self.assertEqual(payload['changed_by'], str(self.admin.id))

    def test_a_save_without_a_price_change_writes_no_price_audit(self):
        self.ingest([self.row('PRICE-SAME', category='Cases')])
        product = Product.objects.get(sku='PRICE-SAME')
        before = AuditRecord.objects.filter(event_code='catalog.product.updated', source_record_id=product.pk).count()
        product.save(actor_id=self.admin.id)
        self.assertEqual(AuditRecord.objects.filter(event_code='catalog.product.updated', source_record_id=product.pk).count(), before)

    def test_a_feed_row_with_null_prices_keeps_the_stored_prices(self):
        self.ingest([self.row('NULL-PRICE', category='Cases')])
        self.ingest([self.row('NULL-PRICE', category='Cases', name='ZIZO Sonic NULL-PRICE v2',
                              msrp_cents=None, map_price_cents=None, unit_price_cents=None)])
        product = Product.objects.get(sku='NULL-PRICE')
        self.assertEqual(product.name, 'ZIZO Sonic NULL-PRICE v2')  # the rest of the row was applied
        self.assertEqual((product.vendor_wholesale_price_amount, product.msrp, product.map_price),
                         (Decimal('30.60'), Decimal('89.99'), Decimal('89.99')))

    def test_a_feed_row_with_a_new_price_still_updates_it(self):
        self.ingest([self.row('NEW-PRICE', category='Cases')])
        self.ingest([self.row('NEW-PRICE', category='Cases', unit_price_cents=3500)])
        self.assertEqual(Product.objects.get(sku='NEW-PRICE').vendor_wholesale_price_amount, Decimal('35.00'))


# ── Approvals stay with CIXCI admins ─────────────────────────────────────────

pytestmark_db = pytest.mark.django_db


@pytest.fixture
def pricing_vendor(vendor_user, cap_factory):
    grant(vendor_user, cap_factory, "pricing.agreement.list", "pricing.agreement.read", "pricing.agreement.create",
          "pricing.agreement.update", "pricing.agreement.delete", "pricing.exception.list", "pricing.exception.read",
          "pricing.exception.create", "pricing.exception.update", "pricing.exception.delete")
    return vendor_user


def exception_body(vendor_id, **changes):
    body = {"vendor_company_reference": str(vendor_id), "sku": "EXC-1", "approved_minimum_price": "10.00",
            "start_date": "2026-01-01", "end_date": "2027-12-31"}
    body.update(changes)
    return body


@pytest.mark.django_db
def test_vendor_cannot_approve_its_own_agreement_or_exception(pricing_vendor, vendor_company, vendor_client, admin_client):
    other = uuid.uuid4()
    # Agreement
    assert vendor_client.post(AGREEMENTS, {"vendor_company_reference": str(vendor_company.id), "commission_percentage": "5.00",
        "status": "approved"}, format="json").status_code == 400
    assert vendor_client.post(AGREEMENTS, {"vendor_company_reference": str(other), "commission_percentage": "5.00"},
        format="json").status_code == 400
    created = vendor_client.post(AGREEMENTS, {"vendor_company_reference": str(vendor_company.id), "commission_percentage": "5.00",
        "approved_by": str(pricing_vendor.id), "approved_at": timezone.now().isoformat()}, format="json")
    assert created.status_code == 201, created.data
    agreement = VendorCommissionAgreement.objects.get(pk=created.data["id"])
    assert (agreement.status, agreement.approved_by, agreement.approved_at) == ("draft", None, None)
    assert vendor_client.patch(f"{AGREEMENTS}{agreement.pk}/", {"status": "approved"}, format="json").status_code == 400
    assert vendor_client.post(f"{AGREEMENTS}{agreement.pk}/approve/").status_code == 403
    assert admin_client.post(f"{AGREEMENTS}{agreement.pk}/approve/").status_code == 200
    # Once approved, the vendor can neither change the rate nor delete it.
    assert vendor_client.patch(f"{AGREEMENTS}{agreement.pk}/", {"commission_percentage": "0.00"}, format="json").status_code == 400
    assert vendor_client.delete(f"{AGREEMENTS}{agreement.pk}/").status_code == 403
    agreement.refresh_from_db()
    assert (agreement.status, agreement.commission_percentage) == ("approved", Decimal("5.00"))

    # MAP exception
    assert vendor_client.post(EXCEPTIONS, exception_body(vendor_company.id, status="approved"), format="json").status_code == 400
    assert vendor_client.post(EXCEPTIONS, exception_body(other), format="json").status_code == 400
    pending = vendor_client.post(EXCEPTIONS, exception_body(vendor_company.id), format="json")
    assert pending.status_code == 201 and MapException.objects.get(pk=pending.data["id"]).status == "pending"
    approved = admin_client.patch(f"{EXCEPTIONS}{pending.data['id']}/", {"status": "approved"}, format="json")
    assert approved.status_code == 200, approved.data
    assert vendor_client.patch(f"{EXCEPTIONS}{pending.data['id']}/", {"approved_minimum_price": "1.00"}, format="json").status_code == 400
    assert vendor_client.delete(f"{EXCEPTIONS}{pending.data['id']}/").status_code == 403
    assert MapException.objects.get(pk=pending.data["id"]).approved_minimum_price == Decimal("10.00")


@pytest.mark.django_db
def test_admin_still_creates_an_approved_exception_for_any_vendor(vendor_company, admin_client):
    response = admin_client.post(EXCEPTIONS, exception_body(vendor_company.id, status="approved"), format="json")
    assert response.status_code == 201, response.data


# ── Purchase order facts are fixed ───────────────────────────────────────────

@pytest.fixture
def purchase_order(buyer_company, buyer_user, vendor_company):
    return PurchaseOrder.objects.create(company_scope_reference=buyer_company.id, buyer_reference=buyer_user.id,
        vendor_company_reference=vendor_company.id, status="draft", po_number="PO-FIXED-1", total_amount=Decimal("85.00"),
        pricing_snapshot_reference=uuid.uuid4())


@pytest.mark.django_db
def test_buyer_cannot_change_purchase_order_facts_or_approve_by_patch(purchase_order, buyer_user, buyer_client, admin_client, cap_factory):
    url = f"/api/v1/procurement/purchase-orders/{purchase_order.pk}/"
    snapshot = purchase_order.pricing_snapshot_reference
    for body in ({"total_amount": "1.00"}, {"pricing_snapshot_reference": str(uuid.uuid4())}, {"currency": "EUR"},
                 {"vendor_company_reference": str(uuid.uuid4())}, {"po_number": "PO-OTHER"}):
        assert buyer_client.patch(url, body, format="json").status_code == 400, body
    # The shared buyer fixture holds procurement.po.approve; without it a PATCH cannot approve.
    buyer_user.capabilities.remove(cap_factory("procurement.po.approve"))
    buyer_user.company.capabilities.remove(cap_factory("procurement.po.approve"))
    assert buyer_client.patch(url, {"status": "approved"}, format="json").status_code == 400
    purchase_order.refresh_from_db()
    assert (purchase_order.total_amount, purchase_order.pricing_snapshot_reference, purchase_order.currency,
            purchase_order.po_number, purchase_order.status) == (Decimal("85.00"), snapshot, "USD", "PO-FIXED-1", "draft")
    # Unchanged values and other status moves still go through; an admin can correct a fact.
    assert buyer_client.patch(url, {"total_amount": "85.0000", "status": "cancelled"}, format="json").status_code == 200
    assert admin_client.patch(url, {"total_amount": "80.00"}, format="json").status_code == 200


@pytest.mark.django_db
def test_a_user_without_a_company_sees_no_purchase_orders(purchase_order, cap_factory):
    user = User.objects.create_user(email="nocompany@cixci.test", entity=None, password="nocompany123")
    for code in ("procurement.po.list", "procurement.po.read"):
        user.capabilities.add(cap_factory(code))
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get("/api/v1/procurement/purchase-orders/")
    assert response.status_code == 403 or response.data.get("results", response.data) == []


# ── Counterparties see issued documents only ─────────────────────────────────

def make_document(company, role, invoice_type, status):
    run = InvoiceRun.objects.create(company_scope_reference=company.id, run_label="Visibility", idempotency_key=f"run-{uuid.uuid4()}",
        created_by=uuid.uuid4())
    period = InvoicePeriod.objects.create(run=run, company_scope_reference=company.id, period_start=date.today(), period_end=date.today())
    return Invoice.objects.create(run=run, period=period, company_scope_reference=company.id, counterparty_role=role,
        counterparty_reference=company.id, invoice_type=invoice_type, status=status, subtotal=Decimal("10.00"), grand_total=Decimal("10.00"))


@pytest.mark.django_db
def test_buyers_and_vendors_do_not_see_documents_still_being_prepared(buyer_company, buyer_user, buyer_client, vendor_company,
        vendor_user, vendor_client, admin_client, cap_factory):
    grant(buyer_user, cap_factory, "invoicing.invoice.list", "invoicing.invoice.read")
    grant(vendor_user, cap_factory, "invoicing.invoice.list", "invoicing.invoice.read")
    drafts = [make_document(buyer_company, "buyer", InvoiceType.BUYER_INVOICE, status)
              for status in (InvoiceStatus.DRAFT, InvoiceStatus.READY, InvoiceStatus.PENDING_VALIDATION, InvoiceStatus.VALIDATION_FAILED)]
    issued = make_document(buyer_company, "buyer", InvoiceType.BUYER_INVOICE, InvoiceStatus.ISSUED)
    vendor_draft = make_document(vendor_company, "vendor", InvoiceType.VENDOR_STATEMENT, InvoiceStatus.DRAFT)
    vendor_issued = make_document(vendor_company, "vendor", InvoiceType.VENDOR_STATEMENT, InvoiceStatus.SENT)

    def ids(client):
        response = client.get("/api/v1/invoicing/invoices/")
        assert response.status_code == 200
        return {row["id"] for row in response.data.get("results", response.data)}

    assert ids(buyer_client) == {str(issued.pk)}
    assert ids(vendor_client) == {str(vendor_issued.pk)}
    assert buyer_client.get(f"/api/v1/invoicing/invoices/{drafts[0].pk}/").status_code == 404
    assert vendor_client.get(f"/api/v1/invoicing/invoices/{vendor_draft.pk}/lines/").status_code == 404
    assert len(ids(admin_client)) == 7


@pytest.mark.django_db
def test_reconciliation_job_belongs_to_the_statements_vendor_whoever_starts_it(buyer_company, vendor_company, vendor_client, admin_client):
    statement = make_document(vendor_company, "vendor", InvoiceType.VENDOR_STATEMENT, InvoiceStatus.ISSUED)
    buyer_invoice = make_document(buyer_company, "buyer", InvoiceType.BUYER_INVOICE, InvoiceStatus.ISSUED)
    assert admin_client.post(f"/api/v1/invoicing/invoices/{buyer_invoice.pk}/reconciliation/").status_code == 400
    created = admin_client.post(f"/api/v1/invoicing/invoices/{statement.pk}/reconciliation/")
    assert created.status_code == 201, created.data
    assert VendorReconciliationUploadJob.objects.get(pk=created.data["id"]).vendor_company_reference == vendor_company.id
    listed = vendor_client.get(f"/api/v1/invoicing/invoices/{statement.pk}/reconciliation/")
    assert listed.status_code == 200 and [row["id"] for row in listed.data] == [created.data["id"]]


@pytest.mark.django_db
def test_resolving_an_invoice_exception_is_audited(buyer_company, admin_client, admin_user):
    invoice = make_document(buyer_company, "buyer", InvoiceType.BUYER_INVOICE, InvoiceStatus.DRAFT)
    record = InvoiceExceptionRecord.objects.create(run=invoice.run, invoice=invoice, exception_kind="eligibility_failed", description="x")
    assert admin_client.post(f"/api/v1/invoicing/exceptions/{record.pk}/resolve/").status_code == 200
    audit = AuditRecord.objects.get(event_code="invoicing.exception.resolved", source_record_id=record.pk)
    assert (audit.actor_reference, audit.company_scope_reference) == (admin_user.id, buyer_company.id)


@pytest.mark.django_db
def test_a_user_without_a_company_sees_no_invoice_runs(buyer_company, cap_factory):
    make_document(buyer_company, "buyer", InvoiceType.BUYER_INVOICE, InvoiceStatus.ISSUED)
    user = User.objects.create_user(email="norun@cixci.test", entity=None, password="norun12345")
    user.capabilities.add(cap_factory("invoicing.run.list"))
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get("/api/v1/invoicing/runs/")
    assert response.status_code == 403 or response.data.get("results", response.data) == []


# ── Balaji finance sync ──────────────────────────────────────────────────────

@pytest.fixture
def finance_profile(db):
    from tests.test_balaji_integration import _make_balaji_profile, _make_company, _make_connection, _make_entity, _make_user, _uid
    vendor = _make_company('Finance Hardening Vendor')
    user = _make_user(_make_entity(vendor), f'finhard-{_uid()}@test.cixci')
    return _make_balaji_profile(_make_connection(vendor), vendor, user)


def page(kind, rows, next_cursor="", next_updated_since=None):
    data = {f"{kind}s": rows, "next_cursor": next_cursor}
    if next_updated_since:
        data["next_updated_since"] = next_updated_since
    return 200, {"data": data}


def invoice(number, **changes):
    row = {"id": f"inv_{number}", "invoice_number": f"INV-{number}", "status": "open", "total_cents": 1000 * number,
           "currency": "USD", "updated_at": f"2026-11-{10 + number:02d}T10:00:00Z"}
    row.update(changes)
    return row


def run_sync(profile, kind="invoice"):
    from apps.integration.finance_sync import process_finance_poll, request_finance_sync
    run = request_finance_sync(profile.pk, kind=kind)
    process_finance_poll(str(run.pk))
    run.refresh_from_db()
    return run


@pytest.mark.django_db(transaction=True)
@patch('apps.integration.finance_sync._reserve_request')
@patch('apps.integration.finance_sync.request_json')
def test_the_next_sync_asks_only_for_what_changed(mock_request, _reserve, finance_profile):
    mock_request.return_value = page("invoice", [invoice(1), invoice(2)], next_updated_since="2026-11-12T10:00:05Z")
    first = run_sync(finance_profile)
    assert (first.status, first.processed_count, first.watermark) == ("completed", 2, "2026-11-12T10:00:05Z")
    assert "updated_since" not in mock_request.call_args_list[0][0][1]

    mock_request.reset_mock()
    mock_request.return_value = page("invoice", [invoice(3)])
    second = run_sync(finance_profile)
    assert mock_request.call_args_list[0][0][1]["updated_since"] == "2026-11-12T10:00:05Z"
    # No watermark from the provider this time: the newest record seen is used.
    assert (second.status, second.watermark) == ("completed", "2026-11-13T10:00:00Z")


@pytest.mark.django_db(transaction=True)
@patch('apps.integration.finance_sync._reserve_request')
@patch('apps.integration.finance_sync.request_json')
def test_a_sync_stopped_by_the_page_limit_is_not_reported_complete_and_resumes(mock_request, _reserve, finance_profile):
    from apps.integration import finance_sync
    from apps.integration.commerce_models import VendorFinanceRecord
    with patch.object(finance_sync, "MAX_PAGES", 2):
        mock_request.side_effect = [page("invoice", [invoice(1)], next_cursor="c2"), page("invoice", [invoice(2)], next_cursor="c3")]
        first = run_sync(finance_profile)
        assert (first.status, first.error_code, first.processed_count, first.watermark, first.cursor) == (
            "incomplete", "PAGE_LIMIT_REACHED", 2, "", {"next": "c3"})
        mock_request.side_effect = [page("invoice", [invoice(3)], next_updated_since="2026-11-13T10:00:01Z")]
        second = run_sync(finance_profile)
        assert mock_request.call_args_list[-1][0][1] == {"cursor": "c3"}
        assert (second.status, second.watermark, second.cursor) == ("completed", "2026-11-13T10:00:01Z", None)
    assert VendorFinanceRecord.objects.filter(profile=finance_profile, record_type="invoice").count() == 3


@pytest.mark.django_db(transaction=True)
@patch('apps.integration.finance_sync._reserve_request')
@patch('apps.integration.finance_sync.request_json')
def test_an_unreadable_amount_skips_that_record_only(mock_request, _reserve, finance_profile):
    from apps.integration.commerce_models import VendorFinanceRecord
    mock_request.return_value = page("invoice", [invoice(1, total_cents="12.50"), invoice(2, total_cents="abc"), invoice(3, total_cents="3000")])
    run = run_sync(finance_profile)
    assert (run.status, run.processed_count, run.review_count) == ("completed", 1, 2)
    assert list(VendorFinanceRecord.objects.filter(profile=finance_profile).values_list("external_id", "total_cents")) == [("inv_3", 3000)]


@pytest.mark.django_db(transaction=True)
@patch('apps.integration.finance_sync._reserve_request')
@patch('apps.integration.finance_sync.request_json')
def test_a_list_shaped_response_is_read(mock_request, _reserve, finance_profile):
    mock_request.return_value = (200, {"data": [invoice(1)]})
    run = run_sync(finance_profile)
    assert (run.status, run.processed_count) == ("completed", 1)


@pytest.mark.django_db(transaction=True)
def test_a_lost_run_no_longer_blocks_the_next_sync(finance_profile):
    from apps.integration.commerce_models import VendorCommercePollRun
    from apps.integration.finance_sync import request_finance_sync
    with patch('apps.integration.tasks.process_finance_sync.delay'):
        stuck = request_finance_sync(finance_profile.pk, kind="payment")
        VendorCommercePollRun.objects.filter(pk=stuck.pk).update(status="running", lease_expires_at=timezone.now() - timedelta(minutes=1))
        fresh = request_finance_sync(finance_profile.pk, kind="payment")
        assert fresh.pk != stuck.pk and fresh.status == "queued"
        stuck.refresh_from_db()
        assert (stuck.status, stuck.error_code) == ("failed", "STALE_RUN")
        # A run still inside its lease is left alone.
        VendorCommercePollRun.objects.filter(pk=fresh.pk).update(status="running", lease_expires_at=timezone.now() + timedelta(minutes=5))
        assert request_finance_sync(finance_profile.pk, kind="payment").pk == fresh.pk
