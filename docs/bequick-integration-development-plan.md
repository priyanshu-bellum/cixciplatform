# BeQuick partner integration: development plan

Status: analysis only, 2026-11-29 (TASK-028). Nothing in this plan is implemented.
No BeQuick account, sandbox or credential has been used. Work on the service side
must not start until the owner decisions in section 7 and the BeQuick answers in
section 6 are recorded.

Sources:
- `docs/CIXCI_BeQuick_Partner_Integration_Developer_Guide_v1_0 (1).docx` (v1.1,
  2026-11-18). It is the requirement source. Its "approved business decisions" are
  quoted in section 1; everything else in it is recommended design.
- BeQuick Connect API reference, https://api.bequickapps.com/, read 2026-11-29.
  About 60% of the page was read in full. The Product, Product Type, Warehouse,
  Inventory, Event Log and Tax sections were not verified.
- CIXCI source at commit a00b58c plus TASK-027.

Client-facing summary: https://claude.ai/artifact/Y82NZ9nr6aM8naCRqXjzQC
Questions for BeQuick, explained (24 questions): https://claude.ai/artifact/CSmgWaCXTPnfKTdT41Z4Tm
Detailed development plan (per work package, journeys, acceptance checks): https://claude.ai/artifact/FcAa61uJNytcDseJMSLfE3

## 1. Target and fixed decisions

Option A in the guide: the MVNO builds its own customer journey and calls CIXCI.
CIXCI routes physical items to suppliers and calls BeQuick on the MVNO's behalf for
subscriber, line, validation and provisioning requests. Option B (the MVNO's own
backend talks to BeQuick, as Telco Cellular does today) must keep working.

Decisions the guide marks as approved:
- Each MVNO contracts with CIXCI directly and has its own buyer account. BeQuick is
  a platform partner, not the reseller.
- Physical products are selected only in CIXCI. BeQuick is not a second selection
  interface.
- Selling devices needs a paid subscription enabled by a CIXCI admin. Supporting a
  device for accessory compatibility does not grant the right to sell it.
- A direct BeQuick route is offered next to the MVNO-mediated route. Partnership
  and technical access are not yet agreed with BeQuick.

Three delivery forms were requested for the MVNO side: direct API, a headless
backend built by CIXCI, and a Shopify widget. All three sit on the same CIXCI API.

## 2. What exists and can be reused

| Area | Where | Reuse |
|---|---|---|
| Company API key auth, entity header | `backend/apps/integration/authentication.py` | Entry point for the MVNO backend. No scopes or expiry (ISSUE-008). |
| Storefront scope | `backend/apps/integration/storefront_models.py`, `backend/apps/integration/storefront_api.py` | "Buyer, entity, storefront" mapping the guide asks for. No UI. |
| Selections and external listing IDs | `backend/apps/catalog/offer_models.py`, `backend/apps/catalog/offer_api.py` | Versioned selection per storefront with `external_listing_id` / `external_variant_id`; the hook for Shopify or headless listings. |
| Buyer catalog | `ProductViewSet` in `backend/apps/catalog/api.py` | Accessories filtered by portfolio, region, MAP, media and export. |
| Order acceptance | `backend/apps/routing/acceptance.py` | Idempotent, per-vendor suborders, frozen prices, consumer ship-to. Accessory-only and mixed carts use this unchanged for the physical part. |
| Supplier dispatch, tracking | `backend/apps/integration/order_dispatch.py`, `backend/apps/fulfillment/tracking.py` | Shipment, several packages, carrier tracking. |
| Returns, invoicing | `backend/apps/fulfillment/api.py`, `backend/apps/invoicing/` | Unchanged. |
| Buyer webhooks | `backend/apps/integration/buyer_webhooks.py` | Signed, retried. Two events only, one endpoint per company. |
| Secrets, transport | `backend/apps/integration/catalog_secrets.py`, `backend/apps/integration/catalog_transport.py` | Encrypted credentials and DNS-pinned HTTPS for the BeQuick client. |
| Inbound webhook receiver | `backend/apps/integration/webhook_receiver.py` | HMAC and dedup pattern for BeQuick callbacks. |
| Leased sync, queues | `backend/apps/integration/catalog_sync.py`, `backend/apps/integration/tasks.py` | Pattern for reconciliation jobs. |
| Generic connection records | `ExternalConnection`, `ExternalIdMapping`, `ExternalActionRequest` in `backend/apps/integration/models.py` | Tables exist, nothing executes them. Candidate home for the mapping registry. |
| Device reference catalog | `backend/apps/devices/models.py` | Name, model number, SKU, manufacturer. No IMEI prefix or external ID. |

## 3. What does not exist

- A BeQuick client, and any connection owned by a buyer (vendor connections only).
- Service plans, carriers, subscribers, lines, SIM/eSIM, IMEI assignment,
  activation, number port.
- Devices as sellable products. `devices.Device` has no price or stock;
  `ProductType.DEVICE` is "reference only".
- A device subscription entitlement.
- Cart, checkout session, tax, customer payment records.
- A checkout that links physical order lines with service requests.
- A device lookup that is not limited to the buyer portfolio and prior export.
- Webhook events for order accepted, service status, returns and stock.
- A storefront admin screen, a Shopify app, an embeddable widget.

## 4. Work packages

Schema names below are proposals for review, not approved designs. Every package
needs tenant isolation tests, audit records and module tests (AGENTS.md).

### WP1. Buyer integration profile and BeQuick connection (foundation)
- Buyer-owned connection: company, entity, storefront, environment (test/live),
  base host, encrypted login, token cache, permitted actions, route (A or B).
- One active writer per buyer, storefront and domain; reject the other route.
- BeQuick client on `catalog_transport`: login, `X-AUTH-TOKEN`, pagination
  (`page`, `per`), 422 error object, per-account rate limiting and backoff.
- Admin screen and audit for create, rotate, enable and disable.
- Depends on: Q1, Q2, Q7 in section 6.

### WP2. Mapping registry
- Tenant scope, environment, external ID, local ID, version, lifecycle status, as
  the guide's section 4 requires. External IDs are unique only inside one BeQuick
  account. Decide whether to extend `ExternalIdMapping` or add a table.
- Device alias map: BeQuick `manufacturer` + `model` (from `query_device_info`)
  to `devices.Device`, admin-resolved like Missing Devices.

### WP3. Read-only eligibility API (phase 1)
- CIXCI endpoints that proxy coverage, device (IMEI), SIM and port checks for the
  authenticated buyer's connection.
- Accessory recommendation for a checked device: resolve through the alias map,
  return the buyer's selected accessories. Needs an owner decision on whether a
  device outside the portfolio may be answered (BR-CMP rules).
- No BeQuick write. Lowest risk; proves credentials, hosts and limits.

### WP4. Plans
- Plan and carrier mapping per connection; read from BeQuick if a listing endpoint
  is confirmed (Q3), otherwise entered by the MVNO.
- Read endpoint for the storefront. Plans are never editable in CIXCI.

### WP5. Checkout and service requests (phase 2)
- Parent checkout record linking: MVNO checkout ID, CIXCI order and lines, service
  requests, payment reference.
- Service request record with its own states: received, validated, accepted by
  BeQuick, provisioning pending, active, failed, unresolved. Separate from
  fulfillment and payment status.
- BeQuick calls: `POST /subscribers`, `POST /lines` (draft), `POST /orders`,
  `POST /order_payments`, `POST /orders/:order_id/submit`. `POST /lines/activate`
  creates service and starts provisioning in one step and must not be used for
  connectivity tests.
- Idempotency: BeQuick documents none. Serialize creation around the mapping,
  look up before retry, treat a timeout as unknown.
- Outbox for outbound calls; callback receiver per connection; polling fallback.
- Release rule for activation and port is an owner decision (D2). A shipment event
  alone must never start a port.
- Port PIN, SSN and carrier password pass through to BeQuick only. They must not be
  stored in clear text, logged, or sent to suppliers.

### WP6. Buyer event contract
- New webhook events: order accepted or rejected, service request status, return
  outcome, stock or selection change. More than one endpoint per company if a
  buyer has several storefronts (D7).
- Scoped, expiring API keys before a partner receives one.

### WP7. Device selling (phase 3)
- Sellable device listings, distributor as supplier, admin-enabled entitlement
  (refurbished only, or refurbished plus new; region scope), suspension behaviour.
- IMEI assignment from the distributor per order line and unit, with revision;
  pass to BeQuick via `PUT /deliveries/:id/deliver` or to the MVNO (Option B).
- Out-of-stock, changed IMEI, activation failure, loss, return and replacement
  branches from the guide's section 2.

### WP8. Delivery forms (phase 4)
- Direct API: documentation and a reference flow on top of WP3 to WP6.
- Headless backend: cart and checkout session services. Customer payment stays
  with the MVNO's gateway; CIXCI stores only the reference (D3).
- Shopify: app with OAuth, product push from selections, order webhook into
  `routing/orders`, and a widget for the plan and activation steps. Shopify
  checkout has no native SIM, port or activation step.

### WP9. Operations
- Reconciliation jobs with durable cursors for selections, orders, shipments,
  returns and activation outcomes.
- Per-MVNO metering (API use, catalog and order volume), sync age, queue lag,
  unresolved requests. Route migration tooling (drain, reconcile, cut over once).

## 5. BeQuick calls by need

| Need | Call | Confirm before use |
|---|---|---|
| Login | JSON login returning a token for `X-AUTH-TOKEN` | Endpoint path, token lifetime |
| Coverage | `POST /carriers/:carrier_id/check_coverage` | Per carrier |
| Device check | `POST /carriers/:carrier_id/query_device_info` | Eligibility expiry |
| SIM check | `POST /carriers/:carrier_id/validate_sim` | eSIM fields |
| Port check | `POST /carriers/:carrier_id/validate_port` | |
| Subscriber | `POST /subscribers`, `GET /subscribers/:id` | Reuse and duplicate rules |
| Draft line | `POST /lines` | Hold and release |
| Order | `POST /orders`, `POST /orders/:order_id/submit` | Accessories in or out |
| Payment record | `POST /order_payments` | External payment types |
| Card storage | `GET /braintree/client_token`, `POST /payment_methods` | Other gateways |
| Delivery | `PUT /deliveries/:id/deliver` | No second shipment |
| Line changes | `/lines/:id/change_device`, `suspend`, `restore`, `deactivate` | Upgrade flow |
| Port status | `GET/PUT /number_ports/:id`, `POST .../cancel` | |
| Status | `callback` URL per action | Signing, retries |

Hosts in the reference are `subdomain-atom-api.bequickapps.com` and, for
`/lines/activate` and `/change_lines`, `subdomain.bequickapps.com`.

## 6. Questions for BeQuick

1. Is there a sandbox with test subscribers, IMEIs and ICCIDs?
2. Partner-level access, or one login per MVNO? Token lifetime and rotation?
3. Which endpoint lists plans and products, and how are plans tied to carriers?
4. Can purchase and activation be separated (draft or held line, later release)?
5. Can a payment taken outside BeQuick be recorded without a second charge?
6. Are callbacks signed? How is a missed update recovered?
7. Rate limits, and any idempotency support on create calls?
8. Do accessories belong in the BeQuick order?
9. Does an API order also trigger BeQuick's warehouse or ShipStation shipment?
10. Which answers differ by carrier?
11. Who pays for API usage, support and connector maintenance?

## 7. Owner decisions needed

- D1. Who authorizes and holds each MVNO's BeQuick credentials; permitted actions.
- D2. The event that releases an activation or a port.
- D3. Owner of the customer charge and refunds for a mixed cart.
- D4. Device subscription terms, region scope and suspension behaviour.
- D5. SIM supply and packing when a distributor ships the phone.
- D6. May the accessory lookup answer for a device outside the buyer portfolio?
- D7. Webhook endpoints and API keys: admin-managed or buyer self-service; one
  endpoint per company or per storefront.
- D8. Markets: orders accept US addresses only today.

## 8. Order of work

1. WP1, WP2, WP3 once Q1 and Q2 are answered. Accessory sales can go live for an
   MVNO without any of this, on the existing API.
2. WP4, WP5, WP6 once Q3 to Q7 and D1 to D3 are answered.
3. WP7 once a device supplier and D4, D5 are in place.
4. WP8 on the proven API. WP9 alongside each phase.

No estimate is given: effort for phases 2 and 3 depends on answers that do not
exist yet.

## 9. Risks

- Sensitive data: port credentials and SSN appear in BeQuick activation payloads.
- No documented idempotency: duplicate subscribers, lines or charges on retry.
- Per-carrier differences: a working Telco scenario does not prove another MVNO.
- Double fulfillment if a BeQuick order also ships from its own warehouse.
- CIXCI has no consumer payment or tax handling; taking it on (headless option)
  changes compliance scope.
- The legacy purchase-order path is not a model for this work; use
  `routing/orders` (ISSUE-003). The Telco mock storefront page was removed.
