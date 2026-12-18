# External integrations and vendor commerce

Purpose: company B2B credentials/storefront identity, generic connection records,
durable supplier catalog synchronization, commerce dispatch/polling and signed
webhooks/finance mirrors. Features INT-001/002/003/004 and EXP-002.

TASK-015 phase 1 (2026-11-21): [catalog_onboarding](../../../backend/apps/integration/catalog_onboarding.py)
shares audited activation/brand fallback across API/import/sync. Connection creation
activates draft/pending_setup; sync only draft after admin validation. Missing active
brands get authorized_distributor links; inactive decisions are preserved (BR-INT-002).
Brand keys follow existing whitespace/case normalization. Balaji template now uses
200 rows/page and 100,000 rows/day; validation ceilings 500/100,000 do not override
provider-enforced quotas. Existing saved configs are not rewritten automatically.
Vendor declaration parsing receives None; canonical product/mapping validation still
runs. [Phase 1 tests](../../../backend/tests/test_vendor_import_phase1.py) use Django TestCase.

TASK-015 phase 2: [catalog_notifications](../../../backend/apps/integration/catalog_notifications.py)
creates in-app review messages only for active CIXCI admins when a page commits
review rows. Actual model fields are event_type/link/source_record_id/audit_reference
(not notification_type/action_url). WebSocket notification is published after commit.
Links target `/catalog?tab=vendor-audit&vendor=<uuid>`; retries of completed pages do
not send duplicate messages. No buyer notification or email is sent by this helper.

## Entry points and files

[urls](../../../backend/apps/integration/urls.py), [models](../../../backend/apps/integration/models.py),
[commerce models](../../../backend/apps/integration/commerce_models.py),
[storefront models](../../../backend/apps/integration/storefront_models.py),
[authentication](../../../backend/apps/integration/authentication.py).
Catalog: catalog_api/config/sync/import/media/transport/secrets plus catalog_brands_api.
Commerce: commerce_api/config, order_dispatch, shipment_poll, webhook_receiver,
webhook_handlers, webhook_dispatch, finance_sync, operations_api and tasks.
All exact paths are in [codebase map](../CODEBASE_MAP.md); generic connection/API-key/
webhook viewsets live in [shared_api](../../../backend/apps/shared_api.py).
Frontend: IntegrationPage, VendorCatalogPage and VendorCatalogConsole/ConfigEditor.

## Workflow, API and data

API key resolves active company and authorized active entity user; it never rehomes
users. Every /api/ request presenting a `cixci_key_` token (also rejected/unknown keys)
is recorded in ApiRequestLog (metadata; error text up to 2 KB for 4xx/5xx; 90-day
purge) and shown to CIXCI admins under Integration → API Activity (TASK-034).
Vendor API traffic in both directions is recorded in VendorRequestLog when callers set a
`vendor_activity` context around `request_json` (and by the webhook receiver), shown under
Integration → Vendor Activity with an order trace (TASK-043, BR-INT-006). Admin saves vendor API mode, approved brand and validated config/credentials
→ transaction creates durable sync → after-commit task publication → page budget/
cursor/lease processing → durable raw source/review and canonical Product adapter
→ (TASK-063: the hourly finance sync needs `finance_sync_enabled`; finance payloads are versioned in
`VendorFinanceRecordVersion` and an older payload never overwrites a newer record; a failed webhook event is handled again on
redelivery. TASK-062: a null price in a feed row keeps the stored price; the Balaji finance poll is incremental, resumes after the
page limit as `incomplete`, and releases lost runs) image processing (every feed image is kept, BR-INT-007; `MediaAsset.source_urls` records which feed URLs are stored and the hourly retry tops products up, TASK-057). Commerce profiles bind connection/config versions → frozen
order facts → supplier dispatch/response/retry → incremental shipment poll or signed
webhook → scoped handoff evidence. Outbound event rows retain retries; finance/
return sync upserts provider mirror records.

[API](../reference/api/integration.md), under `/api/v1/integration/`; signed receiver
`webhooks/{receiver_id}/` is a plain Django view. [Schema](../reference/schema/integration.md)
contains 19 models across general, storefront and commerce files: catalog
connection/item/run/budget, company keys, storefronts, commerce profiles/dispatches/
polls/receipts/outbound deliveries and finance/return records.

## Rules, security, tests and precautions

BR-INT-001, BR-WHK-001, BR-EXP-001, BR-TEN-001, BR-SRC-001. Preserve MultiFernet
key-ring encryption/redaction, HTTPS-only public-target DNS pinning, body bounds,
no unsafe credentials/redirects, durable idempotency, after-commit publication,
replay handling and supplier/entity scope. Do not log credentials or decrypt
provider data into documentation. Dedicated queues require actual worker consumers.

Scheduled catalog syncs (TASK-102, BR-INT-011): every `sync_interval_hours` (default 4), full reads unless
`delta_sync`; stock-only rows go through `catalog_import.apply_stock` instead of the full product update; Vendor
Audit polls `/catalog/products/vendor-sync-status/` for the running run.

Tests: [catalog sync](../../../backend/tests/test_vendor_catalog_sync.py),
[media](../../../backend/tests/test_vendor_catalog_media.py),
[admin commerce](../../../backend/tests/test_cixci_admin_commerce.py),
[operations](../../../backend/tests/test_vendor_operations.py),
[webhook/shipment](../../../backend/tests/test_webhook_and_shipment.py),
[outbound](../../../backend/tests/test_outbound_webhook.py),
[Balaji](../../../backend/tests/test_balaji_integration.py),
[API keys](../../../backend/tests/test_api_keys.py).
ISSUE-008 key/schema exposure, ISSUE-010 index drift, ISSUE-011 queue/default risk.
Preserve pre-existing catalog_import.py WIP; bulk brand creation bypasses dropdown
signals and needs cache/flow verification in its own task. No live provider run was
performed in memory initialization; generic CRUD is not universal connector execution.

TASK-067 (BR-INT-008): `CompanyAPIKey` holds `token_hash` and `token_prefix` (migration integration 0015 hashes existing
keys and drops the plain column; not reversible). Look a presented key up with `CompanyAPIKey.for_token(value)`; the
instance created with `token=` carries the full key in memory only. The key list shows the prefix.
Tests: [key hash](../../../backend/tests/test_company_api_key_hash.py).

TASK-068 (BR-MED-002): `ingest_rows` adds review note NO_VENDOR_IMAGE to a new row that lists no image, which makes the
product a Draft; deferred image tuples carry a fifth value (product created by this row) and `_process_deferred_images`
drafts the created products that still have no primary image. The hourly image retry never changes a status.

TASK-071: `CompanyAPIKey.finance_permissions` (migration 0016, default all three: `finance:read`, `finance:submit`,
`finance:dispute`). Only the Vendor Financial API reads it (`invoicing/vendor_evidence_api.require_key_permission`); no
other route is limited per key. An admin sets it when the key is made (Integration page) or by PATCH.
