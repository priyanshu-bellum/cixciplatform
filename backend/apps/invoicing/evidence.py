"""Vendor evidence: a vendor's own invoices and credit memos, checked and compared with the
CIXCI statement (format approved by the CIXCI admin, 2026-12-10).

receive()  stores a batch exactly as sent (one per vendor, kind and submission reference).
process()  checks it and, when it is valid, compares every line with the statement.

A batch never changes a statement, a delivery, a refund or a payment. What it produces is
vendor documents, a result per line and exceptions that a CIXCI admin resolves.
"""
import csv
import hashlib
import io
import json
import re
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .generation import cents
from .models import (
    Invoice, InvoiceAdjustment, InvoiceLine, InvoiceStatus, InvoiceType, VendorEvidenceDocument, VendorEvidenceLine,
    VendorEvidenceSubmission, VendorReconciliationException,
)

SCHEMA_VERSION = "1.0"
MAX_LINES = 5000
MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_STORED_ERRORS = 500
ORDER_KEYS = ("suborder", "po_number", "buyer_order_number")
# A vendor line is compared only with a statement the vendor can read and that still stands.
NOT_COMPARED = (InvoiceStatus.DRAFT, InvoiceStatus.PENDING_VALIDATION, InvoiceStatus.VALIDATION_FAILED, InvoiceStatus.READY,
                InvoiceStatus.VOID, InvoiceStatus.SUPERSEDED)
# The statuses that move a statement toward payment; closed while an exception is open on it.
PAYMENT_STATUSES = (InvoiceStatus.ACKNOWLEDGED, InvoiceStatus.PARTIALLY_PAID, InvoiceStatus.PAID)

INVOICE_CSV_COLUMNS = ["submission_reference", "invoice_number", "invoice_date", "currency", "line_id", "buyer_order_number",
                       "sku", "quantity", "unit_price", "amount"]
CREDIT_MEMO_CSV_COLUMNS = ["submission_reference", "credit_memo_number", "credit_date", "currency", "line_id",
                           "original_invoice_number", "buyer_order_number", "sku", "quantity", "amount", "return_number", "reason"]
OPTIONAL_CSV_COLUMNS = ("po_number", "suborder", "upc", "delivered_date", "statement_id", "data_through")

# A CSV value that could not be read; its error is already recorded.
BAD = object()


class Rejected(Exception):
    """A batch that is not stored at all; ``detail`` and ``status`` go back to the caller."""

    def __init__(self, detail, status=400):
        super().__init__(detail)
        self.detail = detail
        self.status = status


# ─── Receiving ────────────────────────────────────────────────────────────────

def content_hash(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def receive(vendor_company_id, kind, payload, *, source="api", user_id=None):
    """Store a batch as sent. Returns (submission, created).

    The same reference with the same content is the first batch again; with different
    content it is refused.
    """
    if not isinstance(payload, dict):
        raise Rejected("Send one JSON object.")
    reference = payload.get("submission_reference")
    if not isinstance(reference, str) or not reference.strip() or len(reference.strip()) > 200:
        raise Rejected({"submission_reference": "Required: the vendor's own name for this batch, at most 200 characters."})
    reference = reference.strip()
    if _line_count(kind, payload) > MAX_LINES:
        raise Rejected(f"A batch holds at most {MAX_LINES} lines. Send a larger period in several batches.", status=413)

    digest = content_hash(payload)
    known = VendorEvidenceSubmission.objects.filter(
        vendor_company_reference=vendor_company_id, kind=kind, submission_reference=reference)
    existing = known.first()
    if existing is None:
        try:
            with transaction.atomic():
                return VendorEvidenceSubmission.objects.create(
                    vendor_company_reference=vendor_company_id, kind=kind, source=source, submission_reference=reference,
                    content_hash=digest, payload=payload, submitted_by=user_id), True
        except IntegrityError:
            existing = known.get()  # the same batch arrived twice at the same moment
    if existing.content_hash != digest:
        raise Rejected(
            f"submission_reference {reference} was already used for a batch with different content. "
            "Send changed content under a new submission_reference.", status=409)
    return existing, False


def _line_count(kind, payload):
    if "csv" in payload:
        return max(str(payload.get("csv") or "").count("\n") - 1, 0)
    documents = payload.get("invoices") if kind == VendorEvidenceSubmission.INVOICES else [payload]
    if not isinstance(documents, list):
        return 0
    return sum(len(item["lines"]) for item in documents if isinstance(item, dict) and isinstance(item.get("lines"), list))


def csv_payload(kind, raw, file_name="", statement_id=""):
    """The stored form of an uploaded CSV file. The reference is the one written in its first data row."""
    if len(raw) > MAX_CSV_BYTES:
        raise Rejected("The file is larger than 5 MB. Split it into several files.", status=413)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Rejected("Save the file as CSV (UTF-8) and upload it again.") from None
    rows = list(csv.DictReader(io.StringIO(text)))
    headers = [str(name or "").strip().lower() for name in (rows[0].keys() if rows else [])]
    if "submission_reference" not in headers:
        raise Rejected("The file needs a header row with a submission_reference column and at least one data row.")
    reference = ""
    for key, value in rows[0].items():
        if str(key or "").strip().lower() == "submission_reference":
            reference = str(value or "").strip()
    payload = {"submission_reference": reference, "csv": text, "file_name": str(file_name)[:200]}
    if statement_id:
        payload["statement_id"] = str(statement_id).strip()
    return payload


# ─── Checking ─────────────────────────────────────────────────────────────────

class Errors:
    def __init__(self):
        self.rows = []

    def add(self, field, message, document="", line="", row=None):
        entry = {"document_number": document, "line_id": line, "field": field, "message": message}
        if row is not None:
            entry["row"] = row
        self.rows.append(entry)


def _text(source, key, errors, where, required=True, limit=200):
    value = source.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            errors.add(key, "Required.", **where)
        return ""
    if not isinstance(value, str) or len(value.strip()) > limit:
        errors.add(key, f"Send a text of at most {limit} characters.", **where)
        return ""
    return value.strip()


def _whole(source, key, errors, where, minimum=0):
    value = source.get(key)
    if value is BAD:
        return None
    if value is None:
        errors.add(key, "Required.", **where)
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum or value > 10 ** 12:
        errors.add(key, "Send a whole number above zero." if minimum > 0 else "Send a whole number, zero or more.", **where)
        return None
    return value


def _day(source, key, errors, where, required=True):
    value = source.get(key)
    if value is None or value == "":
        if required:
            errors.add(key, "Required (YYYY-MM-DD).", **where)
        return None
    try:
        return date.fromisoformat(value) if isinstance(value, str) else _fail()
    except ValueError:
        errors.add(key, "Use the date format YYYY-MM-DD.", **where)
        return None


def _fail():
    raise ValueError


def _currency(source, errors, where):
    value = _text(source, "currency", errors, where, limit=3)
    if value and not re.fullmatch(r"[A-Za-z]{3}", value):
        errors.add("currency", "Send a three-letter currency code, for example USD.", **where)
        return ""
    return value.upper()


def _check_lines(document, number, errors, credit_memo):
    lines = document.get("lines")
    if not isinstance(lines, list) or not lines:
        errors.add("lines", "Send at least one line.", document=number)
        return [], None
    checked, seen, total = [], set(), 0
    for position, line in enumerate(lines, start=1):
        if not isinstance(line, dict):
            errors.add("lines", f"Line {position} is not an object.", document=number)
            total = None
            continue
        where = {"document": number, "line": line.get("line_id") if isinstance(line.get("line_id"), str) else "",
                 "row": line.get("_row")}
        before = len(errors.rows)
        line_id = _text(line, "line_id", errors, where)
        if line_id and line_id in seen:
            errors.add("line_id", "This line_id repeats inside the document.", **where)
        seen.add(line_id)
        kind = next((key for key in ORDER_KEYS if isinstance(line.get(key), str) and line[key].strip()), None)
        if kind is None:
            errors.add("po_number", "Send one of po_number, suborder or buyer_order_number.", **where)
        reference = _text(line, kind, errors, where) if kind else ""
        row = {
            "line_id": line_id, "order_reference_kind": kind or "", "order_reference": reference,
            "sku": _text(line, "sku", errors, where, limit=255), "upc": _text(line, "upc", errors, where, required=False, limit=255),
            "quantity": _whole(line, "quantity", errors, where, minimum=1),
            "amount_cents": _whole(line, "amount_cents", errors, where),
        }
        if credit_memo:
            row["unit_price_cents"] = None
            row["delivered_date"] = None
            row["original_invoice_number"] = _text(line, "original_invoice_number", errors, where, required=False, limit=100)
            row["return_number"] = _text(line, "return_number", errors, where, required=False, limit=255)
            row["reason"] = _text(line, "reason", errors, where, required=False, limit=500)
        else:
            row["unit_price_cents"] = _whole(line, "unit_price_cents", errors, where)
            row["delivered_date"] = _day(line, "delivered_date", errors, where, required=False)
            if None not in (row["quantity"], row["unit_price_cents"], row["amount_cents"]) and (
                    row["amount_cents"] != row["quantity"] * row["unit_price_cents"]):
                errors.add("amount_cents", "The line amount must equal quantity x unit price.", **where)
        if len(errors.rows) > before or line.get("amount_cents") is BAD or line.get("unit_price_cents") is BAD:
            total = None
        elif total is not None:
            total += row["amount_cents"]
        checked.append(row)
    return checked, total


def check(submission):
    """(documents, errors, statement, data_through) of a stored batch. Nothing is written."""
    errors = Errors()
    payload = submission.payload
    credit_memo = submission.kind == VendorEvidenceSubmission.CREDIT_MEMOS
    if "csv" in payload:
        payload = _csv_to_batch(payload, credit_memo, errors)
        raw_documents = payload["documents"]
    else:
        if payload.get("schema_version") != SCHEMA_VERSION:
            errors.add("schema_version", f'Send schema_version "{SCHEMA_VERSION}".')
        raw_documents = [payload] if credit_memo else payload.get("invoices")
        if not isinstance(raw_documents, list) or not raw_documents:
            errors.add("invoices", "Send at least one invoice.")
            raw_documents = []

    statement = None
    statement_id = payload.get("statement_id")
    if statement_id not in (None, ""):
        try:
            statement = _statements(submission.vendor_company_reference).filter(pk=uuid.UUID(str(statement_id))).first()
        except ValueError:
            statement = None
        if statement is None:
            errors.add("statement_id", "No statement of this vendor has this id.")
    data_through = _day(payload, "data_through", errors, {}, required=False)

    number_key, date_key = ("credit_memo_number", "credit_date") if credit_memo else ("invoice_number", "invoice_date")
    documents, numbers = [], set()
    for position, document in enumerate(raw_documents, start=1):
        if not isinstance(document, dict):
            errors.add("invoices", f"Entry {position} is not an object.")
            continue
        shown = document.get(number_key) if isinstance(document.get(number_key), str) else ""
        where = {"document": shown, "row": document.get("_row")}
        number = _text(document, number_key, errors, where, limit=100)
        if number and number in numbers:
            errors.add(number_key, "This number repeats inside the batch.", **where)
        numbers.add(number)
        row = {"number": number, "document_date": _day(document, date_key, errors, where),
               "currency": _currency(document, errors, where)}
        row["total_cents"] = _whole(document, "total_cents", errors, where)
        row["lines"], total = _check_lines(document, shown, errors, credit_memo)
        if total is not None and row["total_cents"] is not None and total != row["total_cents"]:
            errors.add("total_cents", "The total must equal the sum of the line amounts.", **where)
        documents.append(row)
    return documents, errors.rows, statement, data_through


def _money(text, errors, column, where):
    """Dollars with at most two decimals, as written in a CSV file, to whole cents."""
    try:
        value = Decimal(str(text or "").strip().replace(",", ""))
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite() or value < 0 or value != value.quantize(Decimal("0.01")):
        errors.add(column, "Write the amount in dollars with two decimals, for example 5.00.", **where)
        return BAD
    return int(value * 100)


def _csv_to_batch(payload, credit_memo, errors):
    """A CSV file in the shape of an API batch. One row is one line; rows with the same
    document number are one document, whose total is the sum of its rows."""
    number_key, date_key = ("credit_memo_number", "credit_date") if credit_memo else ("invoice_number", "invoice_date")
    required = CREDIT_MEMO_CSV_COLUMNS if credit_memo else INVOICE_CSV_COLUMNS
    reader = csv.DictReader(io.StringIO(payload["csv"]))
    headers = [str(name or "").strip().lower() for name in (reader.fieldnames or [])]
    batch = {"statement_id": payload.get("statement_id"), "documents": []}
    missing = [name for name in required if name not in headers
               and name not in ("buyer_order_number", "original_invoice_number", "return_number", "reason")]
    if not any(name in headers for name in ORDER_KEYS):
        missing.append("buyer_order_number")
    if missing:
        errors.add("file", "Missing columns: " + ", ".join(missing) + ".")
        return batch
    documents = {}
    for number, raw in enumerate(reader, start=2):
        row = {str(key or "").strip().lower(): str(value or "").strip() for key, value in raw.items() if key is not None}
        if not any(row.values()):
            continue
        where = {"document": row.get(number_key, ""), "line": row.get("line_id", ""), "row": number}
        if row.get("submission_reference") != payload["submission_reference"]:
            errors.add("submission_reference", "Every row of one file carries the same submission_reference.", **where)
        for key in ("statement_id", "data_through"):
            if row.get(key) and not batch.get(key):
                batch[key] = row[key]
        document = documents.setdefault(row.get(number_key, ""), {
            number_key: row.get(number_key, ""), date_key: row.get(date_key, ""), "currency": row.get("currency", ""),
            "lines": [], "_row": number})
        if (row.get(date_key, ""), row.get("currency", "").upper()) != (document[date_key], document["currency"].upper()):
            errors.add(date_key, "The date and currency are the same on every row of one document.", **where)
        line = {key: row.get(key, "") for key in ("line_id", "sku", "upc", "delivered_date", "original_invoice_number",
                                                  "return_number", "reason", *ORDER_KEYS)}
        line["_row"] = number
        try:
            line["quantity"] = int(row.get("quantity", ""))
        except ValueError:
            errors.add("quantity", "Send a whole number above zero.", **where)
            line["quantity"] = BAD
        line["amount_cents"] = _money(row.get("amount"), errors, "amount", where)
        if not credit_memo:
            line["unit_price_cents"] = _money(row.get("unit_price"), errors, "unit_price", where)
        document["lines"].append(line)
    for document in documents.values():
        amounts = [line["amount_cents"] for line in document["lines"]]
        document["total_cents"] = BAD if BAD in amounts else sum(amounts)
    batch["documents"] = list(documents.values())
    if not batch["documents"]:
        errors.add("file", "The file has no data rows.")
    return batch


# ─── Comparing ────────────────────────────────────────────────────────────────

def _statements(vendor_company_id):
    return Invoice.objects.filter(
        invoice_type=InvoiceType.VENDOR_STATEMENT, counterparty_reference=vendor_company_id,
        company_scope_reference=vendor_company_id).exclude(status__in=NOT_COMPARED)


def _order_filter(vendor_company_id, kind, value):
    """Which statement lines an order reference points to; None when it points to nothing."""
    if kind == "buyer_order_number":
        return Q(buyer_order_number=value)
    if kind == "suborder":
        try:
            return Q(source_suborder_reference=uuid.UUID(value))
        except ValueError:
            return None
    from apps.integration.commerce_models import SupplierOrderDispatch
    sent = list(SupplierOrderDispatch.objects.filter(
        po_number=value, vendor_company_id=vendor_company_id).values_list("suborder_id", flat=True))
    if sent:
        return Q(source_suborder_reference__in=sent)
    # The two PO number forms CIXCI sends: CX-<suborder> and CX-<order>-<first 8 of the vendor id>.
    found = re.fullmatch(r"CX-([0-9a-fA-F-]{36})(?:-[0-9a-fA-F]{8})?", value)
    if not found:
        return None
    try:
        reference = uuid.UUID(found.group(1))
    except ValueError:
        return None
    return Q(source_suborder_reference=reference) | Q(source_order_reference=reference)


def _to_cents(amount):
    return int(cents(amount) * 100)


def _price_cents(amount):
    """A CIXCI unit price in cents; a price with a part of a cent keeps it (500.25)."""
    value = (Decimal(amount) * 100).normalize()
    return format(value, "f")


class _Matcher:
    def __init__(self, submission):
        self.submission = submission
        self.vendor = submission.vendor_company_reference
        self.lines = InvoiceLine.objects.select_related("invoice").filter(invoice__in=_statements(self.vendor))
        if submission.statement_id:
            self.lines = self.lines.filter(invoice_id=submission.statement_id)

    def exception(self, kind, line, *, statement_line=None, statement=None, vendor_value="", cixci_value="", detail=""):
        VendorReconciliationException.objects.create(
            submission=self.submission, evidence_line=line, vendor_company_reference=self.vendor, kind=kind,
            statement=statement or (statement_line.invoice if statement_line else None) or self.submission.statement,
            statement_line=statement_line, order_reference=line.order_reference if line else "",
            sku=(line.sku if line else "") or (statement_line.sku if statement_line else ""),
            vendor_value=str(vendor_value), cixci_value=str(cixci_value), detail=detail)

    def candidates(self, line):
        where = _order_filter(self.vendor, line.order_reference_kind, line.order_reference)
        if where is None:
            return []
        return list(self.lines.filter(where, sku__iexact=line.sku).order_by("created_at")[:3])

    def others(self, line, **link):
        return VendorEvidenceLine.objects.filter(
            document__vendor_company_reference=self.vendor, document__kind=line.document.kind, document__is_current=True,
            result__in=("matched", "mismatch", "credit_mismatch"), **link).exclude(pk=line.pk).exists()

    def invoice_line(self, line):
        found = self.candidates(line)
        if not found:
            line.result = "missing_in_cixci"
            self.exception("missing_in_cixci", line, vendor_value=line.amount_cents,
                           detail="No delivered CIXCI statement line for this order reference and SKU.")
            return
        if len(found) > 1:
            line.result = "review_required"
            self.exception("review_required", line, statement=found[0].invoice if self.submission.statement_id else None,
                           detail="The order reference and SKU fit more than one statement line.")
            return
        ours = found[0]
        line.statement_line = ours
        if self.others(line, statement_line=ours):
            line.result = "duplicate"
            self.exception("duplicate", line, statement_line=ours, vendor_value=line.amount_cents,
                           cixci_value=_to_cents(ours.line_total), detail="This order and SKU are already on another vendor invoice line.")
            return
        differences = [
            ("quantity_mismatch", line.quantity, ours.quantity, line.quantity != ours.quantity),
            ("price_mismatch", line.unit_price_cents, _price_cents(ours.unit_price_snapshot),
             Decimal(line.unit_price_cents) != Decimal(ours.unit_price_snapshot) * 100),
            ("amount_mismatch", line.amount_cents, _to_cents(ours.line_total), line.amount_cents != _to_cents(ours.line_total)),
            ("currency_mismatch", line.document.currency, ours.currency, line.document.currency != ours.currency.upper()),
        ]
        for kind, theirs, mine, differs in differences:
            if differs:
                self.exception(kind, line, statement_line=ours, vendor_value=theirs, cixci_value=mine)
        line.result = "mismatch" if any(row[3] for row in differences) else "matched"
        # The vendor has now invoiced this line: an earlier "not invoiced" note on it is over.
        VendorReconciliationException.objects.filter(
            statement_line=ours, kind="missing_in_vendor_file", status=VendorReconciliationException.OPEN).update(
            status=VendorReconciliationException.RESOLVED, resolution="covered", resolved_at=timezone.now())

    def credit_line(self, line):
        """A credit memo line against the refund adjustment of that return on a statement."""
        found = self.candidates(line)
        adjustments = InvoiceAdjustment.objects.select_related("invoice").filter(
            invoice__in=_statements(self.vendor), adjustment_kind="refund", original_line__in=found)
        if line.return_number:
            from apps.fulfillment.models import ReturnRequest
            adjustments = adjustments.filter(
                evidence_reference__in=ReturnRequest.objects.filter(ran=line.return_number).values("pk"))
        adjustments = list(adjustments.order_by("created_at")[:3])
        if not adjustments:
            line.result = "credit_mismatch"
            self.exception("credit_mismatch", line, statement_line=found[0] if len(found) == 1 else None,
                           vendor_value=line.amount_cents,
                           detail="No return adjustment on a CIXCI statement to compare this credit with.")
            return
        if len(adjustments) > 1:
            line.result = "review_required"
            self.exception("review_required", line, statement=adjustments[0].invoice,
                           detail="More than one return adjustment fits this credit line. Send the return_number.")
            return
        ours = adjustments[0]
        line.statement_adjustment = ours
        line.statement_line = ours.original_line
        credited = _to_cents(-ours.amount)
        if self.others(line, statement_adjustment=ours):
            line.result = "duplicate"
            self.exception("duplicate", line, statement=ours.invoice, statement_line=ours.original_line,
                           vendor_value=line.amount_cents, cixci_value=credited,
                           detail="This return is already on another vendor credit memo line.")
        elif line.amount_cents != credited or line.document.currency != ours.currency.upper():
            line.result = "credit_mismatch"
            self.exception("credit_mismatch", line, statement=ours.invoice, statement_line=ours.original_line,
                           vendor_value=f"{line.amount_cents} {line.document.currency}", cixci_value=f"{credited} {ours.currency}")
        else:
            line.result = "matched"

    def not_invoiced(self):
        """Statement lines the vendor has not invoiced; only for a batch that names its statement."""
        covered = VendorEvidenceLine.objects.filter(
            document__vendor_company_reference=self.vendor, document__kind=VendorEvidenceDocument.INVOICE,
            document__is_current=True, statement_line__invoice_id=self.submission.statement_id).values("statement_line_id")
        noted = VendorReconciliationException.objects.filter(
            statement_id=self.submission.statement_id, kind="missing_in_vendor_file",
            status=VendorReconciliationException.OPEN).values("statement_line_id")
        for ours in self.lines.exclude(pk__in=covered).exclude(pk__in=noted):
            self.exception("missing_in_vendor_file", None, statement_line=ours, cixci_value=_to_cents(ours.line_total),
                           detail="This statement line is on no vendor invoice.")


def _store(submission, documents):
    """The checked documents as rows. An earlier version of a document number becomes history."""
    kind = VendorEvidenceDocument.CREDIT_MEMO if submission.kind == VendorEvidenceSubmission.CREDIT_MEMOS else VendorEvidenceDocument.INVOICE
    stored = []
    for item in documents:
        earlier = VendorEvidenceDocument.objects.filter(
            vendor_company_reference=submission.vendor_company_reference, kind=kind, number=item["number"])
        version = earlier.count() + 1
        current = list(earlier.filter(is_current=True).values_list("pk", flat=True))
        if current:
            VendorReconciliationException.objects.filter(
                evidence_line__document_id__in=current, status=VendorReconciliationException.OPEN).update(
                status=VendorReconciliationException.RESOLVED, resolution="superseded", resolved_at=timezone.now())
            earlier.filter(pk__in=current).update(is_current=False)
        document = VendorEvidenceDocument.objects.create(
            submission=submission, vendor_company_reference=submission.vendor_company_reference, kind=kind,
            number=item["number"], document_date=item["document_date"], currency=item["currency"],
            total_cents=item["total_cents"], version=version)
        for line in item["lines"]:
            stored.append(VendorEvidenceLine.objects.create(document=document, **line))
    return stored


def process(submission_id):
    """Check a received batch and compare it. Safe to run again: a finished batch is left alone."""
    submission = VendorEvidenceSubmission.objects.get(pk=submission_id)
    if submission.status in (VendorEvidenceSubmission.COMPLETE, VendorEvidenceSubmission.VALIDATION_FAILED):
        return submission

    def move(status, **values):
        VendorEvidenceSubmission.objects.filter(pk=submission.pk).update(status=status, **values)
        submission.status = status
        for name, value in values.items():
            setattr(submission, name, value)

    move(VendorEvidenceSubmission.VALIDATING)
    documents, errors, statement, data_through = check(submission)
    counts = {"document_count": len(documents), "line_count": sum(len(item["lines"]) for item in documents)}
    if errors:
        move(VendorEvidenceSubmission.VALIDATION_FAILED, errors=errors[:MAX_STORED_ERRORS], completed_at=timezone.now(), **counts)
        return submission
    move(VendorEvidenceSubmission.MATCHING, statement=statement, data_through=data_through, **counts)
    with transaction.atomic():
        matcher = _Matcher(submission)
        for line in _store(submission, documents):
            if submission.kind == VendorEvidenceSubmission.CREDIT_MEMOS:
                matcher.credit_line(line)
            else:
                matcher.invoice_line(line)
            line.save(update_fields=["result", "statement_line", "statement_adjustment"])
        if submission.statement_id and submission.kind == VendorEvidenceSubmission.INVOICES:
            matcher.not_invoiced()
        move(VendorEvidenceSubmission.COMPLETE, completed_at=timezone.now())
    return submission


def enqueue(submission_id):
    """Hand a stored batch to the background worker; without a worker it is processed here."""
    from .tasks import process_vendor_evidence
    try:
        process_vendor_evidence.delay(str(submission_id))
    except Exception:  # the queue is unreachable: the batch must not stay unprocessed
        import logging
        logging.getLogger(__name__).exception("Vendor evidence %s could not be queued; processing it in the request.", submission_id)
        process(submission_id)


# ─── Reading ──────────────────────────────────────────────────────────────────

def summary(submission):
    """The counts of one comparison."""
    lines = VendorEvidenceLine.objects.filter(document__submission=submission)
    results = {}
    for result in lines.values_list("result", flat=True):
        results[result] = results.get(result, 0) + 1
    exceptions = submission.exceptions.all()
    return {
        "lines_compared": sum(results.values()),
        "matched": results.get("matched", 0),
        "mismatched": results.get("mismatch", 0) + results.get("credit_mismatch", 0),
        "missing_in_cixci": results.get("missing_in_cixci", 0),
        "missing_in_vendor_file": exceptions.filter(kind="missing_in_vendor_file").count(),
        "duplicate": results.get("duplicate", 0),
        "review_required": results.get("review_required", 0),
        "open_exceptions": exceptions.filter(status=VendorReconciliationException.OPEN).count(),
    }


def open_exceptions(statement):
    return VendorReconciliationException.objects.filter(statement=statement, status=VendorReconciliationException.OPEN)


def payment_blocked(invoice, new_status):
    """Why a statement cannot move toward payment now, or None."""
    if invoice.invoice_type != InvoiceType.VENDOR_STATEMENT or new_status not in PAYMENT_STATUSES:
        return None
    count = open_exceptions(invoice).count()
    if not count:
        return None
    return (f"This statement has {count} open difference(s) with the vendor's invoices. "
            "A CIXCI admin resolves them before the statement moves toward payment.")
