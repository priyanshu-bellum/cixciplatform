# Memory changelog

Historical implementation changes belong in Git history and existing release guides;
they are not reconstructed as newly verified facts here. Add meaningful entries
chronologically with task, reason, files/features/contracts, verification and risk.

## 2026-12-31 — TASK-118 — Studio: delete works for images held by drafts, and for drafts

- Bug fix (live report). Image delete takes the image out of drafts instead of refusing; posts that were approved or
  sent still hold it. Delete for drafts and cancelled posts in the interface. No migration.

## 2026-12-31 — TASK-117 — Studio: writing help on the caption box

- Spark button writes the caption in place; with AI on, one-click changes to the caption that is there. The captions
  route takes `rewrite` + `current_caption`. No migration. Risk: change instructions not tried against a real model.

## 2026-12-31 — TASK-116 — Catalog order and buyer suggestions

- Default product order takes brands in turn (was newest first); Sort choice in the filter bar; new read-only route
  GET /catalog/products/recommended/ for buyers. No migration. Risk: the default order changed for every role.

## 2026-12-31 — TASK-115 — Marketing Studio: pictures fetched ahead, clearer layout

- Pictures a user is likely to pick are fetched before the click and used in the same frame; rail navigation, icons,
  add-panel drawers. Frontend only; checked with the sample-data preview. Risk: real-photo timing not measured.

## 2026-12-31 — TASK-114 — Vendor regions: distribution center, Add Region, fees by product

- Client videos. BR-REG-002. New route POST /tenant/companies/{id}/add-region/; DistributionCenter and shipping fee
  contracts gained fields; migrations tenant 0018/0019, pricing 0007. 1525 backend tests pass. Risk: a new vendor now
  gets its home region at creation; order-time use of product fees is undecided (ISSUE-030).

## 2026-12-31 — TASK-113 — Marketing Studio splash

- Full splash once a day, a short one after; the first room is fetched behind it; the buyer's first product steps
  into the light; the lamp travels to the stage; leaving closes an iris. Frontend only; checked with the preview.

## 2026-12-31 — TASK-112 — Marketing Studio: videos from a design, easier to use

- The editor turns a design into a short MP4 without sound (four motions; 6, 10 or 15 seconds), made in the browser
  with WebCodecs and our own MP4 writer; no package added. StudioAsset kind video with poster_asset and duration_ms
  (migration marketing 0003); the server reads the file's own index and takes only H.264 MP4 up to 60 s, 40 MB,
  1920 px. A post carries images or one video; Ayrshare is told isVideo (Instagram: shareReelsFeed, cover frame).
- Create page showreel dissolves and preloads; step trail; chosen line with Clear; windows cover the top bar and
  dock; Delete and Cancel post ask again; Unsaved changes / Saved in the editor; dock entry Library.
- 20 marketing tests; full suite tests/ 1471 passed. No video was sent to a real network (ISSUE-028).

## 2026-12-30 — TASK-111 — Marketing Studio (new module)

- New backend app marketing and buyer area /studio: product looks, canvas image editor, captions from facts or a
  language model (Groq / OpenAI / Anthropic by setting), approval, scheduling and publishing through Ayrshare; CIXCI
  admin switches per platform and per buyer company and sets the provider keys in Settings (BR-MKT-001..006,
  MKT-001). Migrations marketing 0001, 0002 (six capabilities; buyers get view and create). 16 tests; full suite
  1502 passed. Not run against a real Ayrshare account or model key (ISSUE-027..029).

## 2026-12-29 — TASK-109 — WebP primary images count for buyers

- 23 Active products with a Ready, approved WebP image were hidden from buyers; WebP now counts (BR-MED-001);
  Vendor Audit No image and a product page warning show products buyers cannot see for their image.

## 2026-12-23 — TASK-108 — Notifications open what they are about

- My notifications inbox on the notifications page for every user; vendor review notices open Vendor Audit on the
  products in review; import alerts open their tab; Settings opens the tab a link asks for.

## 2026-12-23 — TASK-107 — Client videos: drawer Reset, portfolio arrow, newest first

- Drawer Reset to the starting devices; buyers open (arrow) only My Portfolio devices on All Devices, to their
  products; My Portfolio newest launch first (BR-DEV-011 updated).

## 2026-12-22 — TASK-106 — Selection drawer improvements

- Device view with gaps, stock/price warnings, add progress, apply to all Universal, Undo, team activity, fly-in,
  device icons, phone swipe, first-time tip (migration catalog 0058).

## 2026-12-22 — TASK-105 — Universal products follow their stated connector

- BR-CAT-008: a Universal product stating a connector/feature fits only matching devices (wired Lightning headphones
  no longer listed for Type-C phones); migration catalog 0057 re-matches existing products.

## 2026-12-22 — TASK-104 — Shared buyer selection

- The drawer's selection is kept on the server, one list per buyer company entity shared by its users on every
  device (migration catalog 0056).

## 2026-12-22 — TASK-103 — Buyer selection drawer, device launch visibility

- Selection drawer with per-product devices (export core unchanged; read-only selection_devices endpoint), catalog
  remembers its list, My Portfolio default tab and launch order, future devices hidden from buyers with a launch
  notification (BR-DEV-011).

## 2026-12-18 — TASK-102 — Vendor sync progress and stock freshness

- Vendor Audit sync progress and disabled 100% Sync while a sync runs; scheduled syncs every 4 h (per connection),
  stock-only fast path, delta runs never unlist rows, projection rebuild only on changes. Migration integration 0018.
- Verification: vendor catalog sync suite, clone migration, full suite and frontend checks.

## 2026-12-17 — TASK-101 — Buyer add follow-ups

- One-device add without picker, added dates, SKU search in Added Products and Job Details, devices per product;
  migration catalog 0055 records pre-rule adds for every device they fit (client SKUs not marked for 17 Pro Max).
- Verification: new follow-up tests, scoped-add suite, clone migration.

## 2026-12-17 — TASK-100 — Product Images downloads

- Downloads read the configured storage instead of MediaAsset.storage_provider (404 and empty ZIP on GCS); errors shown
  on the page. Brand dialog: optional linked buyer company and brand editing (TASK-099 follow-up).
- Verification: image download suites, market scope suite, clone probe.

## 2026-12-16 — TASK-099 — Device market scope

- Carrier/MVNO-specific devices with brand labels, purpose policies and per-use My Devices (BR-DEV-010); retailer
  accessory support without affiliation; other carriers excluded by default. Migrations devices 0007-0008.
- Verification: 12 acceptance tests, full suite, frontend checks, clone migration and probe.

## 2026-12-15 — TASK-098 — Access & Permissions

- Capability catalog with readable names and audiences; buyer/vendor base access moved from code into company
  defaults (BR-TEN-006); Access & Permissions page; Company Admin limited to capabilities of the company type.
  Migration tenant 0017 (data only, adds defaults, removes nothing).
- Verification: 12 new tests, updated tenant service tests, full suite, frontend checks, clone access comparison.

## 2026-12-15 — TASK-097 — Email code and passkey sign-in

- New sign-in ways for every user (BR-TEN-005); packages webauthn 3.0.1 and @simplewebauthn/browser 14.0.0 (approved);
  migration tenant 0016 (two new tables).
- Verification: 12 new tests (software authenticator), full suite, frontend checks, rolled-back clone probe.

## 2026-12-15 — TASK-096 — Buyer add is per device

- A product goes out with only the devices the buyer added it for (BR-EXP-002): export file and storefront API.
  Product page adds for the filtered device or asks which devices; migration catalog 0054 (additive).
- Verification: 7 new tests, related export tests, full suite, frontend checks, rolled-back clone probe.

## 2026-12-14 — TASK-095 — Resolved reviews stay resolved

- Vendor Audit resolutions are remembered per issue and feed value; a sync raises the issue again only when the
  vendor changes that value (BR-INT-010). Migration integration 0017.
- Verification: 5 new tests, full suite, local clone migration.

## 2026-12-14 — TASK-093 — Performance

- Page-wise JS and vendor chunks, gzip and long-lived asset caching, WebP image copies, product list N+1 removed,
  CompanyUsersPage on React Query, optimistic notification reads, lean production image, optional GlitchTip tracing.
- Verification: 10 new tests, full suite, frontend checks, local clone measurements and nginx headers.

## 2026-12-14 — TASK-092 — Buyer cannot add the same product twice

- An already added product (or one in a running add job) is skipped or refused (409) and shows "Product Added".
- Verification: 5 new tests, related suites, full suite, local clone probe.

## 2026-12-14 — TASK-091 — Product page add/back, multi-device link, Vendor Audit keeps its page

- Buyers add a product from its page and related cards; Back returns to the previous product; a vendor device name can
  be linked to several devices (migration catalog 0053); Vendor Audit no longer jumps to page 1 after a save.
- Verification: 6 new tests, related suites, full suite, frontend checks, local clone probe.

## 2026-12-13 — TASK-089 — Stale image note hid synced products from buyers

- The "images still being processed" note is removed once a synced product's image is stored (sync and hourly job).
- Verification: 4 new tests, full suite, local clone rolled-back run.

## 2026-12-13 — TASK-088 — CIXCI admin removes companies and users

- Company Delete now deletes a company without history (with products and images) or archives one that orders or
  invoices name; user Delete deletes or keeps the user for history without access. Rule BR-TEN-004.
- Verification: 10 new tests, full suite, tsc/eslint/build, rolled-back trials on the local prod clone.

## 2026-12-13 — TASK-086 — Download the vendor images still missing

- `manage.py fetch_missing_vendor_images` reports and (with --apply) downloads the feed images products do not hold yet.
- Verification: 4 new tests, media tests, full suite 1375 passed, report on the local copy.

## 2026-12-13 — TASK-085 — Product page with related products

- /catalog/products/<id> shows the product with variants, products for the same devices and similar products, all in
  the caller's catalog scope; cards open the page, Quick view keeps the modal; back keeps tab, page and scroll.
- Verification: 4 new tests, full suite 1371 passed, headless Chrome for three roles and a phone.

## 2026-12-13 — TASK-084 — Tables scroll on phones

- Table containers and table cards scroll sideways instead of cutting wide tables off.
- Verification: headless Chrome audit and touch swipes at 390 px on the local copy.

## 2026-12-13 — TASK-083 — Faster deploys

- Backend workers configurable (default 3), one backend image per environment, frontend Docker build without the
  type check, npm/pip build caches, deploy/deploy.sh.
- Verification: compose config, throwaway build on the local Docker, bash -n.

## 2026-12-13 — TASK-082 — Global search

- Header search and Ctrl/Cmd+K search products, orders, shipments, devices, POs, invoices, companies and users within
  each role's own scope; trigram indexes for products and devices (catalog 0052, devices 0006).
- Verification: 10 new tests, full suite 1367 passed, headless Chrome on the local copy.

## 2026-12-12 — TASK-080 — Mobile layout across the portal

- Page headers, card grids, legacy headers/tabs, dialogs and the product details header fit a 390px phone.
- Verification: headless Chrome audit of 49 pages x 3 roles and 7 dialogs on the local copy; tsc, eslint = HEAD, build.

## 2026-12-12 — TASK-079 — Skeletons while a search or filter loads

- Catalog, Orders and Devices show skeletons while a new search/filter/page loads instead of fading the old rows.
- Verification: tsc, eslint = HEAD, build; headless Chrome with a slowed network on the local copy.

## 2026-12-11 — TASK-078 — Buyer estimated profit / margin and price filters

- Buyers see Estimated Gross Profit / Unit and Estimated Gross Margin (%) at MSRP in the catalog list, cards and details,
  calculated once in the Pricing service; never returned to a company API key. Buyer catalog gets MSRP, Wholesale Price
  (own Buyer Wholesale bands) and MAP filters; `wholesale_range` products filter.
- Verification: test_buyer_profit_estimate.py (18) + pricing/pagination/API key suites; tsc, build; headless Chrome as a
  No Buyer Commission buyer on the local copy ($19.99 - $6.83 = $13.16, 65.83%).

## 2026-12-10 — TASK-072 to TASK-076 — Client videos

- Pending invitations count only open invitations and resend/revoke refuse accepted ones; admin Product Images for every
  product; Vendor Audit No Image / No Devices filters list every matching product; one reload after a stale code chunk;
  color mapping picks CIXCI colors from the active palette.
- Verification: backend 1,330 passed; new tests (7) and updated audit test; build; headless Chrome on the local copy.

## 2026-12-10 — TASK-071 — Vendor evidence: invoices, credit memos, comparison, admin resolution

- Reason: the CIXCI admin's reply to the vendor evidence format proposal and the user's instruction to build on best
  judgement (BR-INV-008). New: vendor routes for invoice batches and credit memos (JSON and CSV), reconciliation
  summary and exceptions; admin list and resolve; a vendor statement with an open exception cannot move to
  acknowledged, partially_paid or paid; finance permissions per company API key. Migrations: invoicing 0005 and
  integration 0016, both additive. Frontend: Invoicing page panel, key form checkboxes.
  Verification: backend 1,323 passed; frontend tsc and eslint (new file) clean; not opened in a browser, not
  deployed. Risk: see ISSUE-026.

## 2026-12-09 — TASK-070 — MAP follows the vendor switch; no Buyer Wholesale in vendor upload errors

- Reason: user decision on ISSUE-021 and ISSUE-022 (BR-PRC-007). Behaviour change: for a vendor whose MAP Pricing
  Enforced switch is off, a product's MAP value no longer blocks saving, CSV upload, buyer visibility, buyer export or
  order bindability. Product CSV row errors no longer print the calculated Buyer Wholesale price. No migration.
  Verification: backend 1,310 passed. Risk: turning a vendor's switch on later can hide products whose stored MAP
  is at or below Buyer Wholesale; check that vendor's products before switching it on.

## 2026-12-09 — TASK-069 — The CIXCI admin's second follow-up answers

- Reason: client decisions (BR-ORD-005, BR-PRC-006 amended; BR-PRC-007, BR-INV-007 new). Contract changes for vendor
  callers only: order lines (`order_lines`, `/orders/{id}/lines/`, suborder `routing_snapshot`) no longer carry
  `unit_price_snapshot` or `buyer_wholesale_price` and their `line_total` is Vendor Wholesale x quantity; purchase
  order reads carry no `total_amount`, `unit_price_snapshot` or `line_total`. The agreement expiry notice is also an
  email and is not sent while an approved renewal follows. No migration, no dependency.
  Verification: backend 1,304 passed; frontend tsc clean. New user file docs/CIXCI_Vendor_Evidence_Format_Proposal.docx
  (proposal for the admin, nothing built from it). Risk: a vendor integration that read the buyer's price from order
  lines loses it (intended); the email needs the mail service configured on the environment.

## 2026-12-09 — TASK-068 — Products without an image are Drafts by default

- Reason: user instruction (BR-MED-002). Behaviour changes: a new vendor-sync product without a stored image is a Draft;
  a CIXCI admin may activate without an image (audited); Vendor Audit `audit_status=no_image` now filters on a missing
  primary image and rows gain `has_image`. New command `draft_products_without_image`. No migration.
  A Draft held only for its image activates by itself when sync or the hourly retry stores one (second user message).
  Risk: the hold is read from audit records; removing those records would leave such Drafts waiting for an admin.

## 2026-12-09 — TASK-067 — Key hashing, invoice CSV, monthly run

- Reason: user instruction (BR-INT-008, BR-INV-006). Contract changes: `integration/api-keys/` returns `token` only in
  the create answer (null afterwards) and a new `token_prefix`; new `invoicing/invoices/{id}/export-csv/` and
  `invoicing/invoices/generate-month/`. Migration integration 0015 (data migration, drops `token`; not reversible).
  Verification: backend 1,287 passed; all pending migrations applied on the local PostgreSQL copy; headless Chrome walk
  as admin, buyer and vendor. Risk: deploy must migrate and switch code together.

## 2026-12-09 — TASK-066 — The CIXCI admin's nine answers

- Reason: client decisions (BR-INV-004, BR-INV-005, BR-FUL-003, BR-ORD-005, BR-PRC-006). Contract changes: invoice and
  statement amounts are cents; `invoice_number` (null until issued) on invoices and vendor statements; generated documents
  can carry return adjustments and can be adjustment-only; new `vendor-finance/statements/{id}/adjustments/`; buyer-side
  `import-returns` is 403 and buyer writes of the vendor return outcome are 400; `restocking_fee` is refused; order lines
  `line_total` is unit price x quantity with a new `msrp_total`; purchase order totals are unit price x quantity; new
  `pricing/buyer-agreements/` and `pricing/agreement-notice-recipients/`; a Custom buyer with agreements but none in force
  is priced at Standard; new daily beat task. Migrations invoicing 0004, pricing 0006 (additive). Files: see
  SESSION_HANDOFF. Verification: backend 1,283 passed; frontend tsc clean. Risk: not browser-checked, not run on PostgreSQL.

## 2026-12-09 — TASK-065 — GlitchTip error tracking

- Reason: user request for self-hosted error tracking covering test and live in one panel. New dependencies approved by
  the user: sentry-sdk 2.77.0, @sentry/react 11.24.0. Files: deploy/glitchtip/{docker-compose.yml,.env.example,README.md},
  nginx/cixci.conf, backend config/{error_reporting.py,settings.py}, requirements.txt, tests/test_error_reporting.py,
  docker-compose.prod.yml, frontend Dockerfile, package.json, package-lock.json, src/main.tsx, src/lib/errorReporting.ts,
  test.env.example, live.env.example. No migration. Reporting is off until the DSNs are set on the server.

## 2026-12-09 — TASK-063 — Finance evidence and the commission rate setting

- Reason: items left open in TASK-062 and BR-PRC-005. Contract changes: the hourly finance sync needs
  `finance_sync_enabled` on the commerce profile (default off); finance/return records may have an empty currency;
  new `finance-record-history` action; new admin API `pricing/standard-commission-rates/`. Files:
  integration/{commerce_models,finance_sync,webhook_handlers,webhook_receiver,commerce_api,models}.py, migration
  integration 0014; pricing/{models,services,api}.py, migration pricing 0005; frontend IntegrationPage.tsx, StubPages.tsx,
  settings/StandardCommissionPanel.tsx (new); tests test_finance_evidence.py, test_standard_commission_rate.py, conftest.py.

## 2026-12-09 — TASK-062 — Finance hardening

- Reason: defects from the TASK-055 review that need no client decision. Contract changes: buyers/vendors no longer receive
  invoices in draft, ready or validation states; non-admin PATCH of purchase order facts is refused; a non-admin cannot set
  agreement/MAP exception status; `POST invoices/{id}/reconciliation/` is refused for buyer invoices; finance poll runs can
  end `incomplete`. Files: catalog/{models,api,services}.py, integration/{catalog_import,finance_sync}.py, pricing/api.py,
  shared_api.py, invoicing/api.py, fulfillment/api.py, routing/api.py, tests/test_finance_hardening.py,
  tests/test_map_enforcement.py. No migration.

## 2026-12-09 — TASK-061 — Vendor Financial API: statements and responses

- Reason: client approved the proposed route names (reply Q13). New `/api/v1/vendor-finance/statements/` (list, detail,
  lines, responses) for vendor users and vendor company API keys; `VendorStatementResponse` (migration invoicing 0003);
  vendor default capability `invoicing.statement.respond`. Evidence submission, credit memos and reconciliation routes are
  not built. Files: invoicing/vendor_finance.py (new), models.py, config/urls.py, tenant/services.py,
  tests/test_vendor_finance_api.py.

## 2026-12-09 — TASK-060 — Invoices and vendor statements from delivered orders

- Reason: BR-INV-003. `create-from-orders` billed purchase orders by creation date (before delivery) and duplicated on a
  re-run. Now delivered accepted order lines, once per side; also generates vendor statements. Contract change:
  `create-from-orders`/`preview-from-orders` are CIXCI-admin only, accept invoice_type buyer_invoice or vendor_statement,
  and no longer read purchase orders. Files: invoicing/generation.py (new), api.py, models.py, migration invoicing 0002
  (InvoiceLine order/suborder/SKU/delivered date), frontend InvoicingPage.tsx, tests/test_invoice_auto_generation.py.

## 2026-12-09 — TASK-059 — One Buyer Wholesale calculation; catalog price by buyer mode

- Reason: BR-PRC-004. The 14% rate was written in nine places and the catalog ignored the buyer's Pricing Mode. Contract
  change: a buyer's catalog `buyer_wholesale_price` is its own mode's price; order lines' `buyer_wholesale_price` is the
  order snapshot. Files: pricing/services.py, catalog/{models,api,services}.py, tenant/views.py, routing/api.py,
  tests/test_buyer_pricing_modes.py. No migration.

## 2026-12-08 — TASK-058 — Client reply; invoice lines at Buyer Wholesale

- Reason: client answers to the 14 questions (BR-PRC-003, BR-INV-002). Invoice lines from
  orders showed MSRP as unit price; now Buyer Wholesale, total = price x quantity.
- Files: invoicing/api.py (create-from-orders, preview-from-orders),
  tests/test_invoice_auto_generation.py. Feature INV-001. No migration.
- Verification: see TASK-058.

## 2026-12-08 — TASK-057 — Keep every vendor image

- Reason: user decision BR-INT-007 after the clone showed products holding fewer images
  than their Balaji feed row (first six only, no revisit once a primary image existed).
- Files: integration/catalog_media.py, catalog_sync.py, media/models.py, migration
  media 0003 (additive `source_urls`), tests/test_vendor_catalog_media.py. Feature INT-001.
- Verification and deploy notes: see TASK-057.

## 2026-12-08 — TASK-056 — Finance access fixes

- Reason: review against the client's pricing/invoicing documents (TASK-055) found
  buyers receiving the vendor wholesale price on returns, match results writable into
  another company's reconciliation job, and issued invoices editable.
- Files: fulfillment/api.py, invoicing/api.py, tests/test_finance_access_fixes.py,
  frontend FulfillmentPage.tsx. Features FUL-001/INV-001; BR-TEN-003, BR-INV-001.
- Contract: buyer responses of `/fulfillment/return-requests/` no longer contain
  `vendor_wholesale_price`; invoice PATCH after draft accepts only `status`; issuing by
  `transition` requires `invoicing.invoice.issue`.
- Verification and risk: see TASK-056.

## 2026-12-08 — TASK-053 — Admin MSRP filter

- Reason: user asked for the removed price filter back, as "MSRP", in the admin catalog;
  it now sends the band keys the API understands.

## 2026-12-08 — TASK-052 — Buyers never see vendor names

- Reason: user decision BR-TEN-003. Vendor names (and vendor prices in order lines)
  removed from every buyer read, webhook and notice found; vendor mappings closed to
  buyers.
- Verification: 11 new tests, 538 related backend tests, frontend checks, prod clone.

## 2026-12-07 — TASK-051 — Per-vendor shipping updates to the buyer

- Reason: the buyer webhook fired only after every vendor shipped. Each vendor's
  shipment now sends order.vendor_shipped / order.vendor_delivered and an in-app notice;
  orders expose shipment_progress; buyer guide explains multi-vendor shipping.
- Verification: 4 new tests, 169 related backend tests, tsc, eslint, build.

## 2026-12-07 — TASK-050 — Orders search and filters

- Reason: the Orders page had no search or filters. GET /routing/orders/ takes search,
  status, placed_from/to, attention, vendor_company and buyer_company within the
  caller's scope; filter-options lists the choices per role; Orders page filter bar.
- Verification: 13 targeted backend tests, tsc, eslint, build, prod-clone API check;
  full suite not run (killed for low memory).

## 2026-12-07 — TASK-049 — Multi-vendor Shipping Information card

- Reason: the order card showed only the first vendor's shipment. It now lists each
  vendor's order number, carrier, tracking and dates; API fields unchanged.
- Verification: tsc clean, eslint unchanged, production build passes; no browser check.

## 2026-12-06 — TASK-048 — ZIP/state check at intake; buyer API schema

- Reason: Balaji refused an accepted order (ZIP 20176 is in VA, not VT). Intake and
  correct-shipping now refuse unknown states and ZIPs from another state
  (routing/us_zip.py). Buyer schema documents correct-shipping and vendor_submissions;
  schema.yml regenerated.
- Verification: backend 1,157 passed; buyer schema test added.

## 2026-12-06 — TASK-047 — Buyers see vendor refusals and correct the address

- Reason: vendor refusals (e.g. Balaji INVALID_ADDRESS) were visible only to CIXCI admins.
  Order API/panel show each vendor's answer; data refusals notify the buyer (in-app,
  `order.vendor_rejected` webhook) and can be corrected and resent by a Buyer Company admin
  or the Buyer Company API key (`POST /routing/orders/{id}/correct-shipping/`); technical
  failures notify admins. New ShippingCorrection (migration routing 0015). Definitive
  vendor refusals may be retried even for non-idempotent live profiles.
- Verification: backend 1,155 passed; tsc clean; OrdersPage eslint unchanged (14 existing);
  local prod-clone HTTP check of order detail, list badge, permissions and validation.

## 2026-12-05 — TASK-046 — Activity tabs scroll; unsent orders logged

- Reason: nested table scroll trapped rows; orders stopped before the vendor call had no
  Vendor Activity row. Page scroll restored; order_not_sent rows recorded.

## 2026-12-05 — TASK-045 — Vendor that is its own brand

- Reason: Brand filter only knew approved brands + the current page. Filter uses the
  caller's catalog brands; `sync_vendor_brands` registers own-name vendors as brands.

## 2026-12-05 — TASK-044 — Client videos: preview format, MSRP filter, returns, handoffs

- Reason: client feedback. Price/date format in device product preview; MSRP price
  filter removed; return received date kept with refund/reject; returns/handoffs newest
  first; export selected returns.

## 2026-12-05 — TASK-043 — Vendor Activity log and order trace

- Reason: admins could not see what CIXCI sent vendors or why vendors refused it.
  VendorRequestLog (integration 0013) via a request_json wrapper + context, inbound
  webhook rows, admin API, Integration → Vendor Activity tab with order trace.

## 2026-12-05 — TASK-042 — Keep supplier error message and request id

- Reason: Balaji's 400 detail (failed field) and request id were discarded; now stored
  on the dispatch (response_summary) with credentials redacted.

## 2026-12-05 — TASK-041 — Commerce config editor and generic webhook registration

- Reason: future vendors configured without code. JSON config editor; configurable
  registration id path and rotate/test routes; Register panel for any vendor with a
  registration API.

## 2026-12-05 — TASK-040 — Balaji commerce profile per the Balaji API doc

- Reason: Balaji profile could not be saved (generic config), ship-to not settable,
  webhook registration missing. Adapter template applied, ship-to selectable,
  register/rotate/test webhook actions against Balaji's documented API.

## 2026-12-04 — TASK-039 — Commerce profile connection list and webhook URL

- Reason: Connection dropdown empty (wrong source); webhook URL hidden until a secret
  existed. Vendor's catalog connections listed, cross-vendor connection refused, URL
  shown at once with copy. Risk: none to the receiver (still requires enabled + secret).

## 2026-12-04 — TASK-038 — Search, counts, device categories, dropdown order, template export

- Reason: client video. Multi-word catalog search no longer matches number fragments;
  dashboard totals are real; device category filter follows returned products; option
  lists alphabetical; product export uses the bulk upload template and re-imports cleanly.

## 2026-12-04 — TASK-037 — Vendor side of API orders; no placeholder addresses

- Reason: placeholder customer addresses could reach vendors; vendors could read other
  vendors' suborders of a shared order; update-shipping 500; dispatch retry could not
  recover; return vendor price wrong. Fixed with tests; open decisions listed in TASK-037.

## 2026-12-04 — TASK-036 — API orders: items, vendor CSV and export

- Reason: orders accepted through POST /routing/orders/ showed no items and could not be
  shipped by CSV or exported to manual vendors (purchase order looked up by order id;
  shipping read with earlier keys). Shared helpers in routing/acceptance.py; 5 regression
  tests. Risk: low, earlier orders keep their lookup.

## 2026-12-03 — TASK-035 — Maintenance mode

- Reason: admins need to take the platform down for vendors, buyers and API keys with a
  visible end time. PlatformMaintenance (tenant 0015), middleware 503 with admin bypass,
  public status/admin PUT API (audited), beat scheduler pause, maintenance screen, admin
  banner and Settings panel. Fixed integration 0010 `__latest__` tenant dependency.
  Verified: backend 1,112 passed, browser 22/22, 14 local end-to-end checks. Risk: a wrong
  end time blocks users until it passes or an admin turns it off.

## 2026-12-03 — TASK-034 — API Activity page

- Reason: admins could not see which company/key called the API or why a call failed.
  New ApiRequestLog (integration 0012), middleware for API-key requests, admin-only
  list/summary API and Integration → API Activity tab; 90-day daily purge. Verified:
  backend 1,105 passed, local clone HTTP + browser check. Risk: one insert per key request.

## 2026-12-03 — TASK-033 — Category rule changes refresh Vendor Audit

- Reason: admin rule edits were not reflected in Vendor Audit. The rule dialog now refreshes
  dependent screens; a category config save re-checks required-answer review notes on
  vendor sources (no status change). Verified: backend 1,101 passed, browser 22/22,
  rolled-back clone check. Risk: one extra pass over the category's vendor sources per save.

## 2026-12-03 — TASK-032 — Universal type chips name the type

- Reason: Vendor Audit category drawer showed a bare Device Type ID for a saved Universal
  scope outside the category's approved types. Product serializers add read-only
  `universal_device_types`; drawer offers Remove / Allow in category (confirmed, audited
  config change, Active types only); Edit Product shows names/status. Verified by backend
  372 targeted tests and 22 browser tests. Risk: Allow changes the category rule for all
  its products, only after explicit confirmation.

## 2026-12-02 — TASK-029 — Required answers hold products in Draft; Vendor Audit follow-ups

- Reason: live diagnostic showed 71 Balaji speakers/headsets never imported because
  Speakers/Headphones require Charging Interface and the feed has none; client video
  asked for launch date in Missing Devices, auto-removal when the device is added in the
  Device Catalog, all images in the audit comparison, several system colors per vendor
  color and an editable name ("Plus" → "+"). User chose option 2 (Draft + review).
- Files: catalog/{api,compatibility_values,mapping_api,missing_devices,models,normalization,
  vendor_audit}.py, migration 0048, management fix_device_spelling (new), normalize_vendor_products;
  devices/views.py; integration/catalog_import.py; frontend VendorAuditTab, vendorAuditData,
  MissingDevicesTab, VendorCatalogConsole; browser harness and tests.
- Rules: BR-CAT-005, BR-CAT-006, BR-INT-004 (new). Features: CAT-002 updated.
- Verification: see VERIFICATION.md TASK-029. Risk: draft products no longer need required
  answers until activation; inventory no longer changes Draft status.

## 2026-11-21 — TASK-015 — Phase 1 vendor onboarding

- Reason: explicit Vendor Product Audit specification; new distributor fallback
  type separately confirmed by user. Draft/pending_setup vendors activate on admin
  connection create, draft vendors during authorized sync. Inactive decisions persist.
- Files: integration/catalog_onboarding.py (shared audit policy), catalog_api.py,
  catalog_sync.py, catalog_import.py, catalog_config.py; test_vendor_import_phase1.py;
  historical brand migration test now builds a legacy product rather than ingesting
  through the deliberately changed onboarding path. Source parser receives None.
- Features: INT-002, CAT-001, CMP-002; BR-INT-002. Template 200 rows/page, 100,000/day;
  configurable ceiling 500 rows/page. No schema/new dependency/public route change.
- Verification: requested manage.py test: 7/7 passed, Django check clean. Broader
  run: 94 passed/15 failed; isolated starting commit: 88 passed/14 failed. The one
  new failure was a historical fixture relying on no auto-link, updated as above.
  Recheck result recorded in TASKS. The other 14 are pre-existing ISSUE-013.
  Memory validator: no errors, fresh-inventory warning; git diff --check passed.
- Startup snapshots compacted; old claims retained as clearly historical notes.
  No test/live server changes or push. TASK-014 image/server follow-up remains.

## 2026-11-21 — TASK-015 — Phase 2 vendor product audit APIs

- Reason: admins need source/system comparison and deliberate mapping/review tools.
- Files: catalog/api.py, new catalog/vendor_audit.py, new integration/
  catalog_notifications.py and catalog_sync.py; test_vendor_audit_api.py; affected
  catalog API/schema and notification API references and curated memory/ADR-0019.
- Features: CAT-002, CMP-001/002, INT-002, NTF-001. Six product audit routes added;
  no schema/dependency change. Source comparisons use connector field paths; read
  payloads are redacted. Status filters run before bounded numbered pagination.
- Single/bulk device changes use existing canonical command; UUID/limit validation,
  explicit partial failure details, exclusion/lock preservation and audit evidence.
  Explicit review clears retain old errors in audit and invalidate projections.
  Active admins receive in-app review links; WebSocket push follows commit.
- Verification: manage.py test tests.test_vendor_audit_api
  tests.test_vendor_import_phase1 --noinput: 20/20 passed, system check clean.
  Fixture setup explicitly approves type/category and uses real dates. Dedicated
  PostgreSQL 20/20 passed after final lock ordering correction; fresh inventory
  validates with 0 errors/warnings. Prior catalog schema metadata drift refreshed,
  including already-existing VendorColorMapping/Product fields. ISSUE-013 persists.

## 2026-11-21/22 — TASK-015 — Phase 3 vendor audit UI and editing fixes

- Trigger: admin category quick edits failed required compatibility validation;
  Feature Based manual model writes could save ineffective evidence. The user
  explicitly chose governed Hybrid configuration and requested Universal controls.
- Result: admin-only Vendor Audit tab/deep links, vendor/brand/search/status filters,
  comparison/stats, single/bulk mapping/review and category/color actions. Category
  selection opens a side panel collecting required/conditional answers and explicit
  scope before one validated PATCH. The existing rule editor opens the target
  category. No automatic global rule change or per-product manual override.
- Product Universal is available independently of category, requires deliberate
  approved type selection and does not create an unrelated category override.
  Audit mappings use ordinary canonical validation; invalid type/lifecycle choices
  roll back. Pending future and protected mapping results are distinguished.
- Files: VendorAuditTab/CategoryDrawer/DevicePicker/vendorAuditData, CatalogPage/index,
  DropdownManagerDialog, frontend package test script/fixture harness, Node/CDP test
  tools; small audit DTO/service/test extensions. Memory/ADR-0019/BR-CAT-003 updated.
  Test-only read-only VM diagnostic script and LF attribute added; not run remotely.
- Verification: final backend Django runner 26/26, dedicated PostgreSQL 26/26,
  browser UI 11/11, targeted new-UI lint, TypeScript/Vite/Docker build and memory
  checks. Local admin GET audit/stats 200; real Telco/Kaseory scoped brand API/UI
  passed. Exact results/limits in VERIFICATION.md. No dependencies or migrations.
- Remaining: ISSUE-013/014 and TASK-014 import/image/server follow-up. No push or
  test/live deployment; no claim that the full pre-existing suite is green.

## 2026-11-22 — TASK-016 — Direct manual model mapping setup

- Trigger/root cause: Phone Attachments is Feature Based; imported explicit model
  evidence is Archived under that rule. The audit picker was gated correctly but
  its category/rules editing path was too indirect for the reported Nimbus9 bundle.
- Change: mapping section opens the existing category editor directly. Explicit
  Device Specific/Hybrid save refreshes config/audit/compatibility consumers and
  reveals the canonical picker; shared rule scope is disclosed in both places.
  No automatic category-mode change, per-product bypass or guessed device match.
- Files: VendorAuditTab.tsx, DropdownManagerDialog.tsx, VendorAuditTab.test.tsx,
  vendor-audit-browser.mjs; affected feature/module/map/state/handoff/verification
  records. Mechanical catalog consumer reference refreshed for the new test caller.
- APIs/database: unchanged contracts/schema; no actual source/product/category
  mutations during diagnosis or tests. Manual choices retain raw source payload.
- Verification: 13/13 browser tests including different Fold8 model, cancellation
  and rejected rule save; 19/19 audit API tests in SQLite. Targeted UI/test lint,
  TypeScript/Vite/Docker builds, fresh inventory memory validation and diff check
  pass. Initial UI run was 12/13 due to test-input readiness, corrected and rerun.
- Local frontend image 400041945104 active; frontend/backend HTTP 200, DB/Redis
  healthy. No new dependency, commit, push or remote deployment in this follow-up.
- Risks/remaining: global rule edits affect all products in that category; admin
  must deliberately save Hybrid and confirm physical model compatibility. TASK-014
  import/media issues and remote verification remain open.

## 2026-11-19 — TASK-001 — Repository memory initialization

- Reason: agents need persistent source-backed context across independent/reset sessions.
- Changes: merge mandatory workflow into AGENTS.md; add CLAUDE.md; create requested
  docs/ai-context startup, architecture/map/feature/schema/API/rule/decision/issue/task
  records and 16 module/concern guides; add 30 mechanical schema/API references.
- Tool files: scripts/ai-context-inventory.py, render-ai-context-reference.mjs,
  validate-ai-context.mjs, ai-context.test.mjs. No dependencies added.
- Features: MEM-001; discovery maps 30 feature records across all 14 Django apps and SPA.
- Database/API: no application change, migration or public contract change. Export
  describes definitions/routes only. Existing catalog_import.py user change preserved.
- Verification: read-only inventory succeeded; selected baseline 55 passed/2 failed;
  Django check passed; migration dry run found two index-name differences. Final
  memory-specific validation results are recorded in VERIFICATION.md.
- Memory verification: eight tooling tests pass; fresh inventory validation passes
  with no errors/warnings (1,143 links, 30 features, 131 models, 502 method/path pairs).
  Full scope/diff review and whitespace check passed; TASK-001 completed.
- Remaining risks: known issues are tracked, not repaired; deployed state/provider
  operation and full release verification remain unverified. Memory maintenance
  depends on agents following AGENTS.md and running checks; no background daemon,
  automatic commit or push was installed.

## 2026-11-19 — TASK-011 — Local backend/frontend rebuild and restart

- Reason: explicit user request to check Docker and rebuild/restart both services.
- Action: verified Docker 29.2.1 and local-copy topology; built backend/frontend;
  force-recreated only those services with --no-deps. No application files changed.
- Affected features: UI-001 and local operational environment; no API/schema change.
- Files updated: TASKS.md, CURRENT_STATE.md, SESSION_HANDOFF.md, this changelog and
  modules/operations.md. Existing user source changes preserved.
- Verification: frontend TypeScript/Vite build passed; running container image IDs
  matched rebuilt tags; frontend GET 200, backend login OPTIONS 200, unauthenticated
  catalog GET 403; DB/Redis remained healthy. Memory validator passed without a
  fresh structural inventory; no new tests added for this operational task.
- Remaining risk/limitations: nonblocking Vite large-chunk warning; authenticated
  business flows and historical source changes were not re-audited during restart.

## 2026-11-27 — TASK-017 — Product catalog UI redesign

- Reason: explicit user request with reference images; keep all displayed data.
- Files: frontend/src/pages/catalog/productCatalog.css (new), ProductCard.tsx,
  ProductFilterBar.tsx, CatalogPage.tsx, AllProductsTab.tsx, CompatibilityTab.tsx,
  dialogs/ManageProductDialog.tsx. Features UI-001/CAT-001 presentation only.
- Contracts: no API, schema, business-rule or dependency change. Category filter
  is now chips writing the same filterCategories state/URL parameter.
- Verification: tsc -b clean; no new lint categories; mock-harness screenshots in
  light/dark for admin, buyer and vendor; dev compose frontend rebuilt and serving.
- Risk: not exercised against real catalog data in an authenticated browser;
  legacy admin-* card CSS classes were removed (no other consumers found).
## 2026-11-27 — TASK-018 — Device Catalog UI redesign

- Reason: explicit user request following TASK-017.
- Files: frontend/src/pages/DevicesPage.tsx, frontend/src/pages/devices/DeviceCards.tsx,
  frontend/src/pages/devices/deviceCatalog.css (new). Presentation only.
- Contracts: no API, schema, rule or dependency change; filters use existing state.
- Verification: tsc -b clean; mock-harness screenshots; dev frontend rebuilt/serving.
- Risk: not exercised with real device data in an authenticated browser.
## 2026-11-28 — TASK-019 — App-wide UI polish

- Reason: explicit user request; no logic changes allowed.
- Files: theme/components.ts, components/AppLayout.tsx, data-display/StatCard.tsx,
  pages/DashboardPage.tsx, pages/NotificationsPage.tsx, DevicesPage.tsx and the
  TASK-017/018 style files. Devices list query now debounces search and keeps
  previous data while refetching (display behaviour only; same endpoint/params).
- Verification: tsc -b clean; admin screenshots of all routes on the local stack.
- Risk: buyer/vendor sessions not yet reviewed; theme radii apply app-wide.
- 2026-11-28 follow-up (TASK-019): compact ProductCard and Vendor Audit workspace
  redesign in catalog/ProductCard.tsx, productCatalog.css, VendorAuditTab.tsx and
  VendorAuditDevicePicker.tsx. Presentation only; 13/13 browser tests pass.

## 2026-11-28 — TASK-020 — Vendor Audit selections and compatibility batching

- Reason: client report that category rules did not change a former Universal
  product's devices; user request to optimise device/category/vendor-sync paths.
- Files: see SESSION_HANDOFF. Contract: vendor-audit `device_assertions[]` gains
  boolean `explicit` (additive); buyer-facing device_compatibility is unchanged.
  New helpers run_devices_remapping, flush_mapping_changes, known_devices,
  explicit_selections, prefetch_vendor_images; optional `records`, `catalog`,
  `prefetched`, `cache`, `fetched` arguments on existing functions.
- Features: CMP-001/002, CAT-002, INT-002, DEV-002, MED-001, UI-001; BR-CAT-004.
  No schema, dependency, route or matching-rule change.
- Verification: recorded in TASK-020.
- Risk: product bulk recalculation now marks buyer projections for lazy refresh
  instead of recalculating each one per product; a shared controlled-value catalog
  is reused inside one batch transaction; image downloads use worker threads.

## 2026-11-28 — TASK-021 — EasyPost carrier tracking and vendor shipment contract

- Reason: explicit user request (EasyPost for CSV vendors, admin key screen, Balaji
  shipment webhook review, buyer visibility).
- Files, schema and API: see TASK-021 and SESSION_HANDOFF. Migration fulfillment
  0011 creates four tables and changes no existing column. No new dependency.
- Features: FUL-001, INT-003, ORD-001/002, NTF-001, UI-001; BR-FUL-001.
- Verification: full backend suite in the backend image (SQLite test settings)
  980 passed/55 failed; the 55 are the same set that failed before TASK-020.
  Django check clean; makemigrations --check clean for fulfillment. tsc -b clean;
  eslint clean on the new panel, unchanged counts on IntegrationPage/OrdersPage.
  Admin panel driven in headless Chrome against fixture APIs (save, test, secret,
  retry; light and dark/narrow, no console errors); temporary harness removed.
  Fresh SQL-blocked inventory: memory validator 0 errors, 0 warnings.
- Risk: buyer-signals list is now tenant scoped (previously unscoped); vendor
  shipment handling was consolidated into apply_vendor_shipment for webhook and
  poll; nothing here has run against EasyPost or Balaji.

## 2026-11-28 — TASK-022 — Device type eligibility is data-driven

- Reason: user chose to let newly added types (Laptop) take part in compatibility.
- Files and rule: see TASK-022; BR-CMP-002 supersedes the fixed three-type list.
  No schema, route or dependency change.
- Verification: 985 passed/55 failed (same 55 as baseline); 5 new tests.
- Risk: a type activated by mistake becomes selectable in category rules at once;
  matching still needs a category to list it. Provider auto-created devices are
  still typed Phone.
- Also 2026-11-28: fulfillment 0011 applied to the local copy database only, at the
  user's request; local backend/frontend restarted and checked with an admin login.

## 2026-11-28 — TASK-023 — No device auto-creation from provider names

- Reason: explicit user decision. Rule BR-INT-003; details in TASK-023.
- Verification: 989 passed/55 failed (same 55 as baseline); 4 new tests.
- Risk: until an admin adds a missing device, products that declare only unknown
  models have no device mapping and are not buyer-visible for that device.

## 2026-11-28 — TASK-024 — Missing Devices resolve flow

- Reason: explicit user request. Schema: catalog 0047 (one new table). Details and
  verification in TASK-024; rule BR-INT-003 unchanged.
- Risk: add_device may create a manufacturer the admin types; the list imports
  names from earlier alerts on first load.

## 2026-11-28 — TASK-025 — Tenant scope, 401 responses, failing-test baseline

- Reason: user asked to continue with the remaining improvement list.
- Files: fulfillment/api.py, config/settings.py, integration/catalog_compatibility.py,
  integration/catalog_import.py; tests listed in TASK-025. No schema or dependency
  change. Contract: unauthenticated or expired-token requests now answer 401.
- Verification and the 17 tests left failing on purpose: see TASK-025.
- Risk: clients that treated 403 as "not logged in" now receive 401; new vendor
  offers with open review errors start as draft.
- 2026-11-28 (TASK-025, continued): order acceptance uses the shared image rule;
  export requests name MAP/compatibility reasons; webhook payloads are readable;
  bulk-set-compatibility endpoint and dialog; four owner decisions applied to
  tests; backend suite 1,055 passed, 0 failed. New route:
  POST /api/v1/catalog/products/bulk-set-compatibility/ (CIXCI admin).
- 2026-11-28 (TASK-026): supplier order cancellation fixed for PostgreSQL; shipment
  packages kept (fulfillment 0012); both CSV shipping imports use
  sync_order_progress; vendor images stored where served, never recorded without
  a file, retried hourly; product save invalidates buyer projections instead of
  rebuilding them; buyer webhooks (integration 0011, INT-005); catalog mapping
  endpoints moved to catalog/mapping_api.py; Telco page hook order fixed.
  New routes: /api/v1/integration/buyer-webhooks/ (+ rotate-secret, test,
  deliveries). New tasks: integration.vendor_catalog.retry_images,
  integration.buyer_webhooks.deliver, integration.buyer_webhooks.retry.

## 2026-11-29 — TASK-027 — Telco key removal, PO approval credential check, buyer guide

- Reason: user request after the BeQuick review (TASK-028).
- Files: frontend App.tsx, Telco mock storefront page deleted; backend apps/shared_api.py,
  config/urls.py, tests/test_po_orchestration.py; backend/update_telco_key.py
  deleted; docs/BUYER_API_INTEGRATION_GUIDE.md. No schema, route or dependency change.
- Contract: POST procurement/purchase-orders/ is approved on creation only for a
  request authenticated with a company API key. /telco-cellular no longer exists.
  Buyer schema lists portfolio my_devices/add/remove.
- Verification: backend suite on SQLite (tests, apps) 1,071 passed, 0 failed; the 2 new tests fail on the old code. tsc -b clean.
- Risk: no in-app storefront demo remains; exposed keys stay valid until an
  admin revokes them (ISSUE-018).

## 2026-11-29 — TASK-028 — BeQuick integration feasibility and plan

- Analysis and documents only: docs/bequick-integration-development-plan.md and a
  client summary. No source, schema or rule change.
