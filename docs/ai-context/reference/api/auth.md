# auth — active URL reference

Generated from the active Django URL resolver using test settings. HEAD/OPTIONS,
format suffix aliases, router roots and Django admin internals are omitted.
See [API_REGISTRY](../../API_REGISTRY.md) for lifecycle, errors and contract notes.

## apps.tenant.urls.auth.CustomTokenObtainPairView

Handler: [backend/apps/tenant/urls/auth.py](../../../../backend/apps/tenant/urls/auth.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: none declared. Authentication: none declared.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `apps.tenant.urls.auth.CustomTokenObtainPairSerializer` at [backend/apps/tenant/urls/auth.py](../../../../backend/apps/tenant/urls/auth.py).

Serializer fields: `"dynamic"`. Read-only fields: `[]`. Excluded: `[]`. Validation methods: `validate`.

| Method | Endpoint | Action |
|---|---|---|
| POST | `/api/v1/auth/login/` | `post` |

- `post`: `rest_framework_simplejwt.views.TokenViewBase.post` in framework/dynamic (inspect handler). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): [frontend/src/lib/apiClient.ts](../../../../frontend/src/lib/apiClient.ts), [frontend/src/stores/authStore.ts](../../../../frontend/src/stores/authStore.ts).

## rest_framework_simplejwt.views.TokenBlacklistView

Handler: framework/dynamic (inspect handler). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: none declared. Authentication: none declared.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| POST | `/api/v1/auth/logout/` | `post` |

- `post`: `rest_framework_simplejwt.views.TokenViewBase.post` in framework/dynamic (inspect handler). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): [frontend/src/lib/apiClient.ts](../../../../frontend/src/lib/apiClient.ts), [frontend/src/stores/authStore.ts](../../../../frontend/src/stores/authStore.ts).

## rest_framework_simplejwt.views.TokenRefreshView

Handler: framework/dynamic (inspect handler). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: none declared. Authentication: none declared.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| POST | `/api/v1/auth/refresh/` | `post` |

- `post`: `rest_framework_simplejwt.views.TokenViewBase.post` in framework/dynamic (inspect handler). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): [frontend/src/lib/apiClient.ts](../../../../frontend/src/lib/apiClient.ts).


## Sign-in by email code or passkey (TASK-097, BR-TEN-005)

Views in [backend/apps/tenant/login_views.py](../../../../backend/apps/tenant/login_views.py); logic in
[login_methods.py](../../../../backend/apps/tenant/login_methods.py). Public endpoints have no authenticator, so a
refused sign-in answers 403. Successful sign-ins return `{refresh, access}` like `/auth/login/`.

| Method | Endpoint | Body / query | Answer |
|---|---|---|---|
| POST | `/api/v1/auth/email-code/request/` | `email` | 200 always (no account disclosure) |
| POST | `/api/v1/auth/email-code/verify/` | `email`, `code` | tokens, or 403 |
| POST | `/api/v1/auth/passkey/options/` | — | `{state, options}` (WebAuthn request options) |
| POST | `/api/v1/auth/passkey/verify/` | `state`, `credential` | tokens, or 403 |
| GET | `/api/v1/auth/passkeys/` | `?user=` (CIXCI admin only) | `[{id, name, created_at, last_used_at}]` |
| POST | `/api/v1/auth/passkeys/register/options/` | — (signed in) | `{state, options}` |
| POST | `/api/v1/auth/passkeys/register/` | `state`, `credential`, `name` | passkey row, 201 |
| DELETE | `/api/v1/auth/passkeys/{id}/` | own, or any for a CIXCI admin | 204 |
