# CIXCI Vendor Financial API (draft)

Status: draft for the CIXCI admin's review. These routes are built and tested but are
not listed on the vendor API documentation page (`/api/vendor-docs/`) until the CIXCI
admin approves publishing them. Evidence submission, credit memos and reconciliation
results are not built; their format is still to be approved.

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

## Errors

| Status | Meaning |
| --- | --- |
| 400 | The request body is not valid; the answer names the field. |
| 401 | No valid sign-in or API key. |
| 403 | The caller is not a vendor company, or lacks the permission. |
| 404 | The statement does not exist, is not issued yet, or belongs to another vendor. |

## Not available yet

Vendor invoice submission, credit memos, reconciliation results and exceptions, and
finance webhooks.
