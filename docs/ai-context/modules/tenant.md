# Tenant, authentication and regional governance

Purpose: company/entity hierarchy, identity, capability authority, company user
management and operating-region eligibility. Features: AUTH-001/002, TEN-001, REG-001.
Verified from source 2026-11-19; runtime coverage is listed in ../VERIFICATION.md.

## Entry points and files

- [models](../../../backend/apps/tenant/models.py), [services](../../../backend/apps/tenant/services.py),
  [mixins](../../../backend/apps/tenant/mixins.py), [middleware](../../../backend/apps/tenant/middleware.py).
- [auth routes](../../../backend/apps/tenant/urls/auth.py), [tenant routes](../../../backend/apps/tenant/urls/tenant.py),
  [views](../../../backend/apps/tenant/views.py), [serializers](../../../backend/apps/tenant/serializers.py).
- [regional API](../../../backend/apps/tenant/regional_api.py), [regional eligibility](../../../backend/apps/tenant/regional_visibility.py),
  [country mapping](../../../backend/apps/tenant/country_regions.py), [email tasks](../../../backend/apps/tenant/tasks.py).
- Frontend: CompanyUsersPage, ConfirmEmailPage, ResetPasswordPage, RegionalPage,
  SettingsPage in StubPages; exact consumers in [API reference](../reference/api/tenant.md).

## Workflow, API and data

Company.save validates hierarchy/MAP restrictions, creates HQ for new companies and
assigns defaults. User links to entity; memberships carry company administration,
assigned/delegated capabilities and evidence. Invitations/provisioning and signed
onboarding/password flows use services and email dispatch. Login issues JWT;
users/me bootstraps SPA identity. check_access evaluates admin, status, defaults and
capabilities, with early buyer/vendor fallback branches that need review.

Active APIs: `/api/v1/auth/` and `/api/v1/tenant/`; [auth contracts](../reference/api/auth.md),
[tenant contracts](../reference/api/tenant.md). [All entities/fields](../reference/schema/tenant.md)
include Company/CompanyEntity/User, capabilities/memberships/invitations,
relationships/onboarding, OperatingRegion, DistributionCenter and RegionChangeEvent.

Dependencies: audit spine, email providers, cache service; company/API-key identity
is consumed by every domain. Regional reads require valid active buyer/entity/
country-backed operating region, active supplier approvals/relationships and one
effective regional shipping fee. Ambiguous fees fail eligibility rather than guess.

## Rules, security, tests and precautions

Rules: BR-TEN-001/002, BR-TEN-005, BR-TEN-006, BR-AUTH-001, BR-REG-001, BR-AUD-001. Preserve both company
and entity scope. The middleware only adds a lazy scope; it does not replace DRF,
queryset and service checks. Never authorize solely from a UI role label.

Tests: [tenant](../../../backend/tests/test_tenant.py), [company users](../../../backend/tests/test_company_user_management.py),
[regional contract](../../../backend/tests/test_regional_visibility_contract.py),
[invitations/email](../../../backend/tests/test_user_invitation_and_email.py),
[service tests](../../../backend/apps/tenant/test_services.py).
Known issues: ISSUE-005/008; downstream notification identity gaps ISSUE-006.
Changing Company.save has creation/cache/capability side effects; bulk writes bypass
some hooks. Clarify fallback/membership semantics before changing authority.

## Company and user removal (TASK-088, BR-TEN-004)

- `apps/tenant/removal.py`: `company_removal_preview`, `remove_company` (archive when routing, procurement,
  invoicing, fulfillment or vendor finance rows name the company; otherwise delete with products, images, feed rows,
  relationships, entities and rows scoped to it in the other modules; audit kept), `remove_user` (delete, or keep for
  history with email `user-<id>@removed.cixci.invalid`, inactive, unusable password).
- API: `GET /tenant/companies/<id>/removal-preview/`, `DELETE /tenant/companies/<id>/` -> `{mode, counts}`,
  `DELETE /tenant/users/<id>/` -> `{result}`. Company lists exclude `archived` unless `status=` or
  `include_archived=true`; user lists exclude removed users.
- CLI commands purge_vendor_company / purge_vendor_products stay for bulk operator runs.

## Capabilities and Access & Permissions (TASK-098, BR-TEN-006)

`capability_catalog.py` is the single source of capability names, descriptions, audience (buyer/vendor/both/admin),
group and buyer/vendor/carrier defaults; `allowed_for(code, company)` decides what a company may be given.
check_access grants a capability given to the user, to the company or through the active membership (Company Admin:
only capabilities allowed for the company type), after company/entity status and scope checks; there is no code
fallback. Defaults are added on company creation (and carrier defaults when a buyer becomes MVNO/carrier), never on
later saves, so an admin's switch-off sticks. Page: frontend `pages/AccessPage.tsx` (`/access`) on
`/tenant/companies/{id}/access/`, `assign_capability`, `remove_capability`, `reset_capabilities`,
`/tenant/memberships/{id}/assign-capability|remove-capability/` and `/tenant/capabilities/catalog/`.
Tests: [capability access](../../../backend/tests/test_capability_access.py).

## Sign-in by email code or passkey (TASK-097, BR-TEN-005)

`login_methods.py` holds both ways and `issue_login` (same checks and tokens as the password sign-in);
`login_views.py` the public endpoints (no authenticator, ScopedRateThrottle `login_code` / `passkey_login`) and
passkey management; `login_models.py` EmailLoginCode (hash only) and Passkey (public key, sign count). Passkey
challenges live in the cache for 5 minutes and are taken once. RP ID is `cixci.com` for *.cixci.com
(`WEBAUTHN_RP_ID` overrides); the expected origin is the request's https Origin on that domain, else FRONTEND_URL.
Audit records of users without a company use the platform scope UUID(int=0). Tests:
[login methods](../../../backend/tests/test_login_methods.py).

## Maintenance mode (TASK-035, BR-OPS-001)

`apps/tenant/maintenance.py` holds the singleton state reader (10 s cache), the 503
middleware with its open paths, the public/admin `/api/v1/maintenance/` view, the login
refusal and the beat scheduler that skips due jobs during the window.
