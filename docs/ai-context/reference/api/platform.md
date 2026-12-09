# platform — active URL reference

Generated from the active Django URL resolver using test settings. HEAD/OPTIONS,
format suffix aliases, router roots and Django admin internals are omitted.
See [API_REGISTRY](../../API_REGISTRY.md) for lifecycle, errors and contract notes.

## apps.invoicing.vendor_finance.VendorStatementViewSet

Handler: [backend/apps/invoicing/vendor_finance.py](../../../../backend/apps/invoicing/vendor_finance.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.IsAuthenticated`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{"list":"invoicing.invoice.list","retrieve":"invoicing.invoice.read","lines":"invoicing.invoice.read","adjustments":"invoicing.invoice.read","responses":"invoicing.statement.respond"}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `apps.invoicing.vendor_finance.StatementSerializer` at [backend/apps/invoicing/vendor_finance.py](../../../../backend/apps/invoicing/vendor_finance.py).

Serializer fields: `["id","invoice_number","status","period_start","period_end","currency","subtotal","vendor_commission_total","adjustment_total","grand_total","issued_at","line_count","latest_response"]`. Read-only fields: `["id","invoice_number","status","period_start","period_end","currency","subtotal","vendor_commission_total","adjustment_total","grand_total","issued_at","line_count","latest_response"]`. Excluded: `[]`. Validation methods: none declared.

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/vendor-finance/statements/` | `list` |
| GET | `/api/v1/vendor-finance/statements/{pk}/` | `retrieve` |
| GET | `/api/v1/vendor-finance/statements/{pk}/adjustments/` | `adjustments` |
| GET | `/api/v1/vendor-finance/statements/{pk}/lines/` | `lines` |
| POST | `/api/v1/vendor-finance/statements/{pk}/responses/` | `responses` |

- `list`: `rest_framework.mixins.ListModelMixin.list` in framework/dynamic (inspect handler). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `retrieve`: `rest_framework.mixins.RetrieveModelMixin.retrieve` in framework/dynamic (inspect handler). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `adjustments`: `apps.invoicing.vendor_finance.VendorStatementViewSet.adjustments` in [backend/apps/invoicing/vendor_finance.py](../../../../backend/apps/invoicing/vendor_finance.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `lines`: `apps.invoicing.vendor_finance.VendorStatementViewSet.lines` in [backend/apps/invoicing/vendor_finance.py](../../../../backend/apps/invoicing/vendor_finance.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.
- `responses`: `apps.invoicing.vendor_finance.VendorStatementViewSet.responses` in [backend/apps/invoicing/vendor_finance.py](../../../../backend/apps/invoicing/vendor_finance.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: `apps.audit.models.AuditRecord`.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## apps.media.views.MediaProxyView

Handler: [backend/apps/media/views.py](../../../../backend/apps/media/views.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: none declared. Authentication: none declared.

Throttles: none declared. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/img/{code}` | `get` |

- `get`: `apps.media.views.MediaProxyView.get` in [backend/apps/media/views.py](../../../../backend/apps/media/views.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## apps.tenant.maintenance.MaintenanceView

Handler: [backend/apps/tenant/maintenance.py](../../../../backend/apps/tenant/maintenance.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.AllowAny`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: none declared. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/v1/maintenance/` | `get` |
| PUT | `/api/v1/maintenance/` | `put` |

- `get`: `apps.tenant.maintenance.MaintenanceView.get` in [backend/apps/tenant/maintenance.py](../../../../backend/apps/tenant/maintenance.py). Direct request/query keys: none declared. Direct Response dictionary keys: `enabled`, `saved_ends_at`. Local service imports: none declared.
- `put`: `apps.tenant.maintenance.MaintenanceView.put` in [backend/apps/tenant/maintenance.py](../../../../backend/apps/tenant/maintenance.py). Direct request/query keys: none declared. Direct Response dictionary keys: `detail`. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): [frontend/src/App.tsx](../../../../frontend/src/App.tsx), [frontend/src/components/AppLayout.tsx](../../../../frontend/src/components/AppLayout.tsx), [frontend/src/components/maintenance/MaintenanceGate.tsx](../../../../frontend/src/components/maintenance/MaintenanceGate.tsx), [frontend/src/components/maintenance/useMaintenance.ts](../../../../frontend/src/components/maintenance/useMaintenance.ts), [frontend/src/lib/apiClient.ts](../../../../frontend/src/lib/apiClient.ts), [frontend/src/pages/settings/MaintenancePanel.tsx](../../../../frontend/src/pages/settings/MaintenancePanel.tsx), [frontend/src/stores/maintenanceStore.ts](../../../../frontend/src/stores/maintenanceStore.ts).

## config.urls.AdminSchemaFileView

Handler: [backend/config/urls.py](../../../../backend/config/urls.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: none declared. Authentication: none declared.

Throttles: none declared. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/schema/` | `get` |
| GET | `/api/v1/schema/` | `get` |

- `get`: `config.urls.AdminSchemaFileView.get` in [backend/config/urls.py](../../../../backend/config/urls.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## config.urls.AdminSwaggerView

Handler: [backend/config/urls.py](../../../../backend/config/urls.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: none declared. Authentication: none declared.

Throttles: none declared. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/docs/` | `get` |
| GET | `/api/v1/docs/` | `get` |

- `get`: `config.urls.AdminSwaggerView.get` in [backend/config/urls.py](../../../../backend/config/urls.py). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): [frontend/src/components/Sidebar.tsx](../../../../frontend/src/components/Sidebar.tsx).

## config.urls.BuyerSchemaView

Handler: [backend/config/urls.py](../../../../backend/config/urls.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: none declared. Authentication: none declared.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/buyer-schema/` | `get` |
| GET | `/api/v1/buyer-schema/` | `get` |

- `get`: `config.urls.BuyerSchemaView.get` in [backend/config/urls.py](../../../../backend/config/urls.py). Direct request/query keys: none declared. Direct Response dictionary keys: `error`. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## config.urls.VendorSchemaView

Handler: [backend/config/urls.py](../../../../backend/config/urls.py). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: none declared. Authentication: none declared.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/vendor-schema/` | `get` |
| GET | `/api/v1/vendor-schema/` | `get` |

- `get`: `config.urls.VendorSchemaView.get` in [backend/config/urls.py](../../../../backend/config/urls.py). Direct request/query keys: none declared. Direct Response dictionary keys: `error`. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## drf_spectacular.views.SpectacularRedocView

Handler: framework/dynamic (inspect handler). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.AllowAny`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/redoc/` | `get` |
| GET | `/api/v1/redoc/` | `get` |
| GET | `/api/buyer-redoc/` | `get` |
| GET | `/api/v1/buyer-redoc/` | `get` |
| GET | `/api/vendor-redoc/` | `get` |
| GET | `/api/v1/vendor-redoc/` | `get` |

- `get`: `drf_spectacular.views.SpectacularRedocView.get` in framework/dynamic (inspect handler). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

## drf_spectacular.views.SpectacularSwaggerView

Handler: framework/dynamic (inspect handler). Declared queryset model: `dynamic/undeclared; inspect handler`.

Declared permissions: `rest_framework.permissions.AllowAny`. Authentication: `apps.integration.authentication.CompanyAPIKeyAuthentication`, `rest_framework_simplejwt.authentication.JWTAuthentication`, `rest_framework.authentication.SessionAuthentication`.

Throttles: `rest_framework.throttling.AnonRateThrottle`, `rest_framework.throttling.UserRateThrottle`. Required capability: `none`.

Action capability map: `{}`.

These are declarations, not a complete access proof: read custom permission,
queryset and action checks in the handler and its mixins. Plain Django views may
implement signature or session validation instead of DRF policies.

Serializer: `none` at framework/dynamic (inspect handler).

| Method | Endpoint | Action |
|---|---|---|
| GET | `/api/buyer-docs/` | `get` |
| GET | `/api/v1/buyer-docs/` | `get` |
| GET | `/api/vendor-docs/` | `get` |
| GET | `/api/v1/vendor-docs/` | `get` |

- `get`: `drf_spectacular.views.SpectacularSwaggerView.get` in framework/dynamic (inspect handler). Direct request/query keys: none declared. Direct Response dictionary keys: none declared. Local service imports: none declared.

Request/response key extraction is static and partial; inherited CRUD uses the
serializer above. Action-specific serializers, nested schemas, validations,
service calls and conditional response redaction must be read in source.

Frontend consumers (resource-path text matches; confirm action callers): no direct resource-path match; may be indirect or external.

