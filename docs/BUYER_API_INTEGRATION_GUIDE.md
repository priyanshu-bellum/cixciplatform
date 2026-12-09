# CIXCI Buyer Data Integration Specification & API Guide

## Document Description
This document is the integration guide for Buyers (Carriers, MVNOs, and Retail Partners). It covers the **Products**, **Orders**, **Shipping**, **Returns** and **Invoicing** data CIXCI exposes through its REST APIs, and the webhook events CIXCI can send to a buyer system.

Verified on 2026-11-29 against the application source and by calling every endpoint below with a company API key in the test environment. Where this guide and the interactive schema differ, treat the schema served by the environment you are integrating with as the reference and report the difference to CIXCI.

---

## Interactive API Documentation Links
Each CIXCI environment serves documentation limited to the buyer endpoints, relative to that environment's host:

- **Swagger UI (Interactive API Explorer)**: `/api/buyer-docs/`
- **ReDoc (Technical Reference)**: `/api/buyer-redoc/`
- **OpenAPI 3.0 Schema (JSON / YAML)**: `/api/buyer-schema/`

---

## Authentication & Headers

### API key (server-to-server integrations)
```http
X-API-Key: cixci_key_<your_company_api_key>
Content-Type: application/json
Accept: application/json
```
`Authorization: Api-Key cixci_key_<key>` is accepted as an alternative to `X-API-Key`.

- API keys are issued and revoked by a CIXCI administrator. A buyer can list its own keys but cannot create them.
- A key belongs to the buyer **company**. It is a server-side secret: never place it in a web page, mobile app or any other code delivered to a browser.
- A missing or invalid credential returns `401`.

### JWT (signed-in users)
```http
Authorization: Bearer <your_jwt_token>
```

### Scope headers

| Header | When it is required | Value |
|:---|:---|:---|
| `X-CIXCI-Entity` | The buyer company has more than one active entity | Entity UUID. With a single entity it is selected automatically. |
| `X-CIXCI-Storefront` | The buyer entity has at least one active storefront: always for orders and export jobs, and for every API-key request that reads the catalog | Storefront UUID. `integration_scope_id` as a query parameter or body field is accepted instead; sending two different values is rejected. |

### Rate limits
Limits are applied per company integration user, not per key.

| Scope | Limit |
|:---|:---|
| Product catalog endpoints | 1,500 requests / hour |
| Export job creation | 20 requests / hour |
| Other endpoints | 1,000 requests / hour |

### Pagination
List endpoints use cursor pagination.

- `page_size`: records per page (default 50, max 200).
- `cursor`: opaque value taken from the `next` / `previous` URL of the previous response. Page numbers are not supported.
- `include_count=true`: adds the total to `count` (otherwise `count` is `null`).

```json
{ "next": "https://<host>/api/v1/catalog/products/?cursor=cD0y...", "previous": null, "count": null, "results": [] }
```

---

## Data Flow Overview & Endpoints

```mermaid
sequenceDiagram
    autonumber
    participant Buyer as Buyer (Carrier / MVNO)
    participant CIXCI as CIXCI Platform
    participant Vendor as Vendor / Supplier

    Note over Buyer, CIXCI: 1. Products (Catalog & Export)
    Buyer->>CIXCI: POST /api/v1/catalog/export-jobs/create_job/ (select products)
    Buyer->>CIXCI: GET /api/v1/catalog/products/
    CIXCI-->>Buyer: Product descriptions, prices, stock levels, specs

    Note over Buyer, CIXCI: 2. Orders (Customer Purchases)
    Buyer->>CIXCI: POST /api/v1/routing/orders/
    CIXCI-->>Buyer: Order accepted (Order ID, Lines, Status)

    Note over CIXCI, Vendor: Vendor fulfillment
    Vendor->>CIXCI: Ships order with carrier & tracking info

    Note over Buyer, CIXCI: 3. Shipping (Order Tracking)
    CIXCI-->>Buyer: Webhook order.shipment_complete / order.delivery_complete
    Buyer->>CIXCI: GET /api/v1/fulfillment/buyer-shipments/
    CIXCI-->>Buyer: Tracking number, shipping carrier, delivery status

    Note over Buyer, CIXCI: 4. Returns (RMA & Confirmations)
    Buyer->>CIXCI: POST /api/v1/fulfillment/return-requests/
    Vendor->>CIXCI: Inspects return, records the outcome (received, refunded or rejected)
    Buyer->>CIXCI: GET /api/v1/fulfillment/return-requests/{id}/
    CIXCI-->>Buyer: Confirmation ID, RAN, Condition, Refund status, vendor outcome
```

---

## 1. Products: CIXCI Sends Selected Product Data to Buyer

### Purpose
CIXCI provides detailed information about selected products to buyers. This data includes product descriptions, pricing, and availability, enabling carriers to offer these products to their customers.

### Which products a buyer receives
A product is returned only when all of the following hold:

- It is active, released, and has an approved primary image.
- It is compatible with at least one device in the buyer entity's device portfolio. **An empty portfolio returns an empty catalog.**
- It is available in the buyer entity's operating region and passes the vendor's MAP pricing rules.
- **API-key requests only:** the buyer has already selected it through an export job (see below). When a storefront is selected, the result is limited to that storefront's selections.

### Data Fields Sent
- **Core Identifiers**: `id`, `sku`, `upc`, `name`, `series`, `brand`, `product_type`, `product_category`
- **Pricing**: `msrp`, `buyer_wholesale_price`, `sale_price`, `map_price`
- **Availability & Status**: `status`, `inventory_level`, `launch_date`, `eol_date`, `is_clearance`, `clearance_type`, `clearance_end_date`
- **Descriptions & Media**: `short_description`, `description`, `primary_image_url`, `media_references` (image URLs)
- **Physical Specifications**: `length`, `width`, `height`, `weight`, `weight_unit`
- **Color & Compatibility**: `color`, `system_color`, `system_colors`, `device_compatibility` (limited to devices in the buyer's portfolio)
- **Warranty & Marketing**: `warranty`, `meta_title`, `meta_description`, `promo_information`
- **Vendor Return Address**: `vendor_return_address1`, `vendor_return_address2`, `vendor_return_city`, `vendor_return_state`, `vendor_return_zip_code`
- **Export selections**: `export_mappings`, the buyer's current selections of this product (used when placing orders)

Vendor wholesale price, vendor name, selling status and internal compatibility status are never sent to buyers.

### Endpoints

#### `GET /api/v1/catalog/products/`
List accessory products in the buyer's scoped catalog.
- **Query Parameters**:
  - `page_size`, `cursor`, `include_count`: see Pagination
  - `search`: search across product name, SKU, UPC, brand, category and color
  - `device_id`: one device UUID or a comma-separated list; only devices in the buyer's portfolio are honored, any other value returns an empty list
  - `sku`: exact SKU
  - `brand`, `product_category`, `color`: one value or a comma-separated list
  - `ordering`: `name`, `created_at`, `exported_date` or `status` (prefix with `-` for descending)

#### `GET /api/v1/catalog/products/{id}/`
Retrieve full product specifications and compatibility for a specific product ID.

#### `POST /api/v1/catalog/export-jobs/create_job/`
Select products for the buyer (and storefront) and generate the export. Selected products become orderable and become visible to API-key catalog requests.
- **Request Body**:
```json
{
  "product_ids": ["7f8b9c2a-3d4e-5f6a-7b8c-9d0e1f2a3b4c"],
  "device_id": "2b1c0d9e-8f7a-4b6c-9d5e-4f3a2b1c0d9e"
}
```
  - `product_ids`: array of product UUIDs. Every product must be in the buyer's current eligible assortment.
  - `device_id` (optional): a device in the buyer's portfolio; limits the selection to products compatible with it.
- A selection is refused, with the reason, when a product is outside the assortment, has incomplete compatibility, or breaks the vendor's MAP pricing rule.

#### `GET /api/v1/catalog/export-jobs/list_jobs/`
List the 20 most recent export jobs and their status.

#### `GET /api/v1/catalog/export-jobs/{id}/`
Get the current status of an export job (`pending`, `running`, `processing`, `completed`, `completed_with_errors`, `failed`, `cancelled`). A new job starts as `pending`.

#### `GET /api/v1/catalog/export-jobs/{id}/download/`
Download the generated export data file of a completed job.

---

## 2. Devices: Reference Catalog & Buyer Portfolio

The device portfolio is the list of devices the buyer supports. It drives which accessories the buyer can see. It is shared by all users of the same buyer entity.

#### `GET /api/v1/devices/devices/`, `GET /api/v1/devices/types/`, `GET /api/v1/devices/manufacturers/`
Read the device reference catalog (each also supports `/{id}/`).

#### `GET /api/v1/devices/portfolio/my_devices/`
List the active devices in the buyer entity's portfolio.

#### `POST /api/v1/devices/portfolio/add/` and `POST /api/v1/devices/portfolio/remove/`
Add or remove one device.
```json
{ "device_id": "2b1c0d9e-8f7a-4b6c-9d5e-4f3a2b1c0d9e" }
```

---

## 3. Orders: CIXCI Receives Order Information from Buyer

### Purpose
CIXCI receives customer purchases made on the buyer's platform, splits them by vendor and routes each part to its supplier for direct shipment to the customer.

### Rules
- Every line must resolve to a product the buyer has **selected through an export job** for the same entity and storefront. There is no global SKU lookup.
- Prices are taken from the pricing snapshot frozen at export time. CIXCI does not accept prices from the request; a supplied `unit_price_snapshot` is only compared and the order is refused if it differs.
- `buyer_order_number` is the idempotency key within the buyer entity and storefront. Repeating the same request returns the original order. The same number with a different body returns `409`.
- Shipping addresses must be in the United States (`zip_code` as `12345` or `12345-6789`).
- `state` must be a US state, as the 2-letter code (`VA`) or the full name (`Virginia`), and `zip_code` must belong to that state. A mismatch is refused with `400` before the order is accepted, e.g. `Zip code 20176 is in VA, not VT.`, because the vendor would refuse it. The few ZIP codes that serve two states accept either state.
- CIXCI does not record customer phone, tax, shipping charge or order totals. The buyer keeps those in its own system.

### Data Fields Received
- **Order Identifier**: `buyer_order_number` (required, at most 200 characters)
- **Order time**: `order_date_time` (ISO 8601; defaults to the time of receipt)
- **Customer & Shipping Destination**: `first_name`, `last_name`, `address1`, `city`, `state`, `zip_code` (all required), `address2`, `email`, `country` (defaults to `US`)
- **Product Lines** (`order_lines`, 1 to 500): `quantity` (whole number, at least 1) and one way of identifying the product:
  - `sku` or `upc`, or
  - `export_mapping_id` (from the product's `export_mappings`), or
  - `external_listing_id` / `external_variant_id` (the buyer's own listing IDs, once bound to a selection; requires a storefront)
- **Optional per line**: `line_reference` (unique within the order, at most 100 characters; defaults to the line position), `unit_price_snapshot`, `currency`

### Endpoints

#### `POST /api/v1/routing/orders/`
Submit a customer purchase order from the buyer platform into CIXCI for routing and vendor fulfillment.
- **Request Body**:
```json
{
  "buyer_order_number": "MVNO-ORD-2026-90412",
  "order_date_time": "2026-09-11T14:30:00Z",
  "first_name": "Jane",
  "last_name": "Doe",
  "email": "jane.doe@example.com",
  "address1": "742 Evergreen Terrace",
  "address2": "Apt 4B",
  "city": "Springfield",
  "state": "IL",
  "zip_code": "62704",
  "order_lines": [
    {
      "line_reference": "1",
      "sku": "CASE-IP16-CLR",
      "quantity": 2
    }
  ]
}
```
- **Line errors** are returned in `order_lines` with `line_reference`, `code` and `detail`:

| Code | Meaning |
|:---|:---|
| `EXPORT_MAPPING_REQUIRED` | No selected product matches this line |
| `EXPORT_MAPPING_AMBIGUOUS` | More than one selected product matches; send `export_mapping_id` |
| `EXPORT_MAPPING_UNAUTHORIZED` | The mapping is not available to this entity and storefront |
| `INTEGRATION_SCOPE_REQUIRED` | External listing IDs need a storefront |
| `PRICING_SNAPSHOT_REQUIRED` | The selection has no approved price evidence |
| `ORDER_PRICE_MISMATCH` / `ORDER_CURRENCY_MISMATCH` | Supplied price or currency differs from the export |
| `ORDER_QUANTITY_OR_PRICE_INVALID` | Quantity is not a positive whole number |
| `ORDER_LINE_REFERENCE_INVALID` | Line reference is repeated or too long |
| `ORDER_CURRENCY_MIXED` | Lines use more than one currency |
| `SUPPLIER_UNAVAILABLE` | The supplier is not active |
| `OFFER_NOT_ORDERABLE` | The product is inactive, held, missing media or outside the entity's region |

#### `GET /api/v1/routing/orders/`
List the orders submitted by the buyer entity. Optional filters, combined with AND:

| Parameter | Meaning |
|:---|:---|
| `search` | Words matched against order ID, buyer order number, PO number and customer name or email; every word must match |
| `status` | One or more order statuses, comma separated (e.g. `placed,shipped`) |
| `placed_from`, `placed_to` | Placed on/after and on/before: ISO datetime, or `YYYY-MM-DD` for a whole UTC day |
| `attention` | `vendor_refused` (correct with `correct-shipping`), `vendor_issue` (CIXCI is resolving) or `any` |

An unknown value answers 400. Example: `GET /api/v1/routing/orders/?status=placed&placed_from=2026-12-01&search=Houston`.

#### `GET /api/v1/routing/orders/filter-options/`
Values for the filters: `statuses` (`value`, `label`) and `attention` (true). `vendors` and `buyers` are always empty for buyers.

#### `GET /api/v1/routing/orders/{id}/`
Retrieve status, lines and shipping for a specific order.
- `order_lines`: one entry per accepted line with `line_reference`, `export_mapping_id`, `sku`, `upc`, `product_name`, `vendor_color`, `quantity`, `unit_price_snapshot` (the buyer price frozen at export), `line_total`, `currency` and `vendor_id`. Vendor names are never shared with buyers; `vendor_id` matches the line to its shipment.
- `suborder_shipments`: one entry per vendor (shipment) with `suborder_id`, `vendor_company_reference`, `suborder_status`, `fulfillment_status`, `shipping_carrier`, `tracking_number`, `additional_tracking`, `vendor_order_number`, `shipped_date`, `delivered_date` and `tracking`. Use `suborder_id` as `suborder_reference` when creating a return.
- `shipment_progress`: `vendor_count`, `shipped_vendor_count` (shipped or delivered) and `delivered_vendor_count`, e.g. 1 of 2 vendors shipped.
- `vendor_submissions`: one entry per vendor that receives the order by API (vendors that receive it by file are not listed) with `suborder_id`, `vendor_company_id`, `po_number`, `state`, `test_mode`, `reason_code`, `message`, `vendor_message`, `can_correct_shipping` and `updated_at`. `state` is one of:

  | `state` | Meaning |
  |:---|:---|
  | `sending` | CIXCI is sending the order to the vendor |
  | `sent` | The vendor accepted the order (in test mode: validated it; nothing ships) |
  | `waiting` | CIXCI is confirming the order with the vendor |
  | `action_needed` | The vendor refused the order's data. `vendor_message` is the vendor's own reason, e.g. `ship_to.address.postal_code 20176 is in VA, not VT.` Correct the address (below) to send it again |
  | `issue` | The order could not be sent for a technical reason; CIXCI has been notified and is resolving it. No action is needed from the buyer |
  | `cancelled` | The order was cancelled with the vendor |
- `needs_attention`: `true` when any vendor entry is `action_needed` or `issue`.
- `can_correct_shipping`: `true` when the caller may correct and resend the order now.

The POST `/routing/orders/` answer confirms that CIXCI accepted the order; the vendor's answer arrives afterwards. Read `vendor_submissions`, or subscribe to the `order.vendor_rejected` webhook (section 6), to learn whether every vendor took it.

#### `POST /api/v1/routing/orders/{id}/correct-shipping/`
Correct the customer shipping address after a vendor refused it (`state` = `action_needed`) and send the order to that vendor again. Allowed for the Buyer Company API key and, in the CIXCI panel, for a Buyer Company admin.

Body: `first_name`, `last_name`, `address1`, `city`, `state`, `zip_code` (required), `address2`, `email`, `country` (optional; the accepted email is kept when none is sent). The same earlier field names as order intake are accepted.
```json
{
  "first_name": "Richard", "last_name": "Houston", "address1": "585 Kalmia Sq", "address2": "",
  "city": "Leesburg", "state": "VA", "zip_code": "20176"
}
```
Response `200`:
```json
{
  "detail": "Shipping corrected and sent again to 1 vendor order(s).",
  "order_id": "625f8bc7-d669-4965-a389-861505b44142",
  "resent_po_numbers": ["CX-0cb37143-075c-427d-a306-740f518314d5"],
  "vendor_submissions": [{"state": "sending", "...": "..."}]
}
```
Only vendors that refused the order are sent the corrected address; a vendor that already accepted keeps the original one. `400` when no vendor refused the order or the address is invalid; `403` for callers other than the Buyer Company API key, a Buyer Company admin or CIXCI. The accepted address is kept as a record; the correction, who made it and when are recorded separately.

Apart from this correction, an accepted order cannot be changed through the API: its supplier and lines are fixed at acceptance.

The earlier request field names (`customer_first_name`, `customer_last_name`, `shipping_address_line1`, `shipping_address_line2`, `shipping_city`, `shipping_state`, `shipping_postal_code`) are still accepted.

---

## 4. Shipping: CIXCI Sends Shipping Information to Buyer

### Purpose
Once an order has been shipped by the vendor, CIXCI provides buyers with tracking and fulfillment details. An order with several vendors has one shipment per vendor, and each vendor's shipment is shared as soon as that vendor reports it; CIXCI does not wait for the other vendors.

How to follow a multi-vendor order:
- **Per vendor, immediately:** `suborder_shipments` on the order (one entry per vendor) and the `order.vendor_shipped` / `order.vendor_delivered` webhooks (section 6).
- **Progress:** `shipment_progress` on the order: `vendor_count`, `shipped_vendor_count` (shipped or delivered), `delivered_vendor_count`.
- **Whole order:** `order.shipment_complete` / `order.delivery_complete` when every vendor has shipped / delivered. The order `status` becomes `shipped` / `delivered` only then.
- The top-level `shipping_carrier`, `shipping_tracking_number`, `shipped_date` and `delivered_date` fields show the first vendor's shipment only; read `suborder_shipments` for every vendor.

### Data Fields Sent
- **Order Linkage**: `buyer_order_number`, `buyer_id`, `vendor_order_number` (also returned as `vendor_order`), `routed_suborder_reference`
- **Carrier & Tracking**: `shipping_carrier`, `tracking_number`, `additional_tracking` (further packages of the same shipment)
- **Fulfillment Status**: `order_status` (`Processing`, `Shipped`, `Delivered`, `Exception`, `Closed`)
- **Key Dates**: `shipped_date`, `delivered_date`
- **Carrier Status** (`tracking`, `null` until the carrier tracker exists): `status` (`unknown`, `pre_transit`,
  `in_transit`, `out_for_delivery`, `delivered`, `available_for_pickup`, `return_to_sender`, `failure`,
  `cancelled`, `error`), `status_label`, `status_detail`, `estimated_delivery_date`, `tracking_url`,
  `signed_by`, `last_event_at`. `GET /api/v1/fulfillment/buyer-shipments/{id}/` also returns
  `tracking_events`, the carrier scan history (`status`, `message`, `location`, `occurred_at`).

### Endpoints

#### `GET /api/v1/fulfillment/buyer-shipments/` and `GET /api/v1/fulfillment/buyer-shipments/{id}/`
Shipments of the buyer's orders with carrier tracking. Filter with `status`, `vendor_company_reference` or `tracking_source`; order with `shipped_date`, `delivered_date`, `updated_at` or `created_at`.

#### `GET /api/v1/fulfillment/handoffs/`
List shipping details and tracking information for all fulfilled orders belonging to the buyer.
- **Response** (one page of `results`):
```json
[
  {
    "id": "c3d4e5f6-a7b8-9012-cdef-1234567890ab",
    "routed_suborder_reference": "9a8b7c6d-5e4f-3a2b-1c0d-9e8f7a6b5c4d",
    "buyer_order_number": "MVNO-ORD-2026-90412",
    "buyer_id": "8a7b6c5d-4e3f-2a1b-0c9d-8e7f6a5b4c3d",
    "vendor_order_number": "VND-CONF-98765",
    "shipping_carrier": "FedEx",
    "tracking_number": "794689234123",
    "additional_tracking": [],
    "order_status": "Shipped",
    "shipped_date": "2026-09-11",
    "delivered_date": null,
    "tracking": null,
    "created_at": "2026-09-11T16:00:00Z"
  }
]
```

#### `GET /api/v1/fulfillment/handoffs/{id}/`
Retrieve specific shipment tracking and carrier details.

---

## 5. Returns: Return Information & Confirmations

### Purpose
CIXCI handles returns initiated by customers through the buyer's platform. Once a returned product is received and inspected by the vendor, CIXCI sends return confirmation details to the buyer. The buyer remains responsible for refunding its customer.

### Data Fields Sent / Received
- **Confirmation ID**: Return Confirmation ID (`confirmation_id` / UUID)
- **RAN**: Return Authorization Number (`ran`)
- **Order Reference**: Suborder Number (`suborder_reference`), `buyer_order_number`
- **Product Details**: `sku`, `upc`, `return_quantity`
- **Reason**: Customer return reason
- **Restocking Fee**: CIXCI does not support restocking fees. `restocking_fee` is always `null` and a value sent for it is refused.
- **Vendor outcome** (read-only for the buyer): `status`, `return_received_date`, `return_refunded_amount`, `rejected_reason`. The vendor reports these; a buyer request that tries to set them is refused with `400`, and the vendor outcome file (`import-returns`) is refused with `403`.
- **Item Condition**: Physical condition upon vendor inspection (`unopened`, `like_new`, `used`, `damaged`, `defective`, `other`)
- **Refund Status**: Current refund stage (`pending`, `processed`, `rejected`, `partial`)
- **Vendor Return Address**: Structured vendor return address for physical return shipment (on the product record)

### Endpoints

#### `POST /api/v1/fulfillment/return-requests/`
Initiate a customer return request. The integration account needs the return-creation permission; a buyer account with only the default permissions receives `403`. Ask CIXCI to enable returns for the account before going live.
- **Request Body**:
```json
{
  "suborder_reference": "9a8b7c6d-5e4f-3a2b-1c0d-9e8f7a6b5c4d",
  "sku": "CASE-IP16-CLR",
  "upc": "810012345678",
  "return_quantity": 1,
  "reason": "Customer ordered incorrect size"
}
```

#### `GET /api/v1/fulfillment/return-requests/`
List all return requests and inspect confirmations from vendors. Filter with `status` or `suborder_reference`.
- **Response** (one page of `results`):
```json
[
  {
    "id": "e5f6a7b8-9012-3456-cdef-7890abcdef12",
    "confirmation_id": "e5f6a7b8-9012-3456-cdef-7890abcdef12",
    "ran": "RAN-20260911-5821",
    "buyer_order_number": "MVNO-ORD-2026-90412",
    "suborder_reference": "9a8b7c6d-5e4f-3a2b-1c0d-9e8f7a6b5c4d",
    "sku": "CASE-IP16-CLR",
    "upc": "810012345678",
    "return_quantity": 1,
    "reason": "Customer ordered incorrect size",
    "status": "return_received",
    "restocking_fee": null,
    "item_condition": "like_new",
    "refund_status": "processed",
    "return_received_date": "2026-09-14T10:15:00Z"
  }
]
```

#### `GET /api/v1/fulfillment/return-requests/{id}/`
Retrieve specific return confirmation details and inspection outcome.

---

## 6. Webhooks: CIXCI Pushes Order Updates to the Buyer

A buyer company can have one HTTPS endpoint that receives order updates, so it does not need to poll. The endpoint and its signing secret are set up by a CIXCI administrator; the buyer can view the endpoint, send a test event and inspect deliveries in **Integrations > Buyer Webhooks**.

### Events

| Event | Sent when |
|:---|:---|
| `order.vendor_shipped` | One vendor shipped its part of the order (sent for each vendor, including single-vendor orders). Sent again if that vendor later changes the carrier or tracking number; use the latest |
| `order.vendor_delivered` | One vendor's shipment was delivered |
| `order.shipment_complete` | Every vendor on the order has shipped |
| `order.delivery_complete` | Every vendor shipment on the order is delivered |
| `order.vendor_rejected` | A vendor refused the order's data; `data` carries `order_id`, `cixci_order_id`, `buyer_order_number` and `submission` (one `vendor_submissions` entry with `state` = `action_needed`). Correct it with `correct-shipping` |
| `webhook.test` | A test is sent from the Buyer Webhooks screen |

`order.vendor_shipped` / `order.vendor_delivered` body (`data`):
```json
{
  "order_id": "CX-ORD-000123",
  "cixci_order_id": "8f0c5f8e-2a8d-4c4e-9d55-2f3c3c1f0a11",
  "buyer_order_number": "MVNO-ORD-2026-90412",
  "order_status": "placed",
  "shipment": {
    "suborder_id": "0b6f0c7e-1b52-4b7e-8a41-6a7a8f1f2c33",
    "vendor_company_reference": "c1d2e3f4-0000-4000-8000-000000000001",
    "status": "shipped",
    "shipping_carrier": "FedEx",
    "tracking_number": "781234567890",
    "additional_tracking": [],
    "vendor_order_number": "SO-1001",
    "shipped_date": "2026-12-07",
    "delivered_date": null,
    "lines": [{"line_reference": "1", "sku": "CASE-IP16-BLK", "upc": "810000000002",
               "product_name": "iPhone 16 Case", "vendor_color": "Black", "quantity": 2}]
  },
  "progress": {"vendor_count": 2, "shipped_vendor_count": 1, "delivered_vendor_count": 0}
}
```
`lines` lists the items that vendor ships. `order_status` stays as is until every vendor has shipped.

### Request
```http
POST <your endpoint>
Content-Type: application/json
CIXCI-Event-Type: order.shipment_complete
CIXCI-Delivery-Id: 5d0c2f6e-0f0f-4a55-9a0e-2f8a3f1f6b7c
CIXCI-Signature: t=1789482600,v1=<hex HMAC-SHA256>
```
```json
{
  "id": "0b7f6c1e-6a1c-4d0a-8f6e-0f6f6c0a1b2c",
  "type": "order.shipment_complete",
  "created_at": "2026-09-11T16:00:05Z",
  "data": {
    "order_id": "f1e2d3c4-b5a6-7890-1234-567890abcdef",
    "buyer_reference": "8a7b6c5d-4e3f-2a1b-0c9d-8e7f6a5b4c3d",
    "update_kind": "shipment",
    "vendor_count": 1,
    "shipments": [
      {
        "vendor_company_reference": "3c4d5e6f-7a8b-9c0d-1e2f-3a4b5c6d7e8f",
        "status": "shipped",
        "shipping_carrier": "FedEx",
        "tracking_number": "794689234123",
        "shipped_date": "2026-09-11",
        "delivered_date": null
      }
    ]
  }
}
```

### Verifying the signature
Compute `HMAC-SHA256(secret, "<t>." + <raw request body>)`, hex encoded, and compare it with `v1`. Reject requests whose timestamp `t` is older than your tolerance. Use `CIXCI-Delivery-Id` to ignore a delivery you have already processed.

### Retries
Answer with any `2xx` status. A network error, `429` or `5xx` is retried up to 5 attempts in total, after 1, 2, 4 and 8 minutes. Other responses are not retried.

---

## 7. Procurement (Legacy Purchase Orders)

`POST /api/v1/routing/orders/` is the supported way to submit customer orders. The purchase-order endpoints below remain for existing integrations.

- `POST /api/v1/procurement/purchase-orders/` creates a purchase order for one vendor (`vendor_company_reference`, `po_number`, `currency`, `lines` with `product_reference` and `quantity`, optional `customer_shipping`).
- A purchase order created by a request authenticated with a company API key is approved on creation. Any other purchase order is created as `draft` and must be approved by a user who holds the purchase-order approval permission, which buyers do not have by default (`POST .../{id}/approve/` answers `403` for a default buyer account, although the interactive schema lists it).
- `GET /api/v1/procurement/purchase-orders/`, `GET .../{id}/`, `GET .../{id}/lines/` read purchase orders.

---

## Summary of Buyer Endpoints

| Category | HTTP Method | Path | Purpose |
|:---|:---|:---|:---|
| **1. Products** | `GET` | `/api/v1/catalog/products/` | List accessory products, stock levels, and prices |
| **1. Products** | `GET` | `/api/v1/catalog/products/{id}/` | Get single product detail and compatibility |
| **1. Products** | `POST` | `/api/v1/catalog/export-jobs/create_job/` | Select products and trigger the export |
| **1. Products** | `GET` | `/api/v1/catalog/export-jobs/list_jobs/` | List recent export jobs |
| **1. Products** | `GET` | `/api/v1/catalog/export-jobs/{id}/` | Check export job status |
| **1. Products** | `GET` | `/api/v1/catalog/export-jobs/{id}/download/` | Download exported product catalog file |
| **2. Devices** | `GET` | `/api/v1/devices/types/` | List device types |
| **2. Devices** | `GET` | `/api/v1/devices/types/{id}/` | Get device type detail |
| **2. Devices** | `GET` | `/api/v1/devices/manufacturers/` | List device manufacturers |
| **2. Devices** | `GET` | `/api/v1/devices/manufacturers/{id}/` | Get manufacturer detail |
| **2. Devices** | `GET` | `/api/v1/devices/devices/` | List devices in the reference catalog |
| **2. Devices** | `GET` | `/api/v1/devices/devices/{id}/` | Get device detail and compatibility data |
| **2. Devices** | `GET` | `/api/v1/devices/portfolio/my_devices/` | List the buyer's device portfolio |
| **2. Devices** | `POST` | `/api/v1/devices/portfolio/add/` | Add a device to the buyer portfolio |
| **2. Devices** | `POST` | `/api/v1/devices/portfolio/remove/` | Remove a device from the buyer portfolio |
| **3. Orders** | `POST` | `/api/v1/routing/orders/` | Submit customer purchase order to CIXCI |
| **3. Orders** | `GET` | `/api/v1/routing/orders/` | List buyer orders (search, status, date and vendor answer filters) |
| **3. Orders** | `GET` | `/api/v1/routing/orders/filter-options/` | Values for the order list filters |
| **3. Orders** | `GET` | `/api/v1/routing/orders/{id}/` | Get order details and current processing status |
| **4. Shipping** | `GET` | `/api/v1/fulfillment/buyer-shipments/` | List shipments with carrier tracking |
| **4. Shipping** | `GET` | `/api/v1/fulfillment/buyer-shipments/{id}/` | Get one shipment with its scan history |
| **4. Shipping** | `GET` | `/api/v1/fulfillment/handoffs/` | List order tracking, carrier, and delivery status |
| **4. Shipping** | `GET` | `/api/v1/fulfillment/handoffs/{id}/` | Get specific shipment tracking details |
| **5. Returns** | `POST` | `/api/v1/fulfillment/return-requests/` | Submit customer return request |
| **5. Returns** | `GET` | `/api/v1/fulfillment/return-requests/` | List returns with inspection & refund confirmation |
| **5. Returns** | `GET` | `/api/v1/fulfillment/return-requests/{id}/` | Get return confirmation details |
| **7. Procurement** | `POST` | `/api/v1/procurement/purchase-orders/` | Create a buyer purchase order (legacy) |
| **7. Procurement** | `GET` | `/api/v1/procurement/purchase-orders/` | List buyer purchase orders |
| **7. Procurement** | `GET` | `/api/v1/procurement/purchase-orders/{id}/` | Get purchase order detail |
| **7. Procurement** | `GET` | `/api/v1/procurement/purchase-orders/{id}/lines/` | Get purchase order line items |
| **8. Invoicing** | `GET` | `/api/v1/invoicing/invoices/` | List buyer-facing invoices |
| **8. Invoicing** | `GET` | `/api/v1/invoicing/invoices/{id}/` | Get invoice detail |
| **8. Invoicing** | `GET` | `/api/v1/invoicing/invoices/{id}/lines/` | Get invoice line items |
| **8. Invoicing** | `GET` | `/api/v1/invoicing/invoices/{id}/adjustments/` | Get invoice adjustments |
