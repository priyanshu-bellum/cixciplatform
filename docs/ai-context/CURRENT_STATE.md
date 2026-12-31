# Current state

Active task: TASK-019 — in_progress.

TASK-118 (2026-12-31, not committed): Marketing Studio: an image used only by drafts can be deleted (the drafts let go
of it); drafts and cancelled posts have Delete. Fixes the live 400 on DELETE /marketing/assets/. No migration.

TASK-117 (2026-12-31, pushed to main df56b8c): Marketing Studio caption box has a spark that writes the caption (from typed
words or the product record) and, with AI on, one-click changes (shorter, longer, punchier, emojis, plain, spelling).

TASK-116 (2026-12-31, pushed to main): catalog list takes brands in turn by default with a Sort choice; buyers get
suggestions above their list (GET /catalog/products/recommended/, rules only). No migration.

Local stack cixci-local-copy is running (db, redis, backend 8000, frontend 5173; no celery) with tenant 0018/0019 and
pricing 0007 applied.

TASK-115 (2026-12-31, not committed): Marketing Studio fetches pictures ahead so a chosen image reaches the canvas at
once; left rail instead of the floating dock, line icons, add-panel drawers. Frontend only.

TASK-114 (2026-12-31, not committed): vendor regions (BR-REG-002): onboarding address is the primary distribution
center and gives a new vendor its home region; Add Region saves center + shipping fee + region together; shipping
fees by product. Migrations tenant 0018, 0019 (data) and pricing 0007, applied nowhere. Not checked in a browser.

TASK-113 (2026-12-31, not committed): studio splash plays in full once a day and short after that, loads the first
room behind it, shows the buyer's first product, hands its lamp over to the stage; leaving closes an iris. Frontend only.

TASK-112 (2026-12-31, pushed to main): Marketing Studio makes short videos from a design in the browser (MP4, no sound;
StudioAsset kind video; migration marketing 0003, applied to the local copy only), a post carries images or one video;
Create page showreel dissolves; step trail, confirm on delete/cancel, windows above the dock. No video was sent to a
real network (ISSUE-028).

TASK-111 (2026-12-30, pushed to main): Marketing Studio, a new module (backend apps/marketing, buyer area /studio,
admin tab Settings -> Marketing Studio). Off everywhere until a CIXCI admin switches it on. Migrations marketing 0001 and
0002, applied to the local copy only. Not verified with a real Ayrshare account, a real model key or a real login
(ISSUE-027..029); owner decisions pending.

TASK-109 (2026-12-29, pushed to main): WebP primary images count for buyers; hidden-from-buyers warning.

TASK-108 (2026-12-23, pushed to main): notifications open what they are about; My notifications inbox.

TASK-107 (2026-12-23, pushed to main): drawer Reset, All Devices arrow for My Portfolio devices, My Portfolio newest first.

TASK-106 (2026-12-22, pushed to main): selection drawer improvements; migration catalog 0058.

TASK-105 (2026-12-22, pushed to main): Universal products follow their stated connector (BR-CAT-008); migration catalog 0057.

TASK-104 (2026-12-22, pushed to main): buyer selection shared by the buyer company; migration catalog 0056.

TASK-103 (2026-12-22, pushed to main): buyer selection drawer; device launch visibility and notification (BR-DEV-011).

TASK-102 (2026-12-18, pushed to main): Vendor Audit sync progress; scheduled vendor sync every 4 h with stock fast path
(BR-INT-011). Migration integration 0018.

TASK-101 (2026-12-17, pushed to main): buyer add follow-ups (BR-EXP-002); migration catalog 0055 (data, additive).

TASK-100 (2026-12-17, pushed to main): Product Images downloads read the configured storage; brand dialog links a buyer
company. No migration.

TASK-099 (2026-12-16, pushed to main 2026-12-17): device market scope and buyer eligibility per use (BR-DEV-010).
Migrations devices 0007 (schema) and 0008 (GLOBAL baseline).

TASK-098 (2026-12-15, in progress, uncommitted): Access & Permissions page, capability catalog and company defaults
(BR-TEN-006); check_access no longer has a code fallback. Migration tenant 0017 (data).

TASK-097 (2026-12-15, in progress, uncommitted): sign-in by email code or passkey (BR-TEN-005); new packages; migration
tenant 0016. Browser check with a real device pending.

TASK-096 (2026-12-15, in progress, uncommitted): buyer add is per device; only added devices go out as compatibility
(BR-EXP-002). Migration catalog 0054 (additive). Browser check pending.

TASK-091 (2026-12-14, in progress, uncommitted): client video items (buyer add on product page, back to previous
product, multi-device link BR-INT-009, Vendor Audit page kept). Migration catalog 0053 (additive). Browser check pending.

TASK-089 (2026-12-13, completed, uncommitted): stale MEDIA_REVIEW_REQUIRED kept synced products with images
hidden from buyers (cellhelmet brand); cleared after the image step and by the hourly image task. No migration.

TASK-088 (2026-12-13, completed, uncommitted): CIXCI admin company/user removal (BR-TEN-004): delete, or archive when
business history names the company; users deleted or kept for history without access. No migration.

TASK-078 (2026-12-11, completed, not committed): buyer catalog shows estimated gross profit / margin at MSRP (dashboard
only, never for an API key) and MSRP / Wholesale / MAP price filters. No migration.

TASK-072 to TASK-076 (2026-12-10, completed, pushed in 99985ee): client videos: pending invitations count, admin Product
Images, Vendor Audit No Image/No Devices filters, reload after a deploy, color mapping dropdown. No migration.
TASK-077 (pending): synced products Draft until approved (rule change), data cleanup and admin accounts on the servers.

TASK-071 (2026-12-10, completed, pushed to main 2026-12-10): vendor evidence is built. A vendor sends its own
invoices and credit memos by API or CSV; each line is compared with its statement line (order reference + SKU,
exact to the cent); differences are listed and a CIXCI admin resolves them; a statement with an open difference
cannot move to acknowledged, partially_paid or paid. Company API keys carry finance permissions. Migrations
invoicing 0005 and integration 0016 (additive). Backend 1,323 passed. Open points: ISSUE-026.

TASK-070 (2026-12-09, completed, pushed to main 2026-12-09): MAP is enforced only while the vendor's MAP switch is on;
product CSV row errors no longer print the Buyer Wholesale price. No migration. Backend 1,310 passed.

Commit state (2026-12-09): TASK-065 to TASK-069 were committed together and pushed to main at the user request;
notes below that say uncommitted for these tasks predate that commit. The Word files in docs/ stay untracked.

TASK-069 (2026-12-09, completed, uncommitted): the CIXCI admin answered the ten second follow-up questions. Built:
vendors no longer receive the Buyer Wholesale price of an order; the agreement expiry notice is also an email and is
not sent after an approved renewal. Written for the admin: docs/CIXCI_Vendor_Evidence_Format_Proposal.docx. No
migration. Backend 1,304 passed. Waiting on the admin: the proposal, shipping 8 (a), partial refunds.

TASK-068 (2026-12-09, completed, uncommitted): a product without an image is a Draft by default (vendor sync), a CIXCI
admin may activate it anyway (audited), a Draft held only for its image activates when sync stores one, Vendor Audit lists it under Draft and No Image (BR-MED-002). No migration.
Backend 1,295 passed; makemigrations --check clean; frontend build passes. Existing Active products without an image are
unchanged until the `draft_products_without_image --apply` command is run (local copy: applied to Local QA Vendor only).

TASK-067 (2026-12-09, completed, uncommitted): company API keys stored as a hash (migration integration 0015, not
reversible), invoice CSV export, monthly draft run started by an admin, vendor finance guide draft. Local copy has every
migration applied and was checked in headless Chrome as admin, buyer and vendor. Backend 1,287 passed. Local stack
cixci-local-copy is running (db, redis, backend 8000, frontend 5173; no celery).

TASK-066 (2026-12-09, completed, uncommitted): the CIXCI admin answered the nine follow-up questions. Built: invoice
amounts in cents, invoice numbers from 1000 given at issue (one series), return adjustments on invoices and statements,
buyers cannot enter a vendor return outcome, no restocking fees, order totals at Buyer Wholesale, buyer commission
agreements with expiry to Standard and a 60-day notice. Migrations invoicing 0004, pricing 0006 (applied nowhere).
Backend 1,283 passed. MAP, shipping, vendor evidence format and partial refunds are asked again in
docs/CIXCI_Admin_Second_Follow_Up_Questions_Pricing_Invoicing_Vendor_Finance.docx.

TASK-065 (2026-12-09, in_progress, uncommitted): GlitchTip error tracking for test and live
(self-hosted on the app server, errors.cixci.com -> 34.70.87.253). Compose, nginx block,
backend and frontend integration are in the repository and verified against a local
GlitchTip; nothing is deployed. Server steps: deploy/glitchtip/README.md.

TASK-064 (completed): the nine answers arrived; see TASK-066.

TASK-063 (2026-12-09, completed, pushed to main 2026-12-09): finance sync switch (default off), stated
currency only, finance record history, failed webhook events handled on redelivery, and
the Standard Buyer Commission rate as a CIXCI admin setting (Settings -> Commission).
Migrations integration 0014, pricing 0005. Backend 1,250 passed.

TASK-062 (2026-12-09, completed, pushed to main 2026-12-09): finance hardening (price change audit, feed
nulls keep prices, admin-only approvals, vendor+SKU lookups, fixed purchase order facts,
issued-only documents for counterparties, incremental Balaji finance sync). No migration.
Backend 1,234 passed. Follow-up questions are with the CIXCI admin
(docs/CIXCI_Admin_Follow_Up_Questions_Pricing_Invoicing_Vendor_Finance.docx).

TASK-059/060/061 (2026-12-09, completed, pushed to main 2026-12-09): one Buyer Wholesale calculation and
catalog price by buyer mode; buyer invoices and vendor statements from delivered order
lines (never twice); Vendor Financial API statements/lines/responses. Deploy needs
migrations media 0003, invoicing 0002 and 0003 (dry-run on the clone passed, rolled back).
Backend 1,216 passed.

TASK-058 (2026-12-08, in_progress, pushed to main 2026-12-09): client replied to the 14 questions
(docs/..._reply.docx); decisions in BR-PRC-003 / BR-INV-002; invoice lines now at Buyer
Wholesale. Six answers need a follow-up question (listed in TASK-058) before their work.

TASK-057 (2026-12-08, completed, pushed to main 2026-12-09): vendor products keep every feed image;
hourly retry adds missing ones. Deploy needs migration media 0003. Client questions:
docs/CIXCI_Client_Questions_Pricing_Invoicing_Vendor_Finance.docx (14, awaiting answers).

TASK-056 (2026-12-08, in_progress, pushed to main 2026-12-09): buyers no longer get the vendor
wholesale price on returns; match results stay in the caller's own job; invoices are
editable only as drafts and invoice actions are audited. No migration.

TASK-055 (2026-12-08, pending): read-only comparison with the client's pricing,
invoicing and vendor invoice API documents; gaps and three security findings in TASKS.

TASK-054 (pending): user decisions listed in TASKS (brand/export/shipping-fees vendor
names, SKU/quantity rules, phone).
TASK-053 (2026-12-08, completed, pushed): admin catalog MSRP filter restored.
TASK-052 (2026-12-08, completed, pushed): buyers never see vendor names
(BR-TEN-003); open decisions: brand = vendor name, export vendor columns, shipping fees tab.

TASK-051 (2026-12-07, completed, pushed): buyer told about each vendor's
shipment at once (webhook order.vendor_shipped/vendor_delivered, in-app), shipment_progress.

TASK-050 (2026-12-07, completed, pushed): Orders page search and filters
(status, placed date, vendor answer, vendor, buyer) per role; server-side on the order
list; filter-options endpoint.

TASK-049 (2026-12-07, completed, pushed): order Shipping Information card lists
every vendor's shipment on multi-vendor orders (frontend only).

TASK-048 (2026-12-06, completed, pushed): ZIP must match the state at order intake
and correction; buyer API schema updated. SKU/quantity correction awaits user rules.

TASK-047 (2026-12-06, completed, pushed): buyers see each API vendor's answer to
their order, get notified of refusals and can correct the shipping address and resend
(panel: Buyer Company admin; API: company key). Deploy needs migration routing 0015.

TASK-046 (2026-12-05, completed, pushed): activity tabs scroll; unsent order attempts
appear in Vendor Activity.

TASK-045 (2026-12-05, completed, pushed): Brand filter lists the caller's catalog
brands; `sync_vendor_brands` command (run with --apply on test/live when approved).

TASK-044 (2026-12-05, completed, pushed bd71eb3): client video fixes (preview format, MSRP
filter removed, return received date, returns/handoffs order, export selected returns).

TASK-043 (2026-12-05, completed, pushed 2c741f3): Integration → Vendor Activity (vendor API
traffic both ways, masked bodies, order trace); deploy needs migration integration 0013.

TASK-042 (2026-12-05, pushed 12a95ef): supplier dispatch keeps the provider's error message and
request id; Balaji drop-ship payload sends state codes, no country, no empty fields.

TASK-041 (2026-12-05, completed, pushed f6d841d): commerce profile JSON config editor;
webhook Register/Rotate/Test for any vendor whose config names its registration API.

TASK-040 (2026-12-05, completed, pushed fe675ac): Balaji commerce profile saves with the
Balaji template; Ship to selectable; Register/Rotate/Test webhook with Balaji's API.

TASK-039 (2026-12-04, completed, pushed 0fe8ccb): commerce profile lists the vendor's
catalog connections; webhook URL available before the vendor's signing secret.

TASK-038 (2026-12-04, completed, pushed e1418dc): client video fixes (search, dashboard
totals, device categories, alphabetical dropdowns, template-format product export).

TASK-037 (2026-12-04, completed, pushed a5fd1ea): vendor isolation on order suborders/
manual export, no placeholder addresses, dispatch retry re-reads setup.

TASK-036 (2026-12-04, completed, pushed 10e6a53): API-accepted orders now show their items,
pass vendor shipping CSV imports and reach manual/scheduled vendor exports.

TASK-035 (2026-12-03, completed, pushed 47a3bdc): maintenance mode (Settings → Maintenance);
admins keep access, others and API keys get 503 until the end time; deploy needs tenant
0015 and a recreated celery-beat (new scheduler in docker-compose.prod.yml).

TASK-034 (2026-12-03, completed, pushed 47a3bdc): Integration → API Activity lists every
API-key request (company, key, endpoint, status, error reason) for CIXCI admins; needs
migration integration 0012 on deploy; 90-day daily purge.

TASK-033 (2026-12-03, completed, pushed): category rule edits refresh Vendor Audit screens and
re-check stored required-answer review notes immediately (no status change).

TASK-032 (2026-12-03, completed, pushed): Universal types outside a category show by name inline
in the Vendor Audit drawer (untick to remove, or confirmed Allow for category); new read-only
`universal_device_types` on product serializers.

TASK-031 (2026-12-02, completed, pushed, not deployed): watch bands — configurable series → category
mapping, multi-size watch case values and admin-approved size-text mappings (catalog 0051).

TASK-030 (2026-12-02, completed, pushed 499d777): system colors default Active (+ migration
catalog 0050), combination matrix shows labels, category editor names non-Active eligible
types, device Compatible Products category filter follows supported categories.

TASK-029 (2026-12-02, completed, pushed e047978, not deployed): Balaji API is
complete (1,766 rows, 0 dropped); 71 speakers/headsets were held by a Required Charging
Interface the feed lacks. Required answers now gate activation, not import (Draft +
review, BR-CAT-005). Vendor Audit gains Not imported view, Draft activation, name
override, multi-color mapping, all-image compare; Missing Devices gains launch date and
exact-name auto-resolve (BR-INT-004). Not imported rows get a step-by-step dry-run
import check and import with admin corrections (field_overrides). Needs catalog
migrations 0048 and 0049 before deploy; both applied on the local clone only.

TASK-027 and TASK-028 (2026-11-29, completed, pushed to main): BeQuick
feasibility and plan (docs/bequick-integration-development-plan.md, nothing
implemented); Telco mock storefront page removed (it embedded an API key); PO
create-time approval needs a real API-key credential; buyer API guide
corrected. ISSUE-018 open: the exposed Telco keys are still in Git history and must
be revoked on every environment by an admin.

Commit state (2026-11-28): TASK-020 to TASK-024 are on origin/main (3c1f8eb,
eee846d, 3b3bd52, a1cf653, f4fb534, 0df3689), pushed at the user's request. Notes
below that say "uncommitted" for these tasks predate those commits. TASK-025 is on
local branch fix/tenant-scope-and-test-baseline, not pushed: backend suite 1,055
passed, 0 failed (was 55 failed). It also fixes order acceptance for vendor JPEG
products and adds bulk compatibility values in Vendor Audit. TASK-026 is on the
same branch, not pushed: PostgreSQL-only cancellation fix, shipment packages,
shared CSV order progress, vendor image storage/retry, lazy buyer projections and
buyer webhooks (migrations fulfillment 0012, integration 0011).

TASK-024 (2026-11-28, completed, uncommitted): Missing Devices is backed by
VendorDeviceMapping (catalog 0047, applied to the local copy only); adding or
linking a device maps the declaring products, clears their review flag and is
reused by later syncs. Page rewritten.

TASK-023 (2026-11-28, completed, uncommitted): provider device names that are not
in the Device Catalog are no longer auto-created; they go to Missing Devices
(BR-INT-003). Earlier auto-created devices were not touched.

TASK-022 (2026-11-28, completed, uncommitted): any Device Type an admin sets Active
can be listed by a category and matched (BR-CMP-002); the fixed phone/tablet/
smartwatch list now only scopes a provider's bare "Universal". Local stack is up
(backend 8000, frontend 5173, db, redis; celery deliberately stopped) with
fulfillment 0011 applied to the local copy.

TASK-021 (2026-11-28, completed, uncommitted): EasyPost carrier tracking for
CSV-uploaded shipments with an admin screen (Integrations → Carrier Tracking), a
signed webhook receiver and a polling safety net; Balaji shipment events now follow
the documented contract and reach the buyer. Migration fulfillment 0011 is NOT
applied anywhere. No EasyPost or Balaji call was made; see TASK-021 for what a
real key must still prove.

TASK-020 (2026-11-28, completed, uncommitted on branch perf/compat-sync-and-audit-seeding):
Vendor Audit no longer resubmits Universal/Feature matches as manual selections
(BR-CAT-004); compatibility mapping and audit writes are batched, device batches
reconcile each product once, vendor images download in parallel. Same 55
pre-existing backend failures before and after; 9 new backend and 1 new browser
test pass. Client server data not inspected; see TASK-020 for the review command.

TASK-019 (2026-11-28): app-wide presentation polish through the MUI theme, pill page
tabs scoped in AppLayout and a refreshed dashboard; admin routes verified on the
local stack, buyer/vendor sessions still to be checked. Uncommitted.

Earlier: TASK-018 — completed.

Latest change (2026-11-27): Device Catalog main view redesigned (TASK-018), same
presentation-only scope as TASK-017. Local dev frontend must be built with
--build-arg VITE_API_URL=http://localhost:8000/api/v1 or login requests miss the backend.

Earlier: TASK-017 — completed.

Latest change (2026-11-27): presentation-only redesign of the Product Catalog page,
ProductCard, ProductFilterBar and ManageProductDialog (see TASK-017). No API, schema,
rule or dependency change. tsc clean; dev compose frontend image fb494b1aac34 running
(frontend 200, backend 403 unauthenticated); celery container left stopped. Source
and docs are uncommitted; real-data visual review by the user is pending.

Earlier: TASK-016 — completed.

Latest fix (2026-11-22): Vendor Audit's mapping panel now has a direct Configure
manual mapping action into the shared category editor. The reported Nimbus9 bundle
is Phone Attachments/Feature Based with archived imported evidence. Explicit Hybrid
save reveals the canonical picker immediately; source payloads remain separate.
Preserves BR-CAT-003; no automatic global rule change or actual local product remap.
Checks: 13/13 browser tests, 19/19 audit API tests, targeted UI/test lint and frontend
TypeScript/Vite/Docker builds pass. Fresh inventory memory check: 0 errors/warnings.
Local frontend image 400041945104 is running; frontend/backend HTTP 200, DB/Redis
healthy. Follow-up source/tests/docs are uncommitted; no push or remote operation.

Updated 2026-11-22. Vendor Product Audit phases 1/2 are local commits 86cd89d and
5e1d544; phase 3 implements the admin tab, category/rule side panel, manual Hybrid
mapping and explicit per-product Universal controls. No push or VM deployment.
Use /catalog?tab=vendor-audit on local admin login; buyer roles remain excluded.

Earlier TASK-015 verification: 26 Django/SQLite + 26 isolated PostgreSQL + 11 browser tests
pass; targeted new-UI lint and frontend builds pass. Real local admin audit APIs
and Telco/Kaseory buyer API/UI pass. Fresh inventory/memory final gate is recorded
in VERIFICATION.md. No schema/dependency additions. Full suite is not green:
14 import regressions predate TASK-015 and remain ISSUE-013.

User-confirmed policy: new feed brand relationships are authorized_distributor.
Manual models require Device Specific/Hybrid; Feature Based rule changes are
explicit through the shared editor. Category changes collect required answers and
scope atomically. Universal is per product with deliberate approved types, never
an inferred all-types fallback. Global rules are not automatically changed.

TASK-014 remains open: latest local counts are 1,220 products, 19 without primary,
574 unlinked sources and 657 source reviews. Existing 1,201 local primaries have
files. Missing images cannot all be described as download failures. Telco/Kaseory
Balaji brand results are positive; every product mapping is not yet certified.
ISSUE-014 tracks media persistence/retry gaps. No fresh provider sync in TASK-015.

Live is explicitly out of scope. Test VM uses user browser SSH; direct laptop SSH
failed publickey. Uploadable test-only read-only diagnostic is ready, not executed
on VM. Earlier pending reviews remain in TASK-002–008, TASK-010/012. Source-backed
history is retained in [archive](history/TASK-014-prior-session.md).
