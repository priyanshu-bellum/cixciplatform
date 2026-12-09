"""Vendor evidence (TASK-071; format approved by the CIXCI admin, 2026-12-10): a vendor sends
its own invoices and credit memos by API or CSV; CIXCI compares each line with the statement
line of the same order and SKU, lists the differences, and keeps a statement with an open
difference from moving toward payment until a CIXCI admin resolves it."""
import io
import re
import secrets
from decimal import Decimal

import pytest

from apps.integration.models import CompanyAPIKey
from apps.invoicing.models import (
    InvoiceLine, VendorEvidenceDocument, VendorEvidenceLine, VendorEvidenceSubmission, VendorReconciliationException,
)
from tests.test_admin_followup_answers import order, refunded_return  # noqa: F401 (order is a fixture)
from tests.test_invoice_auto_generation import deliver, generate
from tests.test_vendor_finance_api import issue, second_vendor, statements  # noqa: F401 (fixtures)

pytestmark = pytest.mark.django_db

BASE = "/api/v1/vendor-finance/"
SUBMISSIONS = BASE + "reconciliation-submissions/"
CREDIT_MEMOS = BASE + "credit-memos/"
INVOICES = "/api/v1/invoicing/invoices/"
EXCEPTIONS = "/api/v1/invoicing/reconciliation-exceptions/"


def batch(reference="BATCH-1", number="INV-1", quantity=2, price=500, amount=None, order_number="TWO-VENDORS", sku="MINE-1", **extra):
    """The statement line of the ``statements`` fixture: 2 x MINE-1 at $5.00 on buyer order TWO-VENDORS."""
    amount = quantity * price if amount is None else amount
    line = {"line_id": f"{number}-1", "buyer_order_number": order_number, "sku": sku, "quantity": quantity,
            "unit_price_cents": price, "amount_cents": amount}
    line.update(extra.pop("line", {}))
    return {"schema_version": "1.0", "submission_reference": reference, **extra, "invoices": [
        {"invoice_number": number, "invoice_date": "2026-11-21", "currency": "USD", "total_cents": amount, "lines": [line]}]}


def send(client, payload, url=SUBMISSIONS):
    response = client.post(url, payload, format="json")
    assert response.status_code == 202, response.data
    assert response.data["status"] == "received"
    return client.get(f"{SUBMISSIONS}{response.data['id']}/").data


def kinds(submission_id):
    return sorted(VendorReconciliationException.objects.filter(submission_id=submission_id).values_list("kind", flat=True))


@pytest.fixture
def mine(statements, admin_client):
    issue(admin_client, statements["mine"])
    issue(admin_client, statements["theirs"])
    return statements["mine"]


def test_a_matching_invoice_is_matched_and_a_repeat_stores_nothing_twice(mine, vendor_client):
    done = send(vendor_client, batch())
    assert (done["status"], done["document_count"], done["line_count"], done["errors"]) == ("complete", 1, 1, [])
    result = vendor_client.get(f"{BASE}reconciliations/{done['reconciliation_id']}/").data
    assert (result["lines_compared"], result["matched"], result["mismatched"], result["open_exceptions"]) == (1, 1, 0, 0)
    assert kinds(done["id"]) == []
    assert vendor_client.get(f"{BASE}reconciliations/{done['id']}/exceptions/").data["results"] == []

    again = vendor_client.post(SUBMISSIONS, batch(), format="json")
    assert again.status_code == 200 and again.data["id"] == done["id"]
    changed = vendor_client.post(SUBMISSIONS, batch(quantity=1), format="json")
    assert changed.status_code == 409
    assert VendorEvidenceSubmission.objects.count() == 1 and VendorEvidenceDocument.objects.count() == 1


def test_differences_are_listed_and_hold_the_statement_until_an_admin_resolves_them(mine, vendor_client, admin_client):
    before = InvoiceLine.objects.filter(invoice=mine).values_list("quantity", "unit_price_snapshot", "line_total").get()
    done = send(vendor_client, batch(quantity=3, price=400))
    assert kinds(done["id"]) == ["amount_mismatch", "price_mismatch", "quantity_mismatch"]
    listed = vendor_client.get(f"{BASE}reconciliations/{done['id']}/exceptions/").data
    listed = listed.get("results", listed) if isinstance(listed, dict) else listed
    by_kind = {row["kind"]: row for row in listed}
    assert (by_kind["quantity_mismatch"]["vendor_value"], by_kind["quantity_mismatch"]["cixci_value"]) == ("3", "2")
    assert (by_kind["price_mismatch"]["vendor_value"], by_kind["price_mismatch"]["cixci_value"]) == ("400", "500")
    assert (by_kind["amount_mismatch"]["vendor_value"], by_kind["amount_mismatch"]["cixci_value"]) == ("1200", "1000")
    assert all(row["status"] == "open" and row["statement_id"] == str(mine.pk) for row in listed)
    assert not re.search(r"(?<![\d.:])7\.80*(?!\d)", str(listed))  # never the buyer's price
    # The CIXCI statement line is not changed by what the vendor sent.
    assert InvoiceLine.objects.filter(invoice=mine).values_list("quantity", "unit_price_snapshot", "line_total").get() == before

    move = lambda status: admin_client.post(f"{INVOICES}{mine.pk}/transition/", {"status": status}, format="json")
    assert move("sent").status_code == 200
    held = move("acknowledged")
    assert held.status_code == 400 and "3 open difference" in held.data["error"]

    admin_list = admin_client.get(EXCEPTIONS, {"statement": str(mine.pk), "status": "open"})
    assert admin_list.status_code == 200 and len(admin_list.data["results"]) == 3
    first = admin_list.data["results"][0]["id"]
    assert vendor_client.post(f"{EXCEPTIONS}{first}/resolve/", {"note": "fine"}, format="json").status_code == 403
    assert admin_client.post(f"{EXCEPTIONS}{first}/resolve/", {}, format="json").status_code == 400  # a note is required
    for row in admin_list.data["results"]:
        resolved = admin_client.post(f"{EXCEPTIONS}{row['id']}/resolve/", {"note": "Vendor corrected its invoice."}, format="json")
        assert resolved.status_code == 200 and resolved.data["status"] == "resolved"
    assert move("acknowledged").status_code == 200


def test_a_batch_that_fails_the_check_stores_no_documents_and_names_each_error(mine, vendor_client):
    payload = batch(amount=999)                      # amount is not quantity x unit price
    payload["invoices"][0]["total_cents"] = 1000     # and the total is not the sum of the lines
    payload["invoices"].append({"invoice_number": "INV-2", "invoice_date": "21/11/2026", "currency": "USD", "total_cents": 500,
                                "lines": [{"line_id": "INV-2-1", "sku": "MINE-1", "quantity": 0, "unit_price_cents": 500, "amount_cents": 500}]})
    done = send(vendor_client, payload)
    assert done["status"] == "validation_failed" and "reconciliation_id" not in done
    found = {(row["document_number"], row["field"]) for row in done["errors"]}
    assert {("INV-1", "amount_cents"), ("INV-2", "invoice_date"), ("INV-2", "po_number"), ("INV-2", "quantity")} <= found
    assert VendorEvidenceDocument.objects.count() == 0 and VendorReconciliationException.objects.count() == 0
    assert vendor_client.get(f"{BASE}reconciliations/{done['id']}/").status_code == 404


def test_lines_missing_on_either_side(mine, vendor_client):
    unknown = send(vendor_client, batch(order_number="NOT-AN-ORDER", statement_id=str(mine.pk)))
    assert kinds(unknown["id"]) == ["missing_in_cixci", "missing_in_vendor_file"]
    summary = vendor_client.get(f"{BASE}reconciliations/{unknown['id']}/").data
    assert (summary["missing_in_cixci"], summary["missing_in_vendor_file"], summary["open_exceptions"]) == (1, 1, 2)
    # Once the vendor invoices the statement line, the "not invoiced" note on it is over.
    send(vendor_client, batch(reference="BATCH-2", number="INV-2", statement_id=str(mine.pk)))
    note = VendorReconciliationException.objects.get(kind="missing_in_vendor_file")
    assert (note.status, note.resolution) == ("resolved", "covered")
    assert VendorReconciliationException.objects.filter(kind="missing_in_vendor_file").count() == 1


def test_the_same_order_and_sku_on_two_invoices_is_a_duplicate(mine, vendor_client):
    send(vendor_client, batch())
    second = send(vendor_client, batch(reference="BATCH-2", number="INV-2"))
    assert kinds(second["id"]) == ["duplicate"]


def test_a_corrected_invoice_replaces_the_earlier_version(mine, vendor_client, admin_client):
    wrong = send(vendor_client, batch(quantity=3))
    assert kinds(wrong["id"]) == ["amount_mismatch", "quantity_mismatch"]
    right = send(vendor_client, batch(reference="BATCH-1-CORRECTED"))
    assert kinds(right["id"]) == []
    versions = list(VendorEvidenceDocument.objects.filter(number="INV-1").order_by("version").values_list("version", "is_current"))
    assert versions == [(1, False), (2, True)]
    assert set(VendorReconciliationException.objects.values_list("status", "resolution")) == {("resolved", "superseded")}
    for status in ("sent", "acknowledged"):
        assert admin_client.post(f"{INVOICES}{mine.pk}/transition/", {"status": status}, format="json").status_code == 200


def test_every_order_reference_form_finds_the_line(mine, vendor_client):
    line = InvoiceLine.objects.get(invoice=mine)
    forms = [{"suborder": str(line.source_suborder_reference)}, {"po_number": f"CX-{line.source_suborder_reference}"},
             {"po_number": f"CX-{line.source_order_reference}-{str(mine.counterparty_reference)[:8]}"}]
    for position, reference in enumerate(forms):
        payload = batch(reference=f"REF-{position}", number="INV-1")
        del payload["invoices"][0]["lines"][0]["buyer_order_number"]
        payload["invoices"][0]["lines"][0].update(reference)
        done = send(vendor_client, payload)
        assert done["status"] == "complete" and kinds(done["id"]) == [], reference
        assert VendorEvidenceLine.objects.get(document__submission_id=done["id"]).result == "matched"


def test_a_vendor_reaches_only_its_own_evidence(mine, vendor_client, second_vendor, buyer_client, api_client):
    done = send(vendor_client, batch())
    other = second_vendor["client"]
    for url in (f"{SUBMISSIONS}{done['id']}/", f"{BASE}reconciliations/{done['id']}/", f"{BASE}reconciliations/{done['id']}/exceptions/"):
        assert other.get(url).status_code == 404, url
    assert other.get(SUBMISSIONS).data["results"] == []
    # Another vendor naming my order and SKU is compared with its own statements only.
    theirs = send(other, batch())
    assert kinds(theirs["id"]) == ["missing_in_cixci"]
    named = other.post(SUBMISSIONS, batch(reference="BATCH-3", statement_id=str(mine.pk)), format="json")
    assert other.get(f"{SUBMISSIONS}{named.data['id']}/").data["errors"][0]["field"] == "statement_id"
    assert buyer_client.post(SUBMISSIONS, batch(reference="B"), format="json").status_code == 403
    assert buyer_client.get(SUBMISSIONS).status_code == 403
    assert buyer_client.get(EXCEPTIONS).status_code == 403
    assert api_client.post(SUBMISSIONS, batch(reference="C"), format="json").status_code in (401, 403)


def test_an_api_key_needs_the_finance_permission_for_each_action(mine, vendor_user, vendor_company, client):
    def key(*permissions):
        return CompanyAPIKey.objects.create(company_scope_reference=vendor_company.id, label="Finance",
                                            token=f"cixci_key_{secrets.token_hex(24)}", finance_permissions=list(permissions)).token

    def post(token, url, body):
        return client.post(url, body, content_type="application/json", HTTP_X_API_KEY=token)

    statement = f"{BASE}statements/{mine.pk}/"
    reader = key("finance:read")
    assert client.get(statement, HTTP_X_API_KEY=reader).status_code == 200
    assert post(reader, SUBMISSIONS, batch()).status_code == 403
    assert post(reader, f"{statement}responses/", {"response": "confirmed"}).status_code == 403

    sender = key("finance:submit")
    sent = post(sender, SUBMISSIONS, batch())
    assert sent.status_code == 202, sent.content
    assert client.get(f"{SUBMISSIONS}{sent.json()['id']}/", HTTP_X_API_KEY=sender).status_code == 403
    assert client.get(statement, HTTP_X_API_KEY=sender).status_code == 403
    assert client.get(f"{SUBMISSIONS}{sent.json()['id']}/", HTTP_X_API_KEY=reader).json()["status"] == "complete"

    assert post(key("finance:dispute"), f"{statement}responses/", {"response": "confirmed"}).status_code == 201
    # A key made without a choice has all three, as keys made before this change.
    plain = CompanyAPIKey.objects.create(company_scope_reference=vendor_company.id, label="All", token=f"cixci_key_{secrets.token_hex(24)}")
    assert plain.finance_permissions == ["finance:read", "finance:submit", "finance:dispute"]


def test_admin_sets_the_finance_permissions_of_a_key(vendor_company, admin_client):
    made = admin_client.post("/api/v1/integration/api-keys/", {
        "company_scope_reference": str(vendor_company.id), "label": "Read only", "finance_permissions": ["finance:read"]}, format="json")
    assert made.status_code == 201, made.data
    assert made.data["finance_permissions"] == ["finance:read"]
    refused = admin_client.patch(f"/api/v1/integration/api-keys/{made.data['id']}/", {"finance_permissions": ["finance:pay"]}, format="json")
    assert refused.status_code == 400


def upload(client, url, text, **fields):
    file = io.BytesIO(text.encode("utf-8"))
    file.name = "evidence.csv"
    return client.post(url, {"file": file, **fields}, format="multipart")


def test_a_csv_file_gives_the_same_result_as_the_api(mine, vendor_client):
    header = "submission_reference,invoice_number,invoice_date,currency,line_id,buyer_order_number,sku,quantity,unit_price,amount\n"
    good = upload(vendor_client, f"{SUBMISSIONS}csv/", header + "CSV-1,INV-1,2026-11-21,USD,INV-1-1,TWO-VENDORS,MINE-1,2,5.00,10.00\n",
                  statement_id=str(mine.pk))
    assert good.status_code == 202, good.data
    done = vendor_client.get(f"{SUBMISSIONS}{good.data['id']}/").data
    assert (done["status"], done["source"], done["statement_id"], kinds(done["id"])) == ("complete", "csv", str(mine.pk), [])
    line = VendorEvidenceLine.objects.get()
    assert (line.unit_price_cents, line.amount_cents, line.result, line.document.total_cents) == (500, 1000, "matched", 1000)

    bad = upload(vendor_client, f"{SUBMISSIONS}csv/", header + "CSV-2,INV-2,2026-11-21,USD,INV-2-1,TWO-VENDORS,MINE-1,two,5.001,10.00\n")
    failed = vendor_client.get(f"{SUBMISSIONS}{bad.data['id']}/").data
    assert failed["status"] == "validation_failed"
    assert {(row["row"], row["field"]) for row in failed["errors"]} == {(2, "quantity"), (2, "unit_price")}
    assert upload(vendor_client, f"{SUBMISSIONS}csv/", "invoice_number,sku\nINV-3,MINE-1\n").status_code == 400


def test_a_credit_memo_is_compared_with_the_return_adjustment(order, vendor_company, vendor_client, admin_client):
    deliver(order.routed_suborders.get())
    refunded_return(order, quantity=1, refunded="5.00", ran="RAN-1")
    statement = generate(admin_client, vendor_company, "vendor_statement")
    for status in ("ready",):
        assert admin_client.post(f"{INVOICES}{statement.data['id']}/transition/", {"status": status}, format="json").status_code == 200
    assert admin_client.post(f"{INVOICES}{statement.data['id']}/issue/").status_code == 200

    def memo(reference, number, amount, **line):
        return {"schema_version": "1.0", "submission_reference": reference, "credit_memo_number": number, "credit_date": "2026-12-02",
                "currency": "USD", "total_cents": amount, "lines": [{
                    "line_id": f"{number}-1", "buyer_order_number": "RETURNS-1", "sku": "RET-1", "quantity": 1, "amount_cents": amount,
                    "return_number": "RAN-1", "reason": "Customer return", **line}]}

    matched = send(vendor_client, memo("CM-A", "CM-1", 500), CREDIT_MEMOS)
    assert (matched["kind"], matched["status"], kinds(matched["id"])) == ("credit_memos", "complete", [])
    assert VendorEvidenceLine.objects.get(document__number="CM-1").statement_adjustment is not None

    different = send(vendor_client, memo("CM-B", "CM-2", 400, return_number=""), CREDIT_MEMOS)
    assert kinds(different["id"]) == ["duplicate"]  # the return is already on CM-1
    corrected = send(vendor_client, memo("CM-C", "CM-1", 400), CREDIT_MEMOS)
    difference = VendorReconciliationException.objects.get(submission_id=corrected["id"])
    assert (difference.kind, difference.vendor_value, difference.cixci_value) == ("credit_mismatch", "400 USD", "500 USD")
    assert str(difference.statement_id) == statement.data["id"]
    nothing = send(vendor_client, memo("CM-D", "CM-9", 500, buyer_order_number="NOT-AN-ORDER", return_number=""), CREDIT_MEMOS)
    assert kinds(nothing["id"]) == ["credit_mismatch"]
    # A credit memo creates no refund or credit by itself.
    assert Decimal(admin_client.get(f"{INVOICES}{statement.data['id']}/").data["adjustment_total"]) == Decimal("-5")


def test_credit_memos_come_as_a_csv_file_too(order, vendor_company, vendor_client, admin_client):
    deliver(order.routed_suborders.get())
    refunded_return(order, quantity=1, refunded="5.00", ran="RAN-1")
    statement = generate(admin_client, vendor_company, "vendor_statement")
    assert admin_client.post(f"{INVOICES}{statement.data['id']}/transition/", {"status": "ready"}, format="json").status_code == 200
    assert admin_client.post(f"{INVOICES}{statement.data['id']}/issue/").status_code == 200
    text = ("submission_reference,credit_memo_number,credit_date,currency,line_id,original_invoice_number,buyer_order_number,sku,"
            "quantity,amount,return_number,reason\n"
            "CM-CSV-1,CM-1,2026-12-02,USD,CM-1-1,INV-1,RETURNS-1,RET-1,1,5.00,RAN-1,Customer return\n")
    sent = upload(vendor_client, f"{CREDIT_MEMOS}csv/", text)
    assert sent.status_code == 202, sent.data
    done = vendor_client.get(f"{SUBMISSIONS}{sent.data['id']}/").data
    assert (done["kind"], done["status"], kinds(done["id"])) == ("credit_memos", "complete", [])
    line = VendorEvidenceLine.objects.get()
    assert (line.amount_cents, line.return_number, line.original_invoice_number, line.result) == (500, "RAN-1", "INV-1", "matched")
