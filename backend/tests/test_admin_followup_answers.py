"""TASK-066: the CIXCI admin's answers of 2026-12-09.

Invoice amounts are in cents; one number series given at issue; a refunded return is an
offsetting adjustment linked to its delivered line and never changes an issued document;
buyers read a return outcome and never enter it; no restocking fees; order totals are
Buyer Wholesale x quantity, not MSRP x quantity.
"""
import io
import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.fulfillment.models import ReturnRequest
from apps.invoicing import generation
from apps.invoicing.models import Invoice, InvoiceAdjustment, InvoiceExceptionRecord, InvoiceLine
from tests.test_accepted_order_purchase_lines import exported_product, place
from tests.test_invoice_auto_generation import deliver, generate

pytestmark = pytest.mark.django_db

INVOICES = "/api/v1/invoicing/invoices/"
RETURNS = "/api/v1/fulfillment/return-requests/"
STATEMENTS = "/api/v1/vendor-finance/statements/"


def grant(user, cap_factory, *codes):
    for code in codes:
        cap = cap_factory(code)
        user.capabilities.add(cap)
        user.company.capabilities.add(cap)


@pytest.fixture
def order(settings, buyer_client, buyer_user, buyer_company, vendor_company):
    """One accepted order: 2 x RET-1, Vendor Wholesale $5.00, MSRP $20.00, Buyer Wholesale $7.80."""
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    product = exported_product(buyer_user, buyer_company, vendor_company, "RET-1", "810000000041")
    return place(buyer_client, "RETURNS-1", [{"sku": product.sku, "quantity": 2}])


def refunded_return(order, quantity=1, refunded="5.00", status="return_refunded", ran=None):
    suborder = order.routed_suborders.get()
    return ReturnRequest.objects.create(
        ran=ran or f"RAN-{uuid.uuid4().hex[:8].upper()}", suborder_reference=suborder.pk,
        buyer_reference=order.company_scope_reference, sku="RET-1", upc="810000000041", return_quantity=quantity,
        vendor_wholesale_price=Decimal("5.00"), status=status,
        return_refunded_amount=Decimal(refunded) if refunded is not None else None, return_initiation_date=timezone.now())


def issue(admin_client, invoice_id):
    ready = admin_client.post(f"{INVOICES}{invoice_id}/transition/", {"status": "ready"}, format="json")
    assert ready.status_code == 200, ready.data
    return admin_client.post(f"{INVOICES}{invoice_id}/issue/")


# ── Amounts in cents ──────────────────────────────────────────────────────────

def test_a_line_total_is_rounded_half_up_to_cents():
    line = generation.BillableLine(
        accepted_line_id=uuid.uuid4(), order_id=uuid.uuid4(), suborder_id=uuid.uuid4(), handoff_id=uuid.uuid4(),
        buyer_company_id=uuid.uuid4(), vendor_company_id=uuid.uuid4(), buyer_order_number="", order_number="",
        product_reference=uuid.uuid4(), sku="", upc="", product_name="", quantity=3,
        buyer_unit_price=Decimal("13.4886"), vendor_unit_price=Decimal("10.0050"),
        pricing_snapshot_reference=uuid.uuid4(), currency="USD", delivered_date=date(2026, 12, 1))
    assert line.total(generation.BUYER) == Decimal("40.47")   # 40.4658
    assert line.total(generation.VENDOR) == Decimal("30.02")  # 30.0150, half up
    assert generation.cents(Decimal("0.005")) == Decimal("0.01")


# ── Invoice numbers ───────────────────────────────────────────────────────────

def test_number_is_given_at_issue_and_shared_by_invoices_and_statements(order, buyer_company, vendor_company, admin_client):
    deliver(order.routed_suborders.get())
    invoice = generate(admin_client, buyer_company)
    statement = generate(admin_client, vendor_company, "vendor_statement")
    assert invoice.status_code == statement.status_code == 201
    assert invoice.data["invoice_number"] is None and statement.data["invoice_number"] is None

    first = issue(admin_client, statement.data["id"])
    assert first.status_code == 200 and first.data["invoice_number"] == 1000
    # The transition route issues with the same rule.
    admin_client.post(f"{INVOICES}{invoice.data['id']}/transition/", {"status": "ready"}, format="json")
    second = admin_client.post(f"{INVOICES}{invoice.data['id']}/transition/", {"status": "issued"}, format="json")
    assert second.status_code == 200 and second.data["invoice_number"] == 1001
    assert second.data["issued_at"]

    # Issued once: no second number, and the number cannot be edited.
    assert admin_client.post(f"{INVOICES}{invoice.data['id']}/issue/").status_code == 400
    listed = admin_client.get(INVOICES)
    rows = listed.data.get("results", listed.data)
    assert sorted(row["invoice_number"] for row in rows) == [1000, 1001]


def test_a_draft_cannot_be_given_a_number_by_hand(order, buyer_company, admin_client):
    deliver(order.routed_suborders.get())
    invoice = generate(admin_client, buyer_company)
    admin_client.patch(f"{INVOICES}{invoice.data['id']}/", {"invoice_number": 5}, format="json")
    assert Invoice.objects.get(pk=invoice.data["id"]).invoice_number is None


# ── Returns ───────────────────────────────────────────────────────────────────

def test_return_refunded_before_the_invoice_is_an_offsetting_adjustment(order, buyer_company, vendor_company, admin_client):
    deliver(order.routed_suborders.get())
    returned = refunded_return(order, quantity=1, refunded="5.00")

    response = generate(admin_client, buyer_company)
    assert response.status_code == 201, response.data
    invoice = Invoice.objects.get(pk=response.data["id"])
    line = InvoiceLine.objects.get(invoice=invoice)
    # The delivered line stays as it was delivered; the return is a separate entry.
    assert (line.quantity, line.line_total) == (2, Decimal("15.60"))
    adjustment = InvoiceAdjustment.objects.get(invoice=invoice)
    assert (adjustment.adjustment_kind, adjustment.amount, adjustment.original_line_id, adjustment.evidence_reference) == (
        "refund", Decimal("-7.80"), line.pk, returned.pk)
    assert (invoice.subtotal, invoice.adjustment_total, invoice.grand_total) == (
        Decimal("15.60"), Decimal("-7.80"), Decimal("7.80"))

    # The vendor statement reverses Vendor Wholesale for the returned unit.
    statement = Invoice.objects.get(pk=generate(admin_client, vendor_company, "vendor_statement").data["id"])
    assert (statement.subtotal, statement.adjustment_total, statement.grand_total) == (
        Decimal("10.00"), Decimal("-5.00"), Decimal("5.00"))
    # One adjustment per return and side, however often the period is run.
    assert generate(admin_client, buyer_company).status_code == 400
    assert InvoiceAdjustment.objects.count() == 2


def test_refund_after_issue_goes_on_the_next_invoice_and_the_issued_one_is_unchanged(order, buyer_company, admin_client):
    deliver(order.routed_suborders.get())
    first = generate(admin_client, buyer_company)
    assert issue(admin_client, first.data["id"]).status_code == 200
    original = InvoiceLine.objects.get(invoice_id=first.data["id"])

    refunded_return(order, quantity=2, refunded="10.00")
    preview = admin_client.get(f"{INVOICES}preview-from-orders/", {
        "buyer_id": str(buyer_company.id), "period_start": date.today().isoformat(), "period_end": date.today().isoformat()})
    assert (preview.data["total_lines"], preview.data["adjustment_total"]) == (0, -15.6)

    second = generate(admin_client, buyer_company)
    assert second.status_code == 201, second.data
    credit = Invoice.objects.get(pk=second.data["id"])
    assert (credit.subtotal, credit.adjustment_total, credit.grand_total) == (Decimal("0"), Decimal("-15.60"), Decimal("-15.60"))
    adjustment = InvoiceAdjustment.objects.get(invoice=credit)
    assert adjustment.original_line_id == original.pk and not credit.lines.exists()

    issued = Invoice.objects.get(pk=first.data["id"])
    assert (issued.grand_total, issued.adjustment_total, issued.status) == (Decimal("15.60"), Decimal("0"), "issued")
    assert generate(admin_client, buyer_company).status_code == 400


def test_a_return_that_is_not_refunded_or_only_partly_refunded_gets_no_adjustment(order, buyer_company, admin_client):
    deliver(order.routed_suborders.get())
    refunded_return(order, quantity=1, refunded=None, status="return_received", ran="RAN-PENDING")
    refunded_return(order, quantity=1, refunded="3.00", ran="RAN-PARTIAL")

    response = generate(admin_client, buyer_company)
    assert response.status_code == 201, response.data
    invoice = Invoice.objects.get(pk=response.data["id"])
    assert invoice.grand_total == Decimal("15.60") and not InvoiceAdjustment.objects.exists()
    review = InvoiceExceptionRecord.objects.get(invoice=invoice)
    assert review.exception_kind == "partial_refund_review" and "RAN-PARTIAL" in review.description
    assert not review.is_blocking


def test_a_return_waits_until_its_delivered_line_is_billed(order, buyer_company, admin_client):
    refunded_return(order, quantity=1, refunded="5.00")
    # Not delivered, so nothing is billed and nothing is credited.
    assert generate(admin_client, buyer_company).status_code == 400
    assert not Invoice.objects.exists()


def test_vendor_reads_its_statement_number_cents_and_adjustments(order, vendor_company, vendor_user, vendor_client,
                                                                 admin_client, cap_factory):
    grant(vendor_user, cap_factory, "invoicing.invoice.list", "invoicing.invoice.read")
    deliver(order.routed_suborders.get())
    refunded_return(order, quantity=1, refunded="5.00", ran="RAN-VENDOR")
    statement = generate(admin_client, vendor_company, "vendor_statement")
    assert issue(admin_client, statement.data["id"]).status_code == 200

    detail = vendor_client.get(f"{STATEMENTS}{statement.data['id']}/")
    assert detail.status_code == 200, detail.data
    assert (detail.data["invoice_number"], detail.data["subtotal"], detail.data["adjustment_total"], detail.data["grand_total"]) == (
        1000, "10.00", "-5.00", "5.00")
    adjustments = vendor_client.get(f"{STATEMENTS}{statement.data['id']}/adjustments/")
    assert adjustments.status_code == 200 and len(adjustments.data) == 1
    assert (adjustments.data[0]["kind"], adjustments.data[0]["amount"], adjustments.data[0]["sku"]) == ("refund", "-5.00", "RET-1")
    assert "7.80" not in str(adjustments.data) and "7.8" not in str(detail.data)  # never the buyer's price


# ── Who enters a return outcome ───────────────────────────────────────────────

@pytest.fixture
def returns_access(buyer_user, vendor_user, cap_factory):
    codes = ("fulfillment.return.list", "fulfillment.return.read", "fulfillment.return.create", "fulfillment.return.update")
    grant(buyer_user, cap_factory, *codes)
    grant(vendor_user, cap_factory, *codes)


def test_buyer_cannot_upload_the_outcome_file_or_enter_the_vendor_outcome(returns_access, order, buyer_client, vendor_client):
    returned = refunded_return(order, quantity=1, refunded=None, status="return_sent_to_vendor", ran="RAN-BUYER")
    upload = io.BytesIO(b"RAN,Return Refunded Amount\nRAN-BUYER,5.00\n")
    upload.name = "returns.csv"
    refused = buyer_client.post(f"{RETURNS}import-returns/", {"file": upload}, format="multipart")
    assert refused.status_code == 403

    for payload in ({"return_refunded_amount": "5.00"}, {"rejected_reason": "Used"}, {"status": "return_refunded"},
                    {"return_received_date": timezone.now().isoformat()}):
        response = buyer_client.patch(f"{RETURNS}{returned.pk}/", payload, format="json")
        assert response.status_code == 400, (payload, response.data)
    returned.refresh_from_db()
    assert (returned.status, returned.return_refunded_amount, returned.rejected_reason) == ("return_sent_to_vendor", None, "")

    # The buyer still reads the outcome and edits its own part; the vendor reports the outcome.
    assert buyer_client.patch(f"{RETURNS}{returned.pk}/", {"reason": "Customer changed mind"}, format="json").status_code == 200
    reported = vendor_client.patch(f"{RETURNS}{returned.pk}/", {"return_refunded_amount": "5.00", "status": "return_refunded"}, format="json")
    assert reported.status_code == 200, reported.data
    seen = buyer_client.get(f"{RETURNS}{returned.pk}/")
    assert seen.status_code == 200 and Decimal(str(seen.data["return_refunded_amount"])) == Decimal("5.00")


def test_no_restocking_fee_can_be_recorded(returns_access, order, vendor_client, admin_client):
    returned = refunded_return(order, quantity=1, refunded=None, status="return_sent_to_vendor")
    for client in (vendor_client, admin_client):
        response = client.patch(f"{RETURNS}{returned.pk}/", {"restocking_fee": "2.00"}, format="json")
        assert response.status_code == 400 and "restocking" in str(response.data).lower()
    returned.refresh_from_db()
    assert returned.restocking_fee is None


# ── Order totals ──────────────────────────────────────────────────────────────

def test_order_lines_total_at_buyer_wholesale_not_msrp(order, buyer_client, admin_client):
    lines = buyer_client.get(f"/api/v1/routing/orders/{order.pk}/lines/")
    assert lines.status_code == 200, lines.data
    line = lines.data[0]
    # 2 x $7.80; MSRP 2 x $20.00 is a reference only.
    assert (line["buyer_wholesale_price"], line["line_total"], line["msrp_total"]) == (7.8, 15.6, 40.0)
    assert "vendor_wholesale_price" not in line
    admin_line = admin_client.get(f"/api/v1/routing/orders/{order.pk}/lines/").data[0]
    assert admin_line["vendor_wholesale_price"] == 5.0  # the price the order was accepted at


# ── CSV export and the monthly run ────────────────────────────────────────────

def test_invoice_csv_has_lines_adjustments_and_totals_in_cents(order, buyer_company, buyer_user, buyer_client, admin_client, cap_factory):
    grant(buyer_user, cap_factory, "invoicing.invoice.list", "invoicing.invoice.read")
    deliver(order.routed_suborders.get())
    refunded_return(order, quantity=1, refunded="5.00", ran="RAN-CSV")
    invoice = generate(admin_client, buyer_company)
    # A buyer does not get a draft; once issued it downloads its own document.
    assert buyer_client.get(f"{INVOICES}{invoice.data['id']}/export-csv/").status_code == 404
    assert issue(admin_client, invoice.data["id"]).status_code == 200
    response = buyer_client.get(f"{INVOICES}{invoice.data['id']}/export-csv/")
    assert response.status_code == 200 and response["Content-Type"] == "text/csv"
    import csv
    rows = list(csv.reader(io.StringIO(response.content.decode())))
    assert rows[0][0] == "Invoice Number" and len(rows) == 7  # header, line, adjustment, four totals
    assert rows[1][0] == "1000" and rows[1][7] == "Line" and rows[1][13:16] == ["2", "7.8000", "15.60"]
    assert rows[2][7] == "Adjustment (refund)" and rows[2][15] == "-7.80"
    assert [(row[7], row[15]) for row in rows[3:]] == [
        ("Subtotal", "15.60"), ("Commission", "0.00"), ("Adjustments", "-7.80"), ("Total", "7.80")]
    assert "5.00" not in response.content.decode()  # never the vendor's price


def test_monthly_run_makes_a_draft_for_each_buyer_and_vendor_of_last_month(order, buyer_company, vendor_company,
                                                                         admin_client, buyer_client):
    start, end = generation.previous_month()
    deliver(order.routed_suborders.get(), on=end)
    assert buyer_client.post(f"{INVOICES}generate-month/", {}, format="json").status_code == 403

    response = admin_client.post(f"{INVOICES}generate-month/", {}, format="json")
    assert response.status_code == 200, response.data
    assert (response.data["period_start"], response.data["period_end"], response.data["created"]) == (
        start.isoformat(), end.isoformat(), 2)
    made = {row["company_id"]: row for row in response.data["results"] if row["outcome"] == "created"}
    assert set(made) == {str(buyer_company.id), str(vendor_company.id)}
    assert {invoice.status for invoice in Invoice.objects.all()} == {"draft"}
    assert Invoice.objects.filter(invoice_number__isnull=False).count() == 0

    # Running the month again bills nothing twice.
    again = admin_client.post(f"{INVOICES}generate-month/", {"month": start.strftime("%Y-%m")}, format="json")
    assert again.status_code == 200 and again.data["created"] == 0 and Invoice.objects.count() == 2
    # A month that has not ended is refused.
    current = date.today().strftime("%Y-%m")
    assert admin_client.post(f"{INVOICES}generate-month/", {"month": current}, format="json").status_code == 400


def test_previous_month_is_the_calendar_month_before():
    assert generation.previous_month(date(2026, 3, 1)) == (date(2026, 2, 1), date(2026, 2, 28))
    assert generation.previous_month(date(2027, 1, 15)) == (date(2026, 12, 1), date(2026, 12, 31))
