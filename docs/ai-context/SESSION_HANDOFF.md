# Session handoff

Active task: TASK-019 — in_progress.

TASK-118 (2026-12-31, uncommitted): backend marketing/api.py, tests/test_marketing_studio.py; frontend studio api.ts,
ui.tsx (ConfirmButton), studio.css, views/{LibraryView, ComposeView, PostsView}.tsx. Next: push on request; deploy.

TASK-117 (2026-12-31, pushed to main df56b8c): backend marketing/{captions,api}.py, tests/test_marketing_studio.py; frontend
studio views/ComposeView.tsx, ui.tsx, studio.css, tests/studio-preview-harness.tsx. Next: user review; try the
changes with a real model key; commit on request. TASK-114, 115, 116 are pushed to main (ab49146, eca5b80, 062653f, cac23b6).

TASK-116 (2026-12-31, pushed to main): backend catalog/api.py, tests test_catalog_brand_mix.py + test_buyer_recommendations.py;
frontend catalog/{ProductFilterBar, AllProductsTab, CompatibilityTab, RelatedProducts, RecommendedProducts}.tsx; also
frontend/tests/regional-preview{.html,-harness.tsx} (TASK-114 preview), backend/schema.yml regenerated. Next: the
client questions (TASK-114 / ISSUE-030..032) go to the owner; user checks with real logins; commit on request.

TASK-115 (2026-12-31, uncommitted): frontend pages/studio {api.ts, ui.tsx (Icon), StudioApp.tsx, studio.css,
editor/useImages.ts, editor/Panels.tsx, views/CreateView.tsx, views/EditorView.tsx}. Next: user review; commit on request.

TASK-114 (2026-12-31, uncommitted): backend tenant/{region_setup.py (new), models, serializers, views, services,
regional_api}.py, migrations tenant 0018_region_setup + 0019_primary_distribution_centers, pricing/{models, api,
services}.py + migration 0007_region_setup, tests/test_vendor_region_setup.py; frontend pages/regional/{regionalForms.ts,
DistributionCenterFields.tsx, ShippingFeeFields.tsx (new), RegionUpdateDialog, DistributionCenterDialog,
ShippingFeeDialog}.tsx, RegionalPage.tsx, StubPages.tsx (labels). Next: start the local copy, confirm the database
name, migrate, walk the Add Region steps as admin; owner answers ISSUE-030; regenerate schema.yml; commit on request.

TASK-113 (2026-12-31, uncommitted): frontend pages/studio Splash.tsx, StudioApp.tsx (lamp, splash wall, exit iris,
first-room fetch), studio.css, editor/engine.ts (cutOut). Local frontend image rebuilt. Next: user review; commit on request.

TASK-112 (2026-12-31, pushed to main f7bd991): backend apps/marketing {models, api, publishing, ayrshare}.py, migration
0003_studio_video, tests/test_marketing_studio.py (20); frontend pages/studio editor/{motion.ts, video.ts,
VideoMaker.tsx} new, editor/engine.ts (layer zoom, doc.motion), views/{EditorView, ComposeView, LibraryView, PostsView,
CreateView}.tsx, StudioApp.tsx (step trail), ui.tsx (PlayMark, VideoPlayer, ConfirmButton, Modal through a portal),
api.ts, studio.css, tests/studio-preview-harness.tsx; reference/schema/marketing.md re-rendered. Local copy: 0003
applied, frontend image rebuilt. Next: user tries Make video in the editor on the local copy; commit on request;
deploy needs migrate and a frontend build; a real Ayrshare video test stays open (ISSUE-028).

TASK-111 (2026-12-30, pushed to main): new backend/apps/marketing/* (models, api, access, facts, captions,
publishing, ayrshare, http, secrets, tasks, migrations 0001-0002), config/{settings,urls}.py, tenant/capability_catalog.py,
tests/test_marketing_studio.py; frontend pages/studio/* (StudioApp, Splash, api, ui, studio.css, views/*, editor/*),
pages/settings/MarketingStudioPanel.tsx, StubPages (Settings tab), App.tsx (/studio/*), Sidebar (buyer entry),
tests/studio-preview*; scripts/render-ai-context-reference.mjs (marketing group). Local copy: marketing migrations
applied; studio still switched off there. Next: the user signs in as admin on the local copy, Settings -> Marketing
Studio: switch on platform and a buyer, paste the Groq key, then opens /studio as that buyer; owner decisions in
ISSUE-027; a real Ayrshare test (ISSUE-028); commit on request; deploy runs migrate and needs a restarted Celery
worker and beat (new tasks).

TASK-109 (2026-12-29, pushed to main): backend media/readiness.py, catalog/{api,vendor_audit}.py,
tests/test_webp_primary_image.py; frontend dialogs/ManageProductDialog.tsx. Next: images for the 60 imageless Active products.

TASK-108 (2026-12-23, pushed to main): frontend lib/notificationLinks.ts, components/notifications/MyNotifications.tsx,
NotificationBell, NotificationsPage, catalog/{CatalogPage,VendorAuditTab}, StubPages (Settings ?tab); backend
integration/catalog_notifications.py, tests/test_vendor_audit_api.py. Next: user decides where the buyer commission notice opens.

TASK-107 (2026-12-23, pushed to main): frontend DevicesPage, devices/DeviceCards, catalog/selection/{SelectionRow,
BuyerSelectionDrawer}. Next: Pixel 9 Pro XL case SKU still needed.

TASK-106 (2026-12-22, pushed to main): backend catalog/{models,buyer_selection_api,api}.py, migration 0058, tests;
frontend catalog/selection/{BuyerSelectionDrawer,SelectionRow,SelectionByDevice}.tsx, {buyerSelection,fly,useAddJobs}.ts,
BuyerSelectionProvider.tsx, CatalogPage (data-product-page), AllProductsTab (no Edit for buyers). Next: deploy runs migrate.

TASK-105 (2026-12-22, pushed to main): backend catalog/compatibility_engine.py, migration 0057,
tests/test_universal_connector_rule.py. Next: after deploy read audit catalog.compatibility.universal_connector_rule.

TASK-104 (2026-12-22, pushed to main): backend catalog/{models,buyer_selection_api,api}.py, migration 0056,
tests/test_buyer_shared_selection.py; frontend catalog/selection/{BuyerSelectionProvider.tsx,buyerSelection.ts,
BuyerSelectionDrawer.tsx}. Next: deploy runs migrate; check the list on two devices on testnew.

TASK-103 (2026-12-22, pushed to main): backend catalog/api.py selection_devices, devices/{views,models,services}.py,
tests test_device_launch_for_buyers + test_buyer_export_followups; frontend catalog/selection/*, CatalogRoute, catalogMemory,
CatalogPage, CompatibilityTab, RelatedProducts, BuyerAddButton, hooks/useBuyerAddProduct, index.ts, DevicesPage;
BuyerDevicePicker and dialogs/ExportDialog removed. Next: headphones (live config + SKU).

TASK-102 (2026-12-18, pushed to main): backend catalog/api.py (vendor_sync_status, last sync), integration/{models,
catalog_sync,catalog_import,catalog_api,catalog_config}.py, migration integration 0018, tests/test_vendor_catalog_sync.py;
frontend catalog/{VendorSyncControls.tsx,VendorAuditTab.tsx,vendorAuditData.ts}, components/VendorCatalogConsole.tsx.
Next: test env interval 24 h; after deploy check run time and stock_updated_count on live.

TASK-101 (2026-12-17, pushed to main): backend catalog/api.py (product_devices added_at, list_jobs search),
migration catalog 0055, tests/test_buyer_export_followups.py; frontend catalog/{buyerDevices.ts,BuyerDevicePicker,
ExportJobsTab,hooks/useBuyerAddProduct,dialogs/ExportDialog,dialogs/ExportJobDetailDialog}. Next:
deploy runs migrate; read audit catalog.export.pre_rule_added_devices; client rechecks the SKUs on the 17 Pro Max.

TASK-100 (2026-12-17, pushed to main): backend apps/shared_api.py (_read_stored_file, BuyerProductImagesViewSet
downloads), tests/test_buyer_product_images.py, tests/test_device_market_scope.py; frontend BuyerProductImagesPage,
pages/devices/{DeviceMarketFields.tsx,deviceMarket.ts}. Next: deploy; admin retries a download.

TASK-099 (2026-12-16, pushed to main 2026-12-17): backend devices/{models,market_scope,services,serializers,views,urls}.py,
migrations 0007-0008, catalog/{compatibility_contract,mapping_api}.py, tenant/models.py, tests/test_device_market_scope.py;
frontend pages/devices/{DeviceMarketFields.tsx,deviceMarket.ts,DeviceCards.tsx}, DevicesPage, catalog/MissingDevicesTab.
Next: deploy runs migrate; admin reclassifies carrier devices; set buyer types (Telco Cellular MVNO).

TASK-098 (2026-12-15, uncommitted on main): backend tenant/{capability_catalog,services,views,serializers,models}.py,
migrations/0017, tests/test_capability_access.py, apps/tenant/test_services.py, tests/test_device_bugs_qa_report.py,
schema.yml; frontend pages/AccessPage.tsx, StubPages (Settings modal), CompanyUsersPage, App.tsx, Sidebar, AppLayout,
GlobalSearch. Next: push on request; deploy runs migrate; browser check of /access as a CIXCI admin.

TASK-097 (2026-12-15, uncommitted on main): backend tenant/{login_models,login_methods,login_views,models}.py,
urls/auth.py, migrations/0016, templates/emails/login_code.html, config/settings.py, requirements.txt (webauthn),
tests/test_login_methods.py, schema.yml; docker-compose.prod.yml, env examples; frontend package.json/lock
(@simplewebauthn/browser), components/security/*, LoginPage, StubPages (Settings), stores/authStore.ts.
Next: push on request; deploy (image rebuild + migrate); real-device check on testnew.

TASK-096 (2026-12-15, uncommitted on main): backend catalog/{buyer_added,api,models,tasks}.py, migrations/0054,
tests/test_buyer_device_scoped_add.py; frontend catalog/{CatalogPage,BuyerAddButton,BuyerDevicePicker,
CompatibilityTab}.tsx, dialogs/ExportDialog.tsx, hooks/useBuyerAddProduct.ts. Next: push on request; deploy runs
migrate; browser check (open a device's products from My Devices, add, check "For <device>" and per-device Added).

TASK-095 (2026-12-14, uncommitted on main): integration/{models,catalog_import}.py, migrations/0017,
catalog/vendor_audit.py, tests/test_review_resolution_sticks.py. Deploy runs migrate.

TASK-094 (2026-12-14, uncommitted on main): frontend catalog/ImageZoom.tsx, dialogs/ManageProductDialog.tsx.

TASK-093 (2026-12-14, uncommitted on main): frontend App.tsx, AppLayout, DashboardPage, charts/DashboardCharts,
vite.config.ts, nginx.conf, lib/formatters (imageAtWidth), image users, CompanyUsersPage, NotificationBell; backend
media/{renditions,views}.py, catalog/{api,models,sample_data}.py, config/{error_reporting,settings}.py, requirements
(+ requirements-dev.txt), Dockerfile; compose files, env examples; tests test_image_renditions, test_list_query_counts,
test_error_reporting. Next: push on request; deploy (no migration); optional GLITCHTIP_TRACES_SAMPLE_RATE=0.05.

TASK-092 (2026-12-14, uncommitted on main): catalog/api.py (create_job, buyer_already_added),
tests/test_buyer_add_once.py; frontend ProductCard, CompatibilityTab, dialogs/ExportDialog, hooks/useBuyerAddProduct.

TASK-091 (2026-12-14, uncommitted on main): backend catalog/{models,missing_devices,mapping_api,vendor_audit}.py,
migrations/0053, integration/catalog_compatibility.py, tests test_missing_device_multi_link.py, test_vendor_audit_api.py;
frontend catalog/{CatalogPage,RelatedProducts,ProductCard,BuyerAddButton,VendorAuditTab,MissingDevicesTab}.tsx,
hooks/useBuyerAddProduct.ts. Next: push on request; deploy runs migrate.

TASK-090 (2026-12-14, uncommitted on main): frontend pages/catalog/RelatedProducts.tsx. Next: browser check, push.

TASK-089 (2026-12-13, uncommitted on main): integration/catalog_sync.py, integration/tasks.py,
tests/test_stored_image_note_cleared.py. Next: push on request; deploy; the hourly image task clears live rows.

TASK-088 (2026-12-13, uncommitted on main): backend apps/tenant/removal.py, tenant/views.py, schema.yml,
tests/test_company_user_removal.py; frontend pages/StubPages.tsx (delete dialog). Next: push on request; deploy.sh
test then live (no migration).

TASK-084/085 (2026-12-13, uncommitted on main): theme/components.ts, index.css (tables); catalog/api.py related
action, schema.yml, tests/test_product_related.py; frontend App.tsx route, CatalogPage, RelatedProducts,
hooks/useUrlPage, AllProductsTab, CompatibilityTab, ProductCard (+css), ManageProductDialog variant, GlobalSearch link.
Next: push on request; deploy.sh test then live (no migration).

TASK-083 (2026-12-13, pushed in e160ff7; live deploy 49 s): docker-compose.prod.yml, backend/Dockerfile, frontend/Dockerfile,
deploy/deploy.sh, test.env.example, live.env.example.

TASK-082 (2026-12-13, pushed in 8ae7c80): apps/global_search.py, config/urls.py, catalog 0052 / devices 0006
migrations, schema.yml; frontend GlobalSearch.tsx, navigation/navItems.tsx, Sidebar, AppLayout, CatalogPage,
DevicesPage, InvoicingPage, CompanyUsersPage; tests/test_global_search.py. Deploy needs migrate.

TASK-080 (2026-12-12, pushed in ec7c1f2): components/layout/PageHeader.tsx, index.css, theme/components.ts,
catalog/dialogs/ManageProductDialog.tsx. Next: push on request (together with TASK-079).

TASK-079 (2026-12-12, uncommitted on main): catalog/{ProductCard,AllProductsTab,CompatibilityTab}.tsx, OrdersPage.tsx,
DevicesPage.tsx, deploy/glitchtip/README.md. Next: push on request.

TASK-078 (2026-12-11, pushed in 6549a05): pricing/services.py, integration/authentication.py, catalog/api.py,
schema.yml; frontend catalog/{profitEstimate.ts, ProductFilterBar, AllProductsTab, CompatibilityTab, ProductCard, types,
hooks/useCatalogFilters, dialogs/ManageProductDialog}; tests/test_buyer_profit_estimate.py. Next: user review, push on request.

TASK-072..076 (2026-12-10, pushed to main in 99985ee): tenant/services.py, CompanyUsersPage.tsx; shared_api.py,
BuyerProductImagesPage.tsx, Sidebar.tsx; catalog/{vendor_audit,api}.py; main.tsx; VendorCatalogConsole.tsx; tests
test_invitation_status_guards, test_admin_product_images, test_vendor_audit_filter_gaps (+ test_vendor_audit_api updated).
Next: deploy (no migration of its own); TASK-077 decisions.

TASK-071 (2026-12-10, pushed to main 2026-12-10): invoicing/{models,evidence,tasks,vendor_evidence_api,
vendor_finance,api}.py + migration 0005; integration/models.py + migration 0016; shared_api.py (key serializer);
frontend pages/invoicing/VendorEvidencePanel.tsx (new), InvoicingPage.tsx, IntegrationPage.tsx; tests
test_vendor_evidence.py (new); docs/VENDOR_FINANCE_API_GUIDE.md. Next: the user sends the admin the reply text in
TASK-071; commit on request; deploy needs migrate (invoicing 0005, integration 0016, plus the earlier pending
ones) and a restarted Celery worker for the new task; open the Invoicing page in a browser as vendor and admin.

TASK-070 (2026-12-09, pushed to main 2026-12-09): catalog/{models,api,services}.py, pricing/services.py;
tests test_map_switch.py (new), test_map_enforcement.py (+1). ISSUE-021 corrected, ISSUE-022 fixed. Next: deploy on
request; before a vendor's MAP switch is turned on, check that vendor's stored MAP values.

Commit state (2026-12-09): TASK-065 to TASK-069 were committed together and pushed to main at the user request;
notes below that say uncommitted for these tasks predate that commit. The Word files in docs/ stay untracked.

TASK-069 (2026-12-09, uncommitted on main): routing/{buyer_view,api}.py, shared_api.py (purchase order reads),
pricing/agreements.py, frontend settings/BuyerAgreementsPanel.tsx (text); tests test_vendor_sees_only_vendor_price.py
(new), test_buyer_commission_agreements.py (+4); docs/CIXCI_Vendor_Evidence_Format_Proposal.docx (user file, built by
a throwaway script from the earlier question document's styles). Gaps are ISSUE-021 to ISSUE-025. Next: the user sends the proposal and
docs/CIXCI_Admin_Third_Follow_Up_Questions_..._Vendor_Finance.docx (three questions) to the admin;
build the evidence routes after approval; shipping after 8 (a); partial refunds after the vendor's answer; commit on
request.

TASK-068 (2026-12-09, uncommitted on main): BR-MED-002. catalog/{api,services,vendor_audit}.py, new command
catalog/management/commands/draft_products_without_image.py, integration/{catalog_import,catalog_sync}.py; frontend
catalog/{VendorAuditTab.tsx,vendorAuditData.ts}; tests test_products_without_image_draft.py (new),
test_vendor_audit_followups.py, test_vendor_audit_api.py. Deploy note: existing Active products without an image stay
Active until `python manage.py draft_products_without_image --apply` is run on that environment (the user decides).
A Draft held only for its image activates by itself when sync or the hourly retry stores one (audit-record based, see
BR-MED-002). Open questions for the owner: buyer visibility of an admin-activated product without an image; activation
after a hand-attached image; Draft instead of Inactive for file uploads without media.

TASK-067 (2026-12-09, uncommitted on main): integration/{models,authentication,api_activity}.py + migration 0015;
shared_api.py (key serializer); invoicing/{api,generation}.py; frontend IntegrationPage, InvoicingPage; tests
test_company_api_key_hash.py, test_admin_followup_answers.py; docs/VENDOR_FINANCE_API_GUIDE.md. Deploy note: integration
0015 drops the plain key column, so run migrate together with the new backend (old code cannot read keys afterwards).
Next: commit on request; second question document to the client; TASK-054 decisions.

TASK-066 (2026-12-09, uncommitted on main, together with TASK-065): invoicing/{generation,api,models,vendor_finance}.py,
numbering.py (new), migration invoicing 0004; fulfillment/api.py; routing/api.py; shared_api.py; pricing/{models,services,
api}.py, agreements.py and tasks.py (new), migration pricing 0006; config/settings.py (beat entry); frontend OrdersPage,
ProcurementPage, InvoicingPage, FulfillmentPage, StubPages, settings/BuyerAgreementsPanel.tsx (new); tests
test_admin_followup_answers.py, test_buyer_commission_agreements.py; docs/BUYER_API_INTEGRATION_GUIDE.md (returns).
Next: user sends the second question document to the CIXCI admin; commit/push on request; deploy needs migrate
(invoicing 0004, pricing 0006, plus the earlier pending ones) and a recreated celery-beat for the new daily task;
then MAP, shipping, partial refunds and vendor evidence after the answers.

TASK-065 (2026-12-09, uncommitted on main, after 3d60890): deploy/glitchtip/ (new),
nginx/cixci.conf, backend config/error_reporting.py (new), config/settings.py,
requirements.txt (sentry-sdk), tests/test_error_reporting.py, docker-compose.prod.yml,
frontend Dockerfile, package.json/package-lock.json (@sentry/react), src/main.tsx,
src/lib/errorReporting.ts (new), test.env.example, live.env.example. Local image
cixci-backend:latest was rebuilt with the new requirement. Next: user adds DNS and asks for
commit/push; server steps in deploy/glitchtip/README.md.

TASK-063 (2026-12-09, pushed to main 2026-12-09): integration/{commerce_models,
finance_sync,webhook_handlers,webhook_receiver,commerce_api,models}.py + migration 0014;
pricing/{models,services,api}.py + migration 0005; frontend IntegrationPage.tsx, StubPages.tsx,
settings/StandardCommissionPanel.tsx; tests test_finance_evidence.py,
test_standard_commission_rate.py, conftest.py. Open user decision: hash company API keys
(a key could then be copied only at creation).

TASK-062 (2026-12-09, pushed to main 2026-12-09): catalog/{models,api,services}.py,
integration/{catalog_import,finance_sync}.py, pricing/api.py, shared_api.py
(PurchaseOrderViewSet), invoicing/api.py, fulfillment/api.py, routing/api.py; tests
test_finance_hardening.py (new), test_map_enforcement.py. TASK-056 to TASK-062 were committed together and pushed to main on 2026-12-09. Next: admin answers to the nine
follow-up questions; deploy on request (pull, rebuild, migrate: media 0003, invoicing 0002/0003).

TASK-059/060/061 (2026-12-09, pushed to main 2026-12-09): pricing/services.py (rate and helpers),
catalog/{models,api,services}.py, tenant/{views,services}.py, routing/api.py;
invoicing/{generation.py (new), vendor_finance.py (new), api.py, models.py}, migrations
invoicing 0002/0003, config/urls.py; frontend InvoicingPage.tsx; tests
test_buyer_pricing_modes.py, test_invoice_auto_generation.py (rewritten),
test_vendor_finance_api.py. Reference docs rendered from
.local-copy/ai-context/inventory-task061.json (invoicing, media, platform). Next: client
follow-up answers (TASK-058 list plus delivery acceptance and PO totals), then returns,
shipping, invoice numbers, agreements, vendor evidence submission and reconciliation.

TASK-058 (2026-12-08, pushed to main 2026-12-09): invoicing/api.py create/preview-from-orders
(Buyer Wholesale unit price and total, one line per product and price),
tests/test_invoice_auto_generation.py (+3). Client reply read from
docs/CIXCI_Client_Questions_Pricing_Invoicing_Vendor_Finance_reply.docx (user file).
Next: user sends the follow-up questions in TASK-058; then pricing (catalog price by
buyer mode, one rate setting, agreements), then invoicing from delivered orders.

TASK-057 (2026-12-08, pushed to main 2026-12-09): integration/catalog_media.py and
catalog_sync.py (all feed images, hourly top-up), media/models.py + migration media 0003
(not applied anywhere, not to the clone either), tests/test_vendor_catalog_media.py.
Client questions doc: https://claude.ai/artifact/2xJWv8KpMxxziUfjf33TtQ and the Word file
in docs/ (user file, untracked). Next: wait for the 14 answers before pricing work.

TASK-055/056 (2026-12-08, pushed to main 2026-12-09): backend fulfillment/api.py
(ReturnRequestSerializer, export-csv, import-returns message), invoicing/api.py
(match-result validation, invoice update/destroy/issue/transition, audit helper),
tests/test_finance_access_fixes.py (new), frontend FulfillmentPage.tsx. No migration.
Local clone: only cixci-local-copy-db-1 was started; nothing written to it. Next: user
answers the open decisions (TASK-055), then pricing, invoicing, vendor finance in that
order; Balaji image sync fix after the image-count answer.

TASK-052/053 (2026-12-08, pushed to main): routing/buyer_view.py (new) and its uses in
routing/api.py, order_filters.py, integration/order_submission.py, fulfillment/
{api,vendor_shipment_events}.py, catalog/{api,mapping_api}.py, shared_api.py,
tenant/serializers.py; tests/test_buyer_never_sees_vendor.py; frontend OrdersPage,
catalog ExportJobDetailDialog and MSRP filter (ProductFilterBar, AllProductsTab,
useCatalogFilters, types). Pushed with TASK-050/051. Next: user decisions in TASK-054; frontend+backend rebuild on test (no migration).

TASK-051 (2026-12-07, pushed to main): fulfillment/vendor_shipment_events.py (new),
fulfillment/tracking.py, integration/buyer_webhooks.py, routing/api.py, schema.yml,
tests/test_vendor_shipment_events.py, OrdersPage.tsx, BuyerWebhooksPanel.tsx, buyer guide.
No migration. Next: full backend suite, commit/push on request.

TASK-050 (2026-12-07, pushed to main): backend routing/order_filters.py (new),
routing/api.py, config/urls.py, schema.yml, tests/test_order_list_filters.py; frontend
pages/OrdersPage.tsx, pages/orders/{OrderFilterBar.tsx,orderFilters.ts}; docs. No
migration. Next: run full backend suite, user review, commit/push on request.

TASK-049 (2026-12-07, pushed to main): frontend/src/pages/OrdersPage.tsx only
(multi-vendor Shipping Information card). Next: frontend rebuild on test/live.

TASK-047/TASK-048 (2026-12-06, pushed to main): backend routing/{accepted_models,models,
acceptance,api,tasks,shipping_correction}.py, migration routing 0015, integration/
{order_submission (new),order_dispatch,buyer_webhooks,vendor_activity}.py,
fulfillment/api.py, tests/test_order_vendor_submission.py; frontend OrdersPage,
BuyerWebhooksPanel; docs/BUYER_API_INTEGRATION_GUIDE.md. Local clone has routing 0015
and a local-only QA user local-qa-buyer-admin@cixci.test with order LOCAL-QA-REFUSED.
TASK-048 adds routing/us_zip.py, acceptance.customer_shipping_errors check, schema
annotations in routing/api.py, BuyerSchemaView entry in config/urls.py, regenerated
backend/schema.yml, tests/test_order_zip_state.py. Next: deploy (pull, rebuild backend/celery/frontend, migrate routing 0015, recreate
frontend); user answers the SKU/quantity correction rules.

TASK-034/TASK-035 (2026-12-03, pushed 47a3bdc, not deployed): API Activity
(integration/api_activity*.py, migration integration 0012, IntegrationPage tab
ApiActivityPanel) and maintenance mode (tenant/maintenance*.py, migration tenant 0015,
config urls/settings, auth login check, docker-compose.prod.yml beat scheduler, frontend
MaintenanceGate/useMaintenance/maintenanceStore/MaintenancePanel, App, AppLayout,
StubPages, apiClient); integration 0010 dependency pinned to tenant 0014. Local clone has
both migrations applied, maintenance left OFF. Next:
deploy = pull, rebuild backend/celery/frontend, migrate, recreate celery-beat.

TASK-029 (2026-12-02, pushed to main): backend catalog/{api,compatibility_values,
mapping_api,missing_devices,models,normalization,vendor_audit}.py, migration 0048, new
command fix_device_spelling, devices/views.py, integration/catalog_import.py, tests
test_vendor_audit_followups.py (new) and test_media.py; frontend VendorAuditTab,
vendorAuditData, MissingDevicesTab, VendorCatalogConsole, browser test + harness.
Next: user review/commit; deploy with `migrate`, then 100% Sync, answer Charging
Interface for the new Speakers/Headphones Drafts and activate; fix_device_spelling dry
run; Missing Devices "Resolve them"; report 3 wholesale = MSRP SKUs to Balaji.

TASK-027/TASK-028 (2026-11-29, pushed to main): changed frontend/src/App.tsx;
deleted the Telco mock storefront page; backend/apps/shared_api.py (PurchaseOrderViewSet.create),
config/urls.py (BuyerSchemaView), tests/test_po_orchestration.py; deleted
backend/update_telco_key.py; docs/BUYER_API_INTEGRATION_GUIDE.md rewritten; new
docs/bequick-integration-development-plan.md. Next: user revokes the Telco keys
(ISSUE-018) and takes the BeQuick questions to the meeting. The BeQuick docx in docs/ is the user's untracked file.

Commit state (2026-11-28): TASK-020 to TASK-024 are on origin/main (3c1f8eb,
eee846d, 3b3bd52, a1cf653, f4fb534, 0df3689), pushed at the user's request. Notes
below that say "uncommitted" for these tasks predate those commits. TASK-025 is on
local branch fix/tenant-scope-and-test-baseline, not pushed: backend suite 1,055
passed, 0 failed (was 55 failed). It also fixes order acceptance for vendor JPEG
products and adds bulk compatibility values in Vendor Audit. TASK-026 is on the
same branch, not pushed: PostgreSQL-only cancellation fix, shipment packages,
shared CSV order progress, vendor image storage/retry, lazy buyer projections and
buyer webhooks (migrations fulfillment 0012, integration 0011).

TASK-024 (completed, uncommitted): catalog/missing_devices.py (new), catalog/
models.py + migration 0047, catalog/api.py (MissingDeviceViewSet), integration/
catalog_{compatibility,import}.py, frontend pages/catalog/MissingDevicesTab.tsx,
tests/test_missing_device_flow.py. Test and live servers need catalog 0047 and
fulfillment 0011 before this code runs there.

TASK-023 (completed, uncommitted): integration/catalog_compatibility.py,
integration/catalog_import.py, catalog/api.py (MissingDeviceViewSet),
tests/test_missing_device_flow.py. ISSUE-013's auto-create part is addressed in
code; its other failing tests are unchanged.

TASK-022 (completed, uncommitted): catalog/compatibility_{contract,engine,commands,
configuration}.py, integration/catalog_compatibility.py, management/commands/
audit_compatibility.py, tests/test_device_type_activation.py. Open owner question:
provider device names that do not exist are auto-created as Phone (ISSUE-013).

TASK-021 (completed, uncommitted): new backend fulfillment/{tracking.py,
easypost.py,tracking_api.py}, migration 0011; changed fulfillment/{models,api,
tasks,carrier_tracking}.py, integration/{webhook_handlers,webhook_receiver,
shipment_poll}.py, routing/api.py; tests test_carrier_tracking.py,
test_balaji_shipment_contract.py, test_shipping_import.py; frontend
pages/integration/CarrierTrackingPanel.tsx, IntegrationPage.tsx, OrdersPage.tsx.
Next: user applies migration on the intended database, sets VENDOR_CATALOG_
ENCRYPTION_KEYS (already required for vendor credentials), saves an EasyPost
test key, registers the webhook and runs one end-to-end shipment.

TASK-020 (completed, uncommitted): backend catalog/{api,vendor_audit,
compatibility_engine,compatibility_commands,compatibility_configuration,
compatibility_import}.py, management/commands/audit_compatibility.py,
devices/views.py, integration/{catalog_import,catalog_media,catalog_sync}.py,
tests/test_compat_selection_and_batching.py; frontend catalog/{vendorAuditData.ts,
VendorAuditCategoryDrawer.tsx,VendorAuditTab.tsx} and the browser test/fixture.
Tests run in the backend image: docker run --rm -v <repo>/backend:/app -w /app
-e DJANGO_SETTINGS_MODULE=config.test_settings cixci-backend:latest python -m pytest.
Next: user review, commit when asked, rebuild local images, then run
audit_compatibility on the client server. Local containers other than cixci_db
were left stopped.

TASK-019 files: frontend/src/theme/components.ts, components/AppLayout.tsx,
components/data-display/StatCard.tsx, pages/DashboardPage.tsx, NotificationsPage.tsx
plus size/flash fixes in the TASK-017/018 files. Next: get buyer and vendor test
logins from the user and review their pages; do not change logic.

Previous (TASK-018):

TASK-018 changed frontend/src/pages/DevicesPage.tsx (main view only) and added
frontend/src/pages/devices/{DeviceCards.tsx,deviceCatalog.css}. Uncommitted. Dev
stack: docker compose -f docker-compose.dev.yml, frontend build needs
--build-arg VITE_API_URL=http://localhost:8000/api/v1; celery left stopped.

Previous (TASK-017):

Changed: frontend/src/pages/catalog/{productCatalog.css (new), ProductCard,
ProductFilterBar, CatalogPage, AllProductsTab, CompatibilityTab}.tsx and
dialogs/ManageProductDialog.tsx. Presentation only. Next: user reviews /catalog on
the dev compose stack (docker-compose.dev.yml, port 5173); adjust styling on
feedback; commit only when asked. Reference images (*.webp in repo root) are the
user's untracked files. Then resume TASK-014.

Previous task notes (TASK-016, completed):

Current objective: direct "Configure manual mapping" action in Vendor Audit's
mapping panel, using the existing category editor. Phone Attachments is Feature
Based; reported bundle's imported model is Archived, not protected. Canonical
Galaxy Z Fold8 exists/available. Only local read-only diagnosis so far; do not infer
physical fit or silently change the shared category. Previous user policy requires
explicit Hybrid before manual models (BR-CAT-003).

Next: targeted frontend action + category/cache refresh; regression opens direct
editor, verifies cancel/no writes, explicitly selects Hybrid then different device
and saves canonical UUID. Build/recreate only local frontend; preserve no-push/live
constraints. See TASK-016; private diagnostic inspect-manual-mapping.py is ignored.

Prior completed work and verification (TASK-015):

Objective: three local audit feature commits with supplied titles and
Co-Authored-By trailer, never push. Phase 1 86cd89d; phase 2 5e1d544; identify phase
3 by git log title "feat: add Vendor Audit tab to catalog page" after final commit.
Inspect current status/HEAD before resuming; preserve any later user changes.

Implemented: audited activation/distributor fallback, six admin audit actions,
source-configured comparison DTO and notifications; Vendor Audit tab/deep link,
scoped filters, single/bulk mapping/review, shared picker, category side panel,
required fields and explicit Universal types. Existing rules editor can open a
target category directly. User explicitly chose Hybrid for Feature Based manual
mapping; audit command now uses normal validation. Invalid choices roll back;
pending future mappings and protected controls are reported separately.

Tests: manage.py test tests.test_vendor_audit_api tests.test_vendor_import_phase1
with DJANGO_SETTINGS_MODULE=config.test_settings: 26 pass. Same pytest selection on dedicated
config.compatibility_test_settings: 26 pass. npm test with existing CIXCI_QA_CHROME:
11 pass, APIs fulfilled by fixtures. Targeted new-UI lint/build pass. Existing
8 memory-tool tests passed. Raw logs remain ignored under
.local-copy/balaji-buyer-fix/phase3-*; VERIFICATION.md records final gates.

Local admin audit HTTP 200; real Telco buyer brand counts 77/40/4 and Kaseory
122/146/181 (ZIZO/Nimbus9/CLICK), dropdown selection not empty; admin tabs hidden.
Local frontend image 2a0c8685d5d2 includes final save/cancel and responsive tabs;
frontend GET/backend OPTIONS 200; DB/Redis healthy. Backend uses source bind.
No migrations, new packages, remote operations or push. Private credentials/tokens
only in ignored artifacts; never print them.

Inspected/changed source: catalog api.py/vendor_audit.py and tests; CatalogPage,
VendorAuditTab/CategoryDrawer/DevicePicker/vendorAuditData and DropdownManagerDialog.
Related module/feature/API/rule/ADR records contain the full file mapping. Commands:
test runners above; frontend build/lint, local compose build/up frontend, fresh
SQL-blocked inventory and node scripts/validate-ai-context.mjs. Requested phase
changes belong in the three local commits; recheck git status for later user work.

Next: optional user review at /catalog?tab=vendor-audit, then resume TASK-014.
TASK-014: 14 baseline import failures and 19 missing primaries/574 unlinked sources
remain. Inspect ISSUE-013/014; do not blindly replay into guessed device/Universal
records or auto-clear invalid rows. Test SSH auth failed; user browser SSH must run
scripts/diagnose-test-vendor-catalog.sh after upload. Script verifies test bind and
test DB then forces read-only SQL; no live work. Test output is needed before
claiming remote repair. Earlier history: [archive](history/TASK-014-prior-session.md).
