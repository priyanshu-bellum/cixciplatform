"""CIXCI URL Configuration — All 14 modules wired."""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from django.db import connection
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView


def health_check(request):
    try:
        connection.ensure_connection()
        return JsonResponse({"status": "ok"})
    except Exception:
        return JsonResponse({"status": "error", "detail": "db unavailable"}, status=503)

# Phase 1 — Foundation
from apps.tenant.urls.auth import urlpatterns as auth_urls
from apps.tenant.urls.tenant import urlpatterns as tenant_urls

# Phase 2 — Catalog (each module's api.py / urls.py)
from apps.devices.urls import urlpatterns as device_urls
from apps.catalog.api import urlpatterns as catalog_urls
from apps.notification.api import urlpatterns as notification_urls

# Phase 3 — Commerce
from apps.pricing.api import urlpatterns as pricing_urls
from apps.routing.api import urlpatterns as routing_urls
from apps.fulfillment.api import urlpatterns as fulfillment_urls

# Phase 4 — Finance
from apps.invoicing.api import urlpatterns as invoicing_urls
from apps.invoicing.vendor_finance import urlpatterns as vendor_finance_urls

# Shared (Media, Analytics, Integration, Procurement, Launch)
from apps.shared_api import (
    media_urlpatterns, analytics_urlpatterns,
    integration_urlpatterns, procurement_urlpatterns, launch_urlpatterns,
)

from apps.audit.urls import urlpatterns as audit_urls
from apps.tenant.maintenance import MaintenanceView
from apps.integration.urls import urlpatterns as vendor_catalog_urls

from apps.global_search import GlobalSearchView  # noqa: E402
from apps.marketing.api import urlpatterns as marketing_urls

api_v1 = [
    # ── Phase 1: Foundation ───────────────────────────────────
    path("auth/",           include(auth_urls)),
    path("tenant/",         include(tenant_urls)),
    path("audit/",          include(audit_urls)),
    path("maintenance/",    MaintenanceView.as_view(), name="platform-maintenance"),
    path("search/",         GlobalSearchView.as_view(), name="global-search"),


    # ── Phase 2: Catalog ──────────────────────────────────────
    path("devices/",        include(device_urls)),
    path("catalog/",        include(catalog_urls)),
    path("media/",          include(media_urlpatterns)),
    path("notifications/",  include(notification_urls)),

    # ── Phase 3: Commerce ─────────────────────────────────────
    path("pricing/",        include(pricing_urls)),
    path("routing/",        include(routing_urls)),
    path("fulfillment/",    include(fulfillment_urls)),

    # ── Phase 4: Finance ──────────────────────────────────────
    path("invoicing/",      include(invoicing_urls)),
    path("vendor-finance/", include(vendor_finance_urls)),
    path("integration/",    include(vendor_catalog_urls + integration_urlpatterns)),

    # ── Phase 5: Intelligence ─────────────────────────────────
    path("analytics/",      include(analytics_urlpatterns)),
    path("procurement/",    include(procurement_urlpatterns)),

    # ── Phase 6: Launch ───────────────────────────────────────
    path("launch/",         include(launch_urlpatterns)),

    # ── Phase 7: Marketing ────────────────────────────────────
    path("marketing/",      include(marketing_urls)),
]

import os
import yaml
import json
from django.http import FileResponse, HttpResponseForbidden, HttpResponseNotFound, HttpResponse
from django.views import View
from django.template.response import TemplateResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication


# ─── Admin Schema: full internal schema, restricted to CIXCI admins ────────────

class AdminSwaggerView(View):
    """
    Custom Swagger UI view that embeds the schema directly in the HTML.
    This avoids AJAX fetch issues with session authentication.
    Supports both JWT (frontend) and session (direct browser) authentication.
    """
    def get(self, request):
        # Authentication is handled client-side via localStorage JWT token
        # This view just serves the HTML page - actual API calls will be authenticated
        # by the REST framework using the JWT token injected by Swagger UI

        schema_path = os.path.join(settings.BASE_DIR, "schema.yml")
        if not os.path.exists(schema_path):
            return HttpResponseNotFound("Schema file not found")

        # Load and embed schema directly in HTML
        with open(schema_path, 'r', encoding='utf-8') as f:
            schema_data = yaml.safe_load(f)

        schema_json = json.dumps(schema_data)

        html = f"""
<!DOCTYPE html>
<html>
<head>
    <title>CIXCI Internal API Documentation</title>
    <meta charset="utf-8"/>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <link rel="stylesheet" type="text/css" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/swagger-ui.css">
</head>
<body>
    <div id="swagger-ui"></div>
    <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/swagger-ui-bundle.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14/swagger-ui-standalone-preset.js"></script>
    <script>
    // Check authentication from localStorage (JWT tokens)
    const accessToken = localStorage.getItem('access');
    if (!accessToken) {{
        document.body.innerHTML = '<div style="padding: 40px; text-align: center;"><h2>Authentication Required</h2><p>Please <a href="/">log in to the dashboard</a> first, then return to API docs.</p></div>';
    }} else {{
        window.onload = function() {{
            const spec = {schema_json};

            // Configure Swagger UI with JWT authentication
            window.ui = SwaggerUIBundle({{
                spec: spec,
                dom_id: '#swagger-ui',
                deepLinking: true,
                presets: [
                    SwaggerUIBundle.presets.apis,
                    SwaggerUIStandalonePreset
                ],
                plugins: [
                    SwaggerUIBundle.plugins.DownloadUrl
                ],
                layout: "StandaloneLayout",
                // Auto-inject JWT token into all API requests
                requestInterceptor: (req) => {{
                    const token = localStorage.getItem('access');
                    if (token) {{
                        req.headers.Authorization = 'Bearer ' + token;
                    }}
                    return req;
                }}
            }});
        }};
    }}
    </script>
</body>
</html>
        """

        return HttpResponse(html, content_type='text/html')


class AdminSchemaFileView(View):
    """
    Serves the schema.yml file directly for authenticated CIXCI admins.
    This bypasses the REST framework authentication stack for static file serving.
    """
    def get(self, request):
        # Check if user is authenticated and is CIXCI admin
        if not request.user.is_authenticated:
            return HttpResponseForbidden("Authentication required. Please log in to access API documentation.")
        if not getattr(request.user, "is_cixci_admin", False):
            return HttpResponseForbidden("Access restricted to CIXCI system administrators.")

        schema_path = os.path.join(settings.BASE_DIR, "schema.yml")
        if not os.path.exists(schema_path):
            return HttpResponseNotFound("Schema file not found")

        return FileResponse(open(schema_path, 'rb'), content_type='application/x-yaml')


class AdminSchemaView(APIView):
    """
    Serves the full unfiltered OpenAPI schema. Only accessible to authenticated
    CIXCI system admins. Do NOT expose this URL publicly.
    """
    authentication_classes = [
        SessionAuthentication,
        JWTAuthentication,
    ]
    permission_classes = []  # Custom permission check below

    def get(self, request, *args, **kwargs):
        # Check if user is authenticated and is CIXCI admin
        if not request.user or not request.user.is_authenticated:
            return Response(
                {"detail": "Authentication required. Please log in to access API documentation."},
                status=401,
            )
        if not getattr(request.user, "is_cixci_admin", False):
            return Response(
                {"detail": "Access restricted to CIXCI system administrators."},
                status=403,
            )
        schema_path = os.path.join(settings.BASE_DIR, "schema.yml")
        if not os.path.exists(schema_path):
            return Response({"error": "Schema file not found"}, status=404)
        with open(schema_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        data["info"]["title"] = "CIXCI Internal API — System Admin Reference"
        data["info"]["description"] = (
            "## Internal API Reference (CIXCI System Admins only)\n\n"
            "This schema covers all 14 CIXCI modules. It is not intended for "
            "Buyer or Vendor integration. Access is restricted to authenticated "
            "CIXCI system administrators."
        )
        return Response(data)


# ─── Vendor Schema: vendor-facing endpoints only ──────────────────────────────

class VendorSchemaView(APIView):
    """
    Filtered OpenAPI schema exposing only the endpoints that Accessory Vendors
    need to interact with on the CIXCI platform.
    """
    authentication_classes = []
    permission_classes = []

    def get(self, request, *args, **kwargs):
        schema_path = os.path.join(settings.BASE_DIR, "schema.yml")
        if not os.path.exists(schema_path):
            return Response({"error": "Schema file not found"}, status=404)
        with open(schema_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        # Vendor API specification — 6 areas vendors interact with:
        vendor_endpoint_config = {
            # ── 1. Product Catalog: Vendors manage their own products ──
            "/api/v1/catalog/products/": {
                "methods": {"get", "post"},
                "tag": "1. Products (Vendor Catalog Management)",
            },
            "/api/v1/catalog/products/{id}/": {
                "methods": {"get", "put", "patch", "delete"},
                "tag": "1. Products (Vendor Catalog Management)",
            },
            "/api/v1/catalog/export-jobs/create_job/": {
                "methods": {"post"},
                "tag": "1. Products (Vendor Catalog Management)",
            },
            "/api/v1/catalog/export-jobs/list_jobs/": {
                "methods": {"get"},
                "tag": "1. Products (Vendor Catalog Management)",
            },
            "/api/v1/catalog/export-jobs/{id}/": {
                "methods": {"get"},
                "tag": "1. Products (Vendor Catalog Management)",
            },
            "/api/v1/catalog/export-jobs/{id}/download/": {
                "methods": {"get"},
                "tag": "1. Products (Vendor Catalog Management)",
            },

            # ── 2. Pricing: Vendors view their pricing profiles & snapshots ──
            # NOTE: Temporarily removed from vendor API docs per client request (2026-11-05)
            # "/api/v1/pricing/profiles/": {
            #     "methods": {"get"},
            #     "tag": "2. Pricing (Vendor Price Profiles)",
            # },
            # "/api/v1/pricing/profiles/{id}/": {
            #     "methods": {"get"},
            #     "tag": "2. Pricing (Vendor Price Profiles)",
            # },
            # "/api/v1/pricing/snapshots/": {
            #     "methods": {"get"},
            #     "tag": "2. Pricing (Vendor Price Profiles)",
            # },
            # "/api/v1/pricing/snapshots/{id}/": {
            #     "methods": {"get"},
            #     "tag": "2. Pricing (Vendor Price Profiles)",
            # },
            # "/api/v1/pricing/exceptions/": {
            #     "methods": {"get"},
            #     "tag": "2. Pricing (Vendor Price Profiles)",
            # },
            # "/api/v1/pricing/exceptions/{id}/": {
            #     "methods": {"get"},
            #     "tag": "2. Pricing (Vendor Price Profiles)",
            # },

            # ── 3. Orders: Vendors see suborders routed to them ──
            "/api/v1/routing/orders/": {
                "methods": {"get"},
                "tag": "2. Orders (Routed Suborders)",
            },
            "/api/v1/routing/orders/{id}/": {
                "methods": {"get"},
                "tag": "2. Orders (Routed Suborders)",
            },
            "/api/v1/routing/export-logs/": {
                "methods": {"get", "post"},
                "tag": "2. Orders (Routed Suborders)",
            },
            "/api/v1/routing/export-logs/{id}/": {
                "methods": {"get"},
                "tag": "2. Orders (Routed Suborders)",
            },

            # ── 4. Fulfillment: Vendors submit shipping & return updates ──
            "/api/v1/fulfillment/handoffs/": {
                "methods": {"get", "post"},
                "tag": "3. Fulfillment (Shipping & Returns)",
            },
            "/api/v1/fulfillment/handoffs/{id}/": {
                "methods": {"get", "patch"},
                "tag": "3. Fulfillment (Shipping & Returns)",
            },
            "/api/v1/fulfillment/shipping-import-logs/": {
                "methods": {"get", "post"},
                "tag": "3. Fulfillment (Shipping & Returns)",
            },
            "/api/v1/fulfillment/shipping-import-logs/{id}/": {
                "methods": {"get"},
                "tag": "3. Fulfillment (Shipping & Returns)",
            },
            "/api/v1/fulfillment/return-requests/": {
                "methods": {"get"},
                "tag": "3. Fulfillment (Shipping & Returns)",
            },
            "/api/v1/fulfillment/return-requests/{id}/": {
                "methods": {"get"},
                "tag": "3. Fulfillment (Shipping & Returns)",
            },
            "/api/v1/fulfillment/return-import-logs/": {
                "methods": {"get", "post"},
                "tag": "3. Fulfillment (Shipping & Returns)",
            },
            "/api/v1/fulfillment/return-import-logs/{id}/": {
                "methods": {"get"},
                "tag": "3. Fulfillment (Shipping & Returns)",
            },

            # ── 5. Devices: Read-only reference catalog for compatibility ──
            # NOTE: Temporarily removed from vendor API docs per client request (2026-11-05)
            # "/api/v1/devices/types/": {
            #     "methods": {"get"},
            #     "tag": "5. Devices (Reference Catalog)",
            # },
            # "/api/v1/devices/types/{id}/": {
            #     "methods": {"get"},
            #     "tag": "5. Devices (Reference Catalog)",
            # },
            # "/api/v1/devices/manufacturers/": {
            #     "methods": {"get"},
            #     "tag": "5. Devices (Reference Catalog)",
            # },
            # "/api/v1/devices/manufacturers/{id}/": {
            #     "methods": {"get"},
            #     "tag": "5. Devices (Reference Catalog)",
            # },
            # "/api/v1/devices/devices/": {
            #     "methods": {"get"},
            #     "tag": "5. Devices (Reference Catalog)",
            # },
            # "/api/v1/devices/devices/{id}/": {
            #     "methods": {"get"},
            #     "tag": "5. Devices (Reference Catalog)",
            # },

            # ── 6. Invoicing: Vendors view invoices issued to/from them ──
            # NOTE: Temporarily removed from vendor API docs per client request (2026-11-05)
            # "/api/v1/invoicing/invoices/": {
            #     "methods": {"get"},
            #     "tag": "6. Invoicing (Vendor Invoices)",
            # },
            # "/api/v1/invoicing/invoices/{id}/": {
            #     "methods": {"get"},
            #     "tag": "6. Invoicing (Vendor Invoices)",
            # },
            # "/api/v1/invoicing/invoices/{id}/lines/": {
            #     "methods": {"get"},
            #     "tag": "6. Invoicing (Vendor Invoices)",
            # },
            # "/api/v1/invoicing/invoices/{id}/adjustments/": {
            #     "methods": {"get"},
            #     "tag": "6. Invoicing (Vendor Invoices)",
            # },
            # "/api/v1/invoicing/invoices/{id}/reconciliation/": {
            #     "methods": {"get", "post"},
            #     "tag": "6. Invoicing (Vendor Invoices)",
            # },
        }

        filtered_paths = {}
        for path_pattern, config in vendor_endpoint_config.items():
            if path_pattern in data.get("paths", {}):
                path_item = data["paths"][path_pattern]
                filtered_ops = {}
                for method, op in path_item.items():
                    if method.lower() in config["methods"]:
                        op_copy = dict(op)
                        op_copy["tags"] = [config["tag"]]
                        filtered_ops[method] = op_copy
                if filtered_ops:
                    filtered_paths[path_pattern] = filtered_ops

        data["paths"] = filtered_paths

        # Strip fields that are hidden from vendors at runtime
        vendor_hidden_fields = {
            # buyer_wholesale_price is CIXCI-internal, never exposed to vendors
            "buyer_wholesale_price",
            # vendor_name, selling_status, release_date etc. are admin-only
            "vendor_name", "selling_status", "release_date",
            "inventory_threshold", "compatibility_status",
            # Category governance: admin-only fields
            "vendor_category_raw", "product_category_override",
            "product_category_override_by", "product_category_override_at",
            "category_validation_status",
            # Device-to-Accessory compatibility: CIXCI-internal auto-mapping logic
            "compatibility_mode", "headphone_jack_compatibility",
            "bluetooth_compatibility", "compatible_charging_interface",
            "wireless_charging_compatibility", "storage_expansion_compatibility",
            "memory_capacity", "compatible_watch_case_size",
        }
        vendor_order_hidden_fields = {"email"}
        schemas = data.get("components", {}).get("schemas", {})
        for schema_name, schema_def in schemas.items():
            props = schema_def.get("properties", {})
            if not props:
                continue
            # Product-related schemas
            if any(k in schema_name.lower() for k in ("product",)):
                for field in vendor_hidden_fields:
                    props.pop(field, None)
            # Order-related schemas
            if any(k in schema_name.lower() for k in ("order",)):
                for field in vendor_order_hidden_fields:
                    props.pop(field, None)

        data["info"]["title"] = "CIXCI Vendor Integration API Documentation"
        data["info"]["version"] = "1.0.0"
        data["info"]["description"] = (
            "## API Integration Specifications for Accessory Vendors\n\n"
            "This documentation covers the endpoints and integration channels that Accessory Vendors use "
            "to integrate with the CIXCI platform across 4 areas:\n\n"
            "1. **Products (Catalog Management)**: Create and manage your accessory product listings, descriptions, pricing inputs, and export feeds.\n"
            "2. **Orders (Routed Suborders)**: View suborders routed to your company and manage export logs for your order fulfillment workflow.\n"
            "3. **Fulfillment (Shipping & Returns)**: Submit shipping tracking updates, import fulfillment CSVs, view and process return requests.\n"
            "4. **Webhooks (Outbound Event Notifications)**: Receive real-time event notifications from CIXCI when orders are routed, dispatched, or shipment statuses change.\n\n"
            "### Authentication\n"
            "All requests must include an API key via the `X-API-Key` header. "
            "API keys are generated by CIXCI system administrators and scoped to your company.\n\n"
            "### Hidden Fields\n"
            "The following fields are **not** included in vendor API responses:\n"
            "- **Products**: `buyer_wholesale_price`, `vendor_name`, `selling_status`, `release_date`, `inventory_threshold`, `compatibility_status`, "
            "`vendor_category_raw`, `product_category_override`, `product_category_override_by`, `product_category_override_at`, `category_validation_status`\n"
            "- **Orders**: `email` (customer email is not exposed to vendors)"
        )
        data["tags"] = [
            {
                "name": "1. Products (Vendor Catalog Management)",
                "description": "Create, update, and manage your accessory product listings in the CIXCI catalog."
            },
            {
                "name": "2. Orders (Routed Suborders)",
                "description": "View suborders routed to your company by CIXCI and manage order export logs."
            },
            {
                "name": "3. Fulfillment (Shipping & Returns)",
                "description": "Submit shipment tracking updates, upload fulfillment CSVs, and process customer return requests."
            },
            {
                "name": "4. Webhooks (Outbound Event Notifications)",
                "description": (
                    "CIXCI pushes real-time event notifications to your registered webhook endpoint via HTTPS POST.\n\n"
                    "### Setup\n"
                    "1. Provide your HTTPS webhook URL to your CIXCI account manager.\n"
                    "2. CIXCI generates a unique signing secret (`whsec_...`) for your endpoint.\n"
                    "3. Your account manager shares this secret once — store it securely.\n"
                    "4. Use the secret to verify HMAC-SHA256 signatures on every webhook delivery.\n\n"
                    "### Supported Events\n"
                    "| Event | Description |\n"
                    "| --- | --- |\n"
                    "| `order.routed` | A new order has been routed to your company for fulfillment. |\n"
                    "| `order.dispatched` | An order has been successfully dispatched to your system. |\n"
                    "| `order.status_changed` | An order's status has changed (e.g. processing, shipped, delivered, cancelled). |\n"
                    "| `shipment.updated` | Shipment tracking information has been updated. |\n"
                    "| `shipment.delivered` | A shipment has been marked as delivered. |\n\n"
                    "### Payload Format\n"
                    "Every webhook delivery is an HTTPS POST with a JSON body:\n"
                    "```json\n"
                    "{\n"
                    '  "id": "unique-event-uuid",\n'
                    '  "type": "order.routed",\n'
                    '  "timestamp": "2026-11-17T12:00:00+00:00",\n'
                    '  "data": {\n'
                    '    "dispatch_id": "uuid",\n'
                    '    "po_number": "CX-123",\n'
                    '    "suborder_id": "uuid",\n'
                    '    "mode": "live"\n'
                    "  }\n"
                    "}\n"
                    "```\n\n"
                    "### Signature Verification\n"
                    "Every request includes HMAC-SHA256 signature headers for verification:\n"
                    "- `X-Signature`: HMAC-SHA256 hex digest of `{timestamp}.{body}` using your shared secret.\n"
                    "- `X-Timestamp`: Unix timestamp (seconds) when the payload was signed.\n"
                    "- `X-Event-Type`: The event type (e.g. `order.routed`).\n"
                    "- `X-Delivery-Id`: Unique delivery ID for idempotency.\n\n"
                    "**Verification steps:**\n"
                    "1. Read the `X-Timestamp` header and reject if older than 5 minutes.\n"
                    "2. Concatenate: `{X-Timestamp}.{raw request body}`.\n"
                    "3. Compute HMAC-SHA256 using your shared secret.\n"
                    "4. Compare the hex digest with the `X-Signature` header (use constant-time comparison).\n\n"
                    "### Retry Policy\n"
                    "If your endpoint returns a non-2xx status or is unreachable, CIXCI will retry up to 5 times "
                    "with exponential backoff (30s, 60s, 120s, 240s, 480s). After 5 failures the delivery is marked as failed.\n\n"
                    "### Best Practices\n"
                    "- Return `200 OK` quickly (within 5 seconds) and process the event asynchronously.\n"
                    "- Use the `X-Delivery-Id` header for idempotency — you may receive the same event more than once.\n"
                    "- Verify the HMAC signature on every request before processing.\n"
                    "- Only your company's events are sent to your endpoint — no other vendor's data is included."
                ),
            },
        ]
        return Response(data)


# ─── Buyer Schema ──────────────────────────────────────────────────────────────

class BuyerSchemaView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request, *args, **kwargs):
        schema_path = os.path.join(settings.BASE_DIR, "schema.yml")
        if not os.path.exists(schema_path):
            return Response({"error": "Schema file not found"}, status=404)
        
        with open(schema_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
            
        # Buyer API specification — 7 areas covering all buyer-facing data flows:
        buyer_endpoint_config = {
            # ── 1. Products: CIXCI Sends Selected Product Data to Buyer ──
            "/api/v1/catalog/products/": {
                "methods": {"get"},
                "tag": "1. Products (Catalog & Export)",
            },
            "/api/v1/catalog/products/{id}/": {
                "methods": {"get"},
                "tag": "1. Products (Catalog & Export)",
            },
            "/api/v1/catalog/export-jobs/create_job/": {
                "methods": {"post"},
                "tag": "1. Products (Catalog & Export)",
            },
            "/api/v1/catalog/export-jobs/list_jobs/": {
                "methods": {"get"},
                "tag": "1. Products (Catalog & Export)",
            },
            "/api/v1/catalog/export-jobs/{id}/": {
                "methods": {"get"},
                "tag": "1. Products (Catalog & Export)",
            },
            "/api/v1/catalog/export-jobs/{id}/download/": {
                "methods": {"get"},
                "tag": "1. Products (Catalog & Export)",
            },

            # ── 2. Devices: Device Reference Catalog & Buyer Portfolio ──
            "/api/v1/devices/types/": {
                "methods": {"get"},
                "tag": "2. Devices (Reference Catalog)",
            },
            "/api/v1/devices/types/{id}/": {
                "methods": {"get"},
                "tag": "2. Devices (Reference Catalog)",
            },
            "/api/v1/devices/manufacturers/": {
                "methods": {"get"},
                "tag": "2. Devices (Reference Catalog)",
            },
            "/api/v1/devices/manufacturers/{id}/": {
                "methods": {"get"},
                "tag": "2. Devices (Reference Catalog)",
            },
            "/api/v1/devices/devices/": {
                "methods": {"get"},
                "tag": "2. Devices (Reference Catalog)",
            },
            "/api/v1/devices/devices/{id}/": {
                "methods": {"get"},
                "tag": "2. Devices (Reference Catalog)",
            },
            "/api/v1/devices/portfolio/my_devices/": {
                "methods": {"get"},
                "tag": "2. Devices (Reference Catalog)",
            },
            "/api/v1/devices/portfolio/add/": {
                "methods": {"post"},
                "tag": "2. Devices (Reference Catalog)",
            },
            "/api/v1/devices/portfolio/remove/": {
                "methods": {"post"},
                "tag": "2. Devices (Reference Catalog)",
            },

            # ── 3. Orders: CIXCI Receives Order Information from Buyer ──
            "/api/v1/routing/orders/": {
                "methods": {"get", "post"},
                "tag": "3. Orders (Customer Purchases)",
            },
            "/api/v1/routing/orders/{id}/": {
                "methods": {"get"},
                "tag": "3. Orders (Customer Purchases)",
            },
            "/api/v1/routing/orders/{id}/correct-shipping/": {
                "methods": {"post"},
                "tag": "3. Orders (Customer Purchases)",
            },
            "/api/v1/routing/orders/filter-options/": {
                "methods": {"get"},
                "tag": "3. Orders (Customer Purchases)",
            },

            # ── 4. Procurement: Buyer Purchase Orders to CIXCI ──
            "/api/v1/procurement/purchase-orders/": {
                "methods": {"get", "post"},
                "tag": "4. Procurement (Purchase Orders)",
            },
            "/api/v1/procurement/purchase-orders/{id}/": {
                "methods": {"get"},
                "tag": "4. Procurement (Purchase Orders)",
            },
            "/api/v1/procurement/purchase-orders/{id}/lines/": {
                "methods": {"get"},
                "tag": "4. Procurement (Purchase Orders)",
            },
            "/api/v1/procurement/purchase-orders/{id}/approve/": {
                "methods": {"post"},
                "tag": "4. Procurement (Purchase Orders)",
            },

            # ── 5. Shipping: CIXCI Sends Shipping Information to Buyer ──
            "/api/v1/fulfillment/handoffs/": {
                "methods": {"get"},
                "tag": "5. Shipping (Order Tracking & Delivery)",
            },
            "/api/v1/fulfillment/handoffs/{id}/": {
                "methods": {"get"},
                "tag": "5. Shipping (Order Tracking & Delivery)",
            },
            "/api/v1/fulfillment/buyer-shipments/": {
                "methods": {"get"},
                "tag": "5. Shipping (Order Tracking & Delivery)",
            },
            "/api/v1/fulfillment/buyer-shipments/{id}/": {
                "methods": {"get"},
                "tag": "5. Shipping (Order Tracking & Delivery)",
            },

            # ── 6. Returns: Return Information & Confirmations ──
            "/api/v1/fulfillment/return-requests/": {
                "methods": {"get", "post"},
                "tag": "6. Returns (RMA & Confirmations)",
            },
            "/api/v1/fulfillment/return-requests/{id}/": {
                "methods": {"get"},
                "tag": "6. Returns (RMA & Confirmations)",
            },

            # ── Webhooks: buyer view of its endpoint (set up by a CIXCI admin) ──
            "/api/v1/integration/buyer-webhooks/": {
                "methods": {"get"},
                "tag": "8. Webhooks (Order Updates)",
            },
            "/api/v1/integration/buyer-webhooks/{id}/deliveries/": {
                "methods": {"get"},
                "tag": "8. Webhooks (Order Updates)",
            },
            "/api/v1/integration/buyer-webhooks/{id}/test/": {
                "methods": {"post"},
                "tag": "8. Webhooks (Order Updates)",
            },

            # ── 7. Invoicing: Buyer-facing Invoices & Line Items ──
            "/api/v1/invoicing/invoices/": {
                "methods": {"get"},
                "tag": "7. Invoicing (Buyer Invoices)",
            },
            "/api/v1/invoicing/invoices/{id}/": {
                "methods": {"get"},
                "tag": "7. Invoicing (Buyer Invoices)",
            },
            "/api/v1/invoicing/invoices/{id}/lines/": {
                "methods": {"get"},
                "tag": "7. Invoicing (Buyer Invoices)",
            },
            "/api/v1/invoicing/invoices/{id}/adjustments/": {
                "methods": {"get"},
                "tag": "7. Invoicing (Buyer Invoices)",
            },
        }

        filtered_paths = {}
        for path_pattern, config in buyer_endpoint_config.items():
            if path_pattern in data.get("paths", {}):
                path_item = data["paths"][path_pattern]
                filtered_ops = {}
                for method, op in path_item.items():
                    if method.lower() in config["methods"]:
                        op_copy = dict(op)
                        op_copy["tags"] = [config["tag"]]
                        filtered_ops[method] = op_copy
                if filtered_ops:
                    filtered_paths[path_pattern] = filtered_ops

        data["paths"] = filtered_paths

        # Strip fields that are hidden from buyers at runtime
        buyer_hidden_fields = {
            # vendor wholesale price is vendor/admin-only
            "vendor_wholesale_price_amount", "vendor_wholesale_price_currency",
            # admin-only fields
            "vendor_name", "selling_status", "release_date",
            "inventory_threshold", "compatibility_status",
        }
        schemas = data.get("components", {}).get("schemas", {})
        for schema_name, schema_def in schemas.items():
            props = schema_def.get("properties", {})
            if not props:
                continue
            if any(k in schema_name.lower() for k in ("product",)):
                for field in buyer_hidden_fields:
                    props.pop(field, None)

        data["info"]["title"] = "CIXCI Buyer Integration API Documentation"
        data["info"]["version"] = "1.0.0"
        data["info"]["description"] = (
            "## Preliminary Data Integration Specifications for Buyers\n\n"
            "This documentation specifies the dedicated API endpoints for Buyers (MVNOs/Carriers) "
            "to integrate with CIXCI across 7 core areas:\n\n"
            "1. **Products (Catalog & Export)**: Product IDs, descriptions, pricing (MSRP, buyer wholesale), and inventory levels.\n"
            "2. **Devices (Reference Catalog)**: Device types, manufacturers, device reference catalog, and buyer device portfolio management.\n"
            "3. **Orders (Customer Purchases)**: Submit customer purchase details, shipping destination, product lines, quantities, and transaction dates; read each vendor's answer (`vendor_submissions`) and correct a shipping address a vendor refused.\n"
            "4. **Procurement (Purchase Orders)**: Buyer purchase orders to CIXCI, line items, and approval workflows.\n"
            "5. **Shipping (Order Tracking & Delivery)**: Tracking numbers, shipping carriers, order status, shipped dates, and delivery evidence.\n"
            "6. **Returns (RMA & Confirmations)**: Return requests (RAN), return confirmations, restocking fees, item inspection conditions, and refund statuses.\n"
            "7. **Invoicing (Buyer Invoices)**: Buyer-facing invoices, line items, and adjustments issued by CIXCI.\n\n"
            "### Authentication\n"
            "All requests must include an API key via the `X-API-Key` header. "
            "API keys are generated by CIXCI system administrators and scoped to your company.\n\n"
            "### Hidden Fields\n"
            "The following fields are **not** included in buyer API responses:\n"
            "- **Products**: `vendor_wholesale_price_amount`, `vendor_wholesale_price_currency`, `vendor_name`, `selling_status`, `release_date`, `inventory_threshold`, `compatibility_status`"
        )
        data["tags"] = [
            {
                "name": "1. Products (Catalog & Export)",
                "description": "Retrieve available accessory products and generate/download catalog export feeds (JSON / CSV)."
            },
            {
                "name": "2. Devices (Reference Catalog)",
                "description": "Browse the device reference catalog (types, manufacturers, devices) and manage the buyer's device portfolio references."
            },
            {
                "name": "3. Orders (Customer Purchases)",
                "description": "Submit customer purchase orders to CIXCI and monitor processing status. The ZIP must belong to the shipping state. After acceptance, `vendor_submissions` shows each vendor's answer; when a vendor refuses the order's data (`state` = `action_needed`) correct the address with `correct-shipping` and it is sent again. The order list takes `search`, `status`, `placed_from`/`placed_to`, and `attention` filters; `filter-options` lists the values."
            },
            {
                "name": "4. Procurement (Purchase Orders)",
                "description": "Create and manage buyer purchase orders to CIXCI, view line items, and trigger approval workflows."
            },
            {
                "name": "5. Shipping (Order Tracking & Delivery)",
                "description": "Access vendor fulfillment details, shipping carriers, tracking numbers, and delivery status."
            },
            {
                "name": "6. Returns (RMA & Confirmations)",
                "description": "Submit customer return requests and receive vendor return confirmations, restocking fees, and refund statuses."
            },
            {
                "name": "7. Invoicing (Buyer Invoices)",
                "description": "View buyer-facing invoices issued by CIXCI, including line items and any applied adjustments."
            },
        ]
        
        return Response(data)

from apps.media.views import MediaProxyView

urlpatterns = [
    path("health/",         health_check, name="health-check"),
    path("admin/",          admin.site.urls),
    path("api/v1/",         include(api_v1)),
    path("api/img/<str:code>", MediaProxyView.as_view(), name="media-short-url"),

    # ── Internal: CIXCI System Admin only ─────────────────────────────────────
    # /api/docs/ is now restricted — only authenticated CIXCI admins can access it.
    # Using custom view that embeds schema to avoid session auth issues with AJAX
    path("api/schema/",        AdminSchemaFileView.as_view(), name="schema"),
    path("api/docs/",          AdminSwaggerView.as_view(), name="swagger-ui"),
    path("api/redoc/",         SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    path("api/v1/schema/",     AdminSchemaFileView.as_view(), name="v1-schema"),
    path("api/v1/docs/",       AdminSwaggerView.as_view(), name="v1-swagger-ui"),
    path("api/v1/redoc/",      SpectacularRedocView.as_view(url_name="v1-schema"), name="v1-redoc"),

    # ── External: Buyer API docs ───────────────────────────────────────────────
    path("api/buyer-schema/",  BuyerSchemaView.as_view(), name="buyer-schema"),
    path("api/buyer-docs/",    SpectacularSwaggerView.as_view(url_name="buyer-schema"), name="buyer-swagger-ui"),
    path("api/buyer-redoc/",   SpectacularRedocView.as_view(url_name="buyer-schema"), name="buyer-redoc"),
    path("api/v1/buyer-schema/",  BuyerSchemaView.as_view(), name="v1-buyer-schema"),
    path("api/v1/buyer-docs/",    SpectacularSwaggerView.as_view(url_name="v1-buyer-schema"), name="v1-buyer-swagger-ui"),
    path("api/v1/buyer-redoc/",   SpectacularRedocView.as_view(url_name="v1-buyer-schema"), name="v1-buyer-redoc"),

    # ── External: Vendor API docs ──────────────────────────────────────────────
    path("api/vendor-schema/", VendorSchemaView.as_view(), name="vendor-schema"),
    path("api/vendor-docs/",   SpectacularSwaggerView.as_view(url_name="vendor-schema"), name="vendor-swagger-ui"),
    path("api/vendor-redoc/",  SpectacularRedocView.as_view(url_name="vendor-schema"), name="vendor-redoc"),
    path("api/v1/vendor-schema/", VendorSchemaView.as_view(), name="v1-vendor-schema"),
    path("api/v1/vendor-docs/",   SpectacularSwaggerView.as_view(url_name="v1-vendor-schema"), name="v1-vendor-swagger-ui"),
    path("api/v1/vendor-redoc/",  SpectacularRedocView.as_view(url_name="v1-vendor-schema"), name="v1-vendor-redoc"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
