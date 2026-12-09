# CIXCI Vendor Financial API (draft)

Status: built and tested, not deployed. The evidence format follows the proposal the CIXCI
admin answered on 2026-12-10. None of these routes is listed on the vendor API
documentation page (`/api/vendor-docs/`) yet; listing them there is a separate step.

## What it is for

A vendor reads the statements CIXCI has issued to it (what CIXCI owes the vendor for
delivered orders in a period) and confirms or disputes each one.

## Access

- Base URL: `/api/v1/vendor-finance/`
- Sign in as a vendor user, or send the vendor company's API key: `X-API-Key: cixci_key_...`
- A vendor sees only its own statements, and only once CIXCI has issued them.
- Buyers get `403`. Another vendor's statement answers `404`.

## Amounts

- Statement amounts (`subtotal`, `vendor_commission_total`, `adjustment_total`,
  `grand_total`, `line_total`, adjustment `amount`) are text with 2 decimals.
- `unit_price` is the Vendor Wholesale price the order was accepted at, with 4 decimals.
- `grand_total = subtotal - vendor_commission_total + adjustment_total`.
- A buyer's price and CIXCI's buyer commission are never part of these answers.

## Routes

### `GET statements/`

The vendor's issued statements, newest first (paginated).

```json
{
  "id": "5d0e7c1a-3f51-4c1e-9d55-0d6f5b7a2c11",
  "invoice_number": 1000,
  "status": "issued",
  "period_start": "2026-11-01",
  "period_end": "2026-11-30",
  "currency": "USD",
  "subtotal": "10.00",
  "vendor_commission_total": "0.00",
  "adjustment_total": "-5.00",
  "grand_total": "5.00",
  "issued_at": "2026-12-01T14:00:00Z",
  "line_count": 1,
  "latest_response": null
}
```

`invoice_number` comes from the one series CIXCI uses for buyer invoices and vendor
statements, so a vendor's numbers are not consecutive.

### `GET statements/{id}/`

One statement, same fields.

### `GET statements/{id}/lines/`

The delivered order lines of the statement (paginated).

```json
{
  "id": "0b1c...",
  "suborder": "9a8b7c6d-5e4f-3a2b-1c0d-9e8f7a6b5c4d",
  "buyer_order_number": "MVNO-ORD-2026-90412",
  "sku": "CASE-IP16-CLR",
  "upc": "810012345678",
  "description": "Clear Case for iPhone 16 (CASE-IP16-CLR)",
  "quantity": 2,
  "unit_price": "5.0000",
  "line_total": "10.00",
  "currency": "USD",
  "delivered_date": "2026-11-20"
}
```

### `GET statements/{id}/adjustments/`

Return adjustments on the statement. Each one reverses a delivered line; that line may
be on this statement or on an earlier one (`line_statement`). A fully refunded return
reverses Vendor Wholesale x returned quantity; when a vendor commission was charged on
the line, a second entry of kind `commission_correction` gives it back.

```json
{
  "id": "77aa...",
  "kind": "refund",
  "amount": "-5.00",
  "currency": "USD",
  "reason": "Approved return refunded: RAN RAN-20261120-01, SKU CASE-IP16-CLR, 1 x Vendor Wholesale 5.0000.",
  "line": "0b1c...",
  "line_statement": "5d0e7c1a-3f51-4c1e-9d55-0d6f5b7a2c11",
  "sku": "CASE-IP16-CLR",
  "buyer_order_number": "MVNO-ORD-2026-90412",
  "created_at": "2026-12-01T13:59:58Z"
}
```

### `POST statements/{id}/responses/`

Confirm or dispute the statement. The statement itself does not change; CIXCI reviews a
dispute. Every answer is kept; a later answer does not replace an earlier one.

```json
{ "response": "disputed", "note": "Line for order MVNO-ORD-2026-90412 was returned.", "references": ["INV-88231"] }
```

- `response`: `confirmed` or `disputed`.
- `note`: required for a dispute.
- `references`: up to 50 of the vendor's own document numbers, each at most 200 characters.

Answer `201`:

```json
{
  "id": "c41f...",
  "response": "disputed",
  "note": "Line for order MVNO-ORD-2026-90412 was returned.",
  "references": ["INV-88231"],
  "statement_status": "issued",
  "statement_grand_total": "5.00",
  "created_at": "2026-12-02T09:12:00Z"
}
```

## Vendor invoices and credit memos (evidence)

The vendor sends its own invoices and credit memos. CIXCI stores them as sent, compares
each line with the statement line of the same order and SKU, and lists the differences.
A submission never changes a statement, a delivery, a refund or a payment.

Amounts in these routes are whole cents (`1000` = $10.00) plus a currency. In a CSV file
they are written as dollars with two decimals (`5.00`).

### `POST reconciliation-submissions/`

One request holds one or more of the vendor's invoices, at most 5,000 lines.

```json
{
  "schema_version": "1.0",
  "submission_reference": "BATCH-2026-11-A",
  "statement_id": "5d0e7c1a-3f51-4c1e-9d55-0d6f5b7a2c11",
  "data_through": "2026-11-30",
  "invoices": [
    {
      "invoice_number": "INV-88231",
      "invoice_date": "2026-11-21",
      "currency": "USD",
      "total_cents": 1000,
      "lines": [
        {
          "line_id": "INV-88231-1",
          "po_number": "CX-9a8b7c6d-5e4f-3a2b-1c0d-9e8f7a6b5c4d",
          "sku": "CASE-IP16-CLR",
          "quantity": 2,
          "unit_price_cents": 500,
          "amount_cents": 1000,
          "delivered_date": "2026-11-20"
        }
      ]
    }
  ]
}
```

- `submission_reference` (required): the vendor's own name for the batch. The same
  reference with the same content answers `200` with the first result and stores nothing
  twice; with different content it answers `409`.
- `statement_id` (optional): the statement the batch answers. With it, statement lines
  the vendor did not invoice are reported too, and lines are compared with that statement only.
- Each line names its order by one of `po_number`, `suborder` or `buyer_order_number`.
- `total_cents` must equal the sum of the lines; `amount_cents` must equal
  `quantity x unit_price_cents`.
- A corrected invoice is sent in a new batch with the same `invoice_number`; the earlier
  version is kept as history and its open differences are closed.

Answer `202` with `{"id": "...", "status": "received", ...}`. The check and the
comparison run after the answer.

### `POST credit-memos/`

One credit memo per request.

```json
{
  "schema_version": "1.0",
  "submission_reference": "CM-BATCH-2026-12-A",
  "credit_memo_number": "CM-1045",
  "credit_date": "2026-12-02",
  "currency": "USD",
  "total_cents": 500,
  "lines": [
    {
      "line_id": "CM-1045-1",
      "original_invoice_number": "INV-88231",
      "po_number": "CX-9a8b7c6d-5e4f-3a2b-1c0d-9e8f7a6b5c4d",
      "sku": "CASE-IP16-CLR",
      "quantity": 1,
      "amount_cents": 500,
      "return_number": "RAN-20261120-01",
      "reason": "Customer return"
    }
  ]
}
```

A credit memo line is compared with the refund adjustment of that return on a CIXCI
statement. It creates no refund or credit by itself. `return_number` is optional and makes
the match exact.

### CSV files: `POST reconciliation-submissions/csv/` and `POST credit-memos/csv/`

Multipart upload, field `file` (UTF-8 CSV, at most 5 MB); for invoices an optional field
`statement_id`. One row is one line; rows with the same document number are one document,
whose total is the sum of its rows. Every row carries the same `submission_reference`.

Invoices:

```
submission_reference,invoice_number,invoice_date,currency,line_id,buyer_order_number,sku,quantity,unit_price,amount
BATCH-2026-11-A,INV-88231,2026-11-21,USD,INV-88231-1,MVNO-ORD-2026-90412,CASE-IP16-CLR,2,5.00,10.00
```

Credit memos:

```
submission_reference,credit_memo_number,credit_date,currency,line_id,original_invoice_number,buyer_order_number,sku,quantity,amount,return_number,reason
CM-BATCH-2026-12-A,CM-1045,2026-12-02,USD,CM-1045-1,INV-88231,MVNO-ORD-2026-90412,CASE-IP16-CLR,1,5.00,RAN-20261120-01,Customer return
```

Optional columns: `po_number`, `suborder` (instead of `buyer_order_number`), `upc`,
`delivered_date`, `statement_id`, `data_through`. The same upload is on the Invoicing page.

### `GET reconciliation-submissions/` and `GET reconciliation-submissions/{id}/`

The vendor's batches (invoices and credit memos), and one batch: `status` is `received`,
`validating`, `validation_failed`, `matching` or `complete`; `document_count`, `line_count`;
for `validation_failed`, `errors` with `document_number`, `line_id`, `field`, `message`
(and `row` for a CSV file). A batch that fails the check stores no documents: correct it
and send it under a new `submission_reference`. A complete batch carries `reconciliation_id`.

### `GET reconciliations/{id}/`

Summary of the comparison (`id` is the batch id): `lines_compared`, `matched`, `mismatched`,
`missing_in_cixci`, `missing_in_vendor_file`, `duplicate`, `review_required`, `open_exceptions`.

### `GET reconciliations/{id}/exceptions/`

Each difference: `kind`, `status` (`open` or `resolved`), `statement_id`,
`statement_number`, `document_number`, `line_id`, `order_reference`, `sku`, `vendor_value`,
`cixci_value`, `detail`.

| Kind | When |
| --- | --- |
| `quantity_mismatch`, `price_mismatch`, `amount_mismatch`, `currency_mismatch` | The line is found but a value differs. Prices and amounts are in cents. |
| `missing_in_cixci` | No CIXCI statement line for that order reference and SKU. |
| `missing_in_vendor_file` | A statement line the vendor did not invoice (only when the batch names the statement). |
| `duplicate` | The same order and SKU (or the same return) is already on another vendor document. |
| `credit_mismatch` | A credit memo line differs from the return adjustment, or has none to compare with. |
| `review_required` | The reference fits more than one line; nothing was compared. |

Amounts are compared exactly, to the cent. A CIXCI admin resolves a difference; while a
statement has an open one it is not marked acknowledged, partially paid or paid.

### API key permissions

A company API key carries its own finance permissions, set by a CIXCI admin when the key
is made: `finance:read` (statements, batches, results), `finance:submit` (send invoices and
credit memos), `finance:dispute` (confirm or dispute a statement). A key without the
permission answers `403`.

## Errors

| Status | Meaning |
| --- | --- |
| 400 | The request body is not valid; the answer names the field. |
| 401 | No valid sign-in or API key. |
| 403 | The caller is not a vendor company, or lacks the permission. |
| 404 | The statement or batch does not exist, is not issued yet, or belongs to another vendor. |
| 409 | The `submission_reference` was already used for different content. |
| 413 | The batch has more than 5,000 lines, or the CSV file is larger than 5 MB. |

## Not available yet

Finance webhooks, a shipping line in the evidence format, and reading Balaji's own
finance API into the same comparison.
