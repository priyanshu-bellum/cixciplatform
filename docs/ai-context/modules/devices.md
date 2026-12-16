# Device catalog and buyer portfolios

Purpose: governed device reference truth, feature/capability evidence, lifecycle and
shared buyer My Devices. Features DEV-001/002.

## Entry points, workflow and files

[models](../../../backend/apps/devices/models.py), [views](../../../backend/apps/devices/views.py),
[serializers](../../../backend/apps/devices/serializers.py), [services](../../../backend/apps/devices/services.py),
[tasks](../../../backend/apps/devices/tasks.py), [URLs](../../../backend/apps/devices/urls.py).
Frontend [DevicesPage](../../../frontend/src/pages/DevicesPage.tsx); shared
compatibility options also feed catalog editors.

Reference CRUD/import validates types/manufacturers/features/lifecycle and canonical
compatibility values. Portfolio add/remove checks capability and company/entity,
updates references, freezes snapshots/change history, and directly calls projection
recalculation for affected users. Event helper is not a universal event bus.
Hourly task updates lifecycle by dates; buyer reads also apply eligibility rules.

## API, data and dependencies

[Routes/actions](../reference/api/devices.md): `/api/v1/devices/`, portfolio
`my_devices/`, `add/`, `remove/`, `history/`, `snapshots/`.
[All entities](../reference/schema/devices.md): Device, DeviceType, Manufacturer,
feature groups/values/assignments, capability profiles/evidence, normalization/
quality records, compatibility markers, portfolio references/snapshots/changes.
Dependencies: tenant authority, audit, catalog canonical value contract and projections.

## Market scope and buyer eligibility (TASK-099, BR-DEV-010)

`market_scope.py` is the only place deciding whether a buyer company may use a device for ACCESSORY_SUPPORT,
DEVICE_SALES or BYOD_SUPPORT: `eligible(queryset, company, purpose)` (one SQL query with an EXISTS-style subquery on
the active DevicePurposePolicy) for lists, `decide(company, device, purpose)` with a reason for single checks. It is
used by the buyer device list, add_device_to_portfolio and catalog `entity_portfolio_device_ids` (so catalog,
projection and exports follow it). Policies store exceptions only, versioned by `superseded_at`. Scope, brand and
policy changes mark only buyers holding the device stale. MarketOwner is a brand label; `linked_company` makes an
onboarded buyer the brand's own company. Tests: [market scope](../../../backend/tests/test_device_market_scope.py).

## Rules, security, tests and precautions

BR-DEV-001, BR-SRC-001, BR-CMP-001. Portfolios share company/entity data; do not
reintroduce per-user visibility by blindly inheriting the triad mixin. Projection
keys still include a user. Empty portfolio is valid. Never rewrite capability
evidence from accessory guesses. Check launch-date/archive rules on both mutation
and read paths. ISSUE-007 records direct-call event implementation limits.

Tests: [devices](../../../backend/tests/test_devices.py),
[launch visibility](../../../backend/tests/test_device_launch_date_visibility.py),
[lifecycle](../../../backend/tests/test_device_lifecycle_task.py),
[projection sync](../../../backend/tests/test_buyer_projection_sync.py),
[device dropdown UI](../../../scripts/verify-device-dropdown-ui.mjs).
Changing type options/rules affects manual entry, imports, auto-mapping, universal
scope and cached projections; trace all those consumers before edits.
