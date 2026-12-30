# marketing — active URL reference

Generated from the active Django URL resolver using test settings. HEAD/OPTIONS,
format suffix aliases, router roots and Django admin internals are omitted.
See [API_REGISTRY](../../API_REGISTRY.md) for lifecycle, errors and contract notes.

## apps.marketing.api.AdminView

Handler: [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/marketing/admin/` | `get` |
| POST | `/api/v1/marketing/admin/` | `post` |
| PUT | `/api/v1/marketing/admin/` | `put` |
| PATCH | `/api/v1/marketing/admin/` | `patch` |

- `get`: `apps.marketing.api.AdminView.get` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: `ai`, `buyers`, `platform_enabled`, `publishing`. Local service imports: `apps.tenant.models.Company`.
- `post`: `apps.marketing.api.AdminView.post` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `company_id`, `enabled`. Direct Response dictionary keys: none declared. Local service imports: `apps.audit.models.AuditRecord`, `apps.tenant.models.Company`.
- `put`: `apps.marketing.api.AdminView.put` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `patch`: `apps.marketing.api.AdminView.patch` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `target`. Direct Response dictionary keys: `message`, `ok`. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): [frontend/src/pages/settings/MarketingStudioPanel.tsx](../../../../frontend/src/pages/settings/MarketingStudioPanel.tsx).

## apps.marketing.api.AssetViewSet

Handler: [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/marketing/assets/` | `list` |
| POST | `/api/v1/marketing/assets/` | `create` |
| GET | `/api/v1/marketing/assets/{pk}/` | `retrieve` |
| DELETE | `/api/v1/marketing/assets/{pk}/` | `destroy` |
| POST | `/api/v1/marketing/assets/{pk}/replace/` | `replace` |

- `list`: `apps.marketing.api.AssetViewSet.list` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `kind`. Direct Response dictionary keys: `results`. Local service imports: none declared.
- `create`: `apps.marketing.api.AssetViewSet.create` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `kind`, `name`, `product_ids`. Direct Response dictionary keys: `design`. Local service imports: none declared.
- `retrieve`: `apps.marketing.api.AssetViewSet.retrieve` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: `design`. Local service imports: none declared.
- `destroy`: `apps.marketing.api.AssetViewSet.destroy` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `replace`: `apps.marketing.api.AssetViewSet.replace` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `name`. Direct Response dictionary keys: `design`. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## apps.marketing.api.BrandView

Handler: [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/marketing/brand/` | `get` |
| PUT | `/api/v1/marketing/brand/` | `put` |

- `get`: `apps.marketing.api.BrandView.get` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `put`: `apps.marketing.api.BrandView.put` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## apps.marketing.api.CaptionView

Handler: [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| POST | `/api/v1/marketing/captions/` | `post` |

- `post`: `apps.marketing.api.CaptionView.post` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: `ai_on`, `id`, `notice`, `source`, `variants`. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## apps.marketing.api.ConnectionViewSet

Handler: [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/marketing/connections/` | `list` |
| POST | `/api/v1/marketing/connections/disconnect/` | `disconnect` |
| POST | `/api/v1/marketing/connections/link/` | `link` |
| POST | `/api/v1/marketing/connections/refresh/` | `refresh` |

- `list`: `apps.marketing.api.ConnectionViewSet.list` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `disconnect`: `apps.marketing.api.ConnectionViewSet.disconnect` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `network`. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `link`: `apps.marketing.api.ConnectionViewSet.link` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: `expires_at`, `url`. Local service imports: none declared.
- `refresh`: `apps.marketing.api.ConnectionViewSet.refresh` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## apps.marketing.api.MediaView

Handler: [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/marketing/media/{asset_id}/` | `get` |

- `get`: `apps.marketing.api.MediaView.get` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: `apps.media.models.MediaAsset`, `apps.shared_api._read_stored_file`.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## apps.marketing.api.PostViewSet

Handler: [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/marketing/posts/` | `list` |
| POST | `/api/v1/marketing/posts/` | `create` |
| GET | `/api/v1/marketing/posts/{pk}/` | `retrieve` |
| PATCH | `/api/v1/marketing/posts/{pk}/` | `partial_update` |
| DELETE | `/api/v1/marketing/posts/{pk}/` | `destroy` |
| POST | `/api/v1/marketing/posts/{pk}/approve/` | `approve` |
| POST | `/api/v1/marketing/posts/{pk}/cancel/` | `cancel` |
| POST | `/api/v1/marketing/posts/{pk}/duplicate/` | `duplicate` |
| POST | `/api/v1/marketing/posts/{pk}/resolve/` | `resolve` |
| POST | `/api/v1/marketing/posts/{pk}/retry/` | `retry` |
| POST | `/api/v1/marketing/posts/{pk}/schedule/` | `schedule` |
| POST | `/api/v1/marketing/posts/{pk}/unschedule/` | `unschedule` |

- `list`: `apps.marketing.api.PostViewSet.list` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `status`. Direct Response dictionary keys: `results`. Local service imports: none declared.
- `create`: `apps.marketing.api.PostViewSet.create` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `retrieve`: `apps.marketing.api.PostViewSet.retrieve` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `partial_update`: `apps.marketing.api.PostViewSet.partial_update` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `destroy`: `apps.marketing.api.PostViewSet.destroy` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `approve`: `apps.marketing.api.PostViewSet.approve` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `cancel`: `apps.marketing.api.PostViewSet.cancel` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `duplicate`: `apps.marketing.api.PostViewSet.duplicate` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `resolve`: `apps.marketing.api.PostViewSet.resolve` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `published`. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `retry`: `apps.marketing.api.PostViewSet.retry` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `schedule`: `apps.marketing.api.PostViewSet.schedule` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `now`, `scheduled_at`, `timezone`. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `unschedule`: `apps.marketing.api.PostViewSet.unschedule` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## apps.marketing.api.ProductViewSet

Handler: [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/marketing/products/` | `list` |

- `list`: `apps.marketing.api.ProductViewSet.list` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: `ids`, `page`, `search`. Direct Response dictionary keys: `count`, `page`, `page_size`, `results`. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## apps.marketing.api.StatusView

Handler: [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/marketing/status/` | `get` |

- `get`: `apps.marketing.api.StatusView.get` in [backend/apps/marketing/api.py](../../../../backend/apps/marketing/api.py). Direct request/query keys: none declared. Direct Response dictionary keys: `ai_available`, `available`, `can`, `company_name`, `entity_name`, `networks`, `platform_enabled`, `publishing_configured`, `reason`, `role`. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

