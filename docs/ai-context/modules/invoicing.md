# Invoicing and reconciliation records

Purpose: invoice runs/periods/lines, manual/from-order generation, adjustments,
exceptions and reconciliation evidence. Feature INV-001; complete payment
collection/settlement was not verified.

## Entry points, workflow and files

[api](../../../backend/apps/invoicing/api.py), [models](../../../backend/apps/invoicing/models.py).
Frontend [InvoicingPage](../../../frontend/src/pages/InvoicingPage.tsx).
API declares explicit INVOICE_TRANSITIONS and INVOICE_RUN_TRANSITIONS. Manual
generation validates input/date/line amounts then transactionally creates run,
period, invoice and lines. create_from_orders aggregates PO source lines, freezes
pricing references/totals and creates exceptions for unusable source values.
Adjustment/match records preserve downstream evidence rather than silently repricing
previously issued facts. Inspect action code for exact type/role/state validation.

## API, entities and dependencies

[API](../reference/api/invoicing.md): `/api/v1/invoicing/` runs, invoices (detail,
lines/adjustments/create-manual/create-from-orders actions), exceptions and
match-results. [Schema](../reference/schema/invoicing.md): InvoiceRun, InvoicePeriod,
Invoice, InvoiceLine, InvoiceAdjustment, InvoiceReport, InvoiceExceptionRecord,
VendorReconciliationUploadJob and VendorReconciliationMatchResult.
Dependencies: tenant/counterparty, PO/order lines, effective price snapshots,
fulfillment/returns and audit. Provider finance mirror records are a separate
integration context, not proof of automatic reconciliation/settlement.

## Rules, security, tests and precautions

BR-INV-001, BR-PRC-001, BR-PRO-001, BR-TEN-001. Preserve Decimal precision,
idempotency/source references, role-specific visibility and issued-state history.
Model immutability is not a database trigger; follow service/transition paths.
No dedicated new runtime issue was verified here; PO source defects and undefined
currency/rounding policy remain downstream risks.

TASK-062: buyers and vendors see an invoice or statement only from status issued onward; a reconciliation job is created
only on vendor documents and always carries the document's vendor; exception resolve is audited.

TASK-060/061 (BR-INV-003): [generation](../../../backend/apps/invoicing/generation.py) builds a draft buyer invoice or
vendor statement from delivered accepted order lines (one invoice line per order line, with order, suborder, SKU,
delivered date, price snapshot and handoff references); `create-from-orders` and its preview call it and are admin-only.
Orders without accepted lines are reported as `eligibility_failed` exceptions, not billed. Purchase orders are no longer
an invoice source. [vendor_finance](../../../backend/apps/invoicing/vendor_finance.py) serves
`/api/v1/vendor-finance/statements/` to the owning vendor (issued statements only) and records confirm/dispute answers
in append-only `VendorStatementResponse`. Tests:
[vendor finance](../../../backend/tests/test_vendor_finance_api.py).

TASK-058 (BR-INV-002): create-from-orders and its preview bill each order line at its
Buyer Wholesale snapshot (`unit_price_snapshot`), total = price x quantity, one invoice
line per product and price; a line without that price becomes a
missing_pricing_evidence exception. The purchase order line's MSRP-based `line_total`
is no longer read by invoicing.

TASK-056: an invoice is editable and deletable only as a draft (afterwards only the
status moves); issuing by any path needs `invoicing.invoice.issue`; update, delete,
issue and status change write audit records; a match result must target the caller's
own reconciliation job and a line of the reconciled invoice. Gaps against the client
documents are listed in TASK-055.

Tests: [access fixes](../../../backend/tests/test_finance_access_fixes.py),
[auto generation](../../../backend/tests/test_invoice_auto_generation.py),
[immutability](../../../backend/tests/test_models_immutable.py),
[buyer data specification](../../../backend/tests/test_buyer_data_integration_spec.py).
Before financial changes, trace displayed totals, PO MSRP fallback, price snapshots,
delivered/returned quantities, counterparty scope and adjustment behavior.

TASK-066 (BR-INV-004, BR-INV-005): document amounts are cents (`generation.cents`, half up per line; unit prices keep
4 places). `numbering.issue` is the only way a document becomes issued: it locks the row, sets the issue time and takes the
next number of the shared series (`InvoiceNumberSequence`, from 1000); `invoice_number` is read-only in every serializer.
`generation.return_adjustments` adds an `InvoiceAdjustment` (kind refund, plus commission_correction on a vendor statement
with a vendor commission) for each fully refunded return whose delivered line is billed in the same run or on an earlier
live document; `evidence_reference` is the return id and is what stops a second adjustment on the same side. A document may
hold only adjustments (negative total). Partial refunds, unmatched returns and over-quantity returns become non-blocking
exception records and are not adjusted. Vendor Financial API: `statements/{id}/adjustments/`, `invoice_number`, amounts
with 2 places. Tests: [follow-up answers](../../../backend/tests/test_admin_followup_answers.py).

TASK-067 (BR-INV-006): `invoices/{id}/export-csv/` (lines, adjustments, four total rows; same visibility as reading the
document; audited `invoicing.invoice.exported`) and `invoices/generate-month/` (`generation.generate_month`, each company
in its own transaction, `previous_month` in US Eastern; a month that has not ended is refused). UI: Download CSV in the
invoice drawer, Generate Last Month in the page header. Draft guide for vendors: docs/VENDOR_FINANCE_API_GUIDE.md (not
published on the vendor docs page).

TASK-071 (BR-INV-008): vendor evidence. `evidence.py`: `receive` stores a batch as sent (unique per vendor, kind and
`submission_reference`; same content returns the first, different content is refused), `process` checks it and compares
each line with the vendor's issued statement lines by order reference (suborder, PO number, buyer order number) and SKU,
exactly to the cent; credit memo lines are compared with the `refund` adjustment of the return. Results are
`VendorEvidenceDocument` / `VendorEvidenceLine` rows and `VendorReconciliationException` rows (migration 0005). Processing
runs in `tasks.process_vendor_evidence`; when the queue cannot be reached it runs inside the request.
`payment_blocked` stops `acknowledged`, `partially_paid` and `paid` on a vendor statement with an open exception (both
the transition action and the status update). Routes: `vendor_evidence_api.py` (vendor routes under
`/api/v1/vendor-finance/`, admin list and resolve under `/api/v1/invoicing/reconciliation-exceptions/`). UI:
`frontend/src/pages/invoicing/VendorEvidencePanel.tsx` on the Invoicing page (vendor: CSV upload and results; admin:
differences and resolve). A submission never writes to a statement, its lines or its adjustments.
