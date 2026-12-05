"""
API Activity: every request that presents a company API key is recorded, including
rejected keys, so CIXCI admins can see who called which endpoint, when, and why a
call failed. Recording never changes or blocks the response.
"""
import logging
import time
import uuid
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode

from django.conf import settings
from django.db.models import Count, Max, Q
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.tenant.mixins import CheckAccessMixin
from .api_activity_models import ApiRequestLog

logger = logging.getLogger(__name__)

TOKEN_PREFIX = "cixci_key_"
ERROR_LIMIT = 2000
SENSITIVE_PARAMS = ("key", "token", "secret", "password")


def presented_token(request):
    """Same header rules as CompanyAPIKeyAuthentication; JWT bearer tokens are ignored."""
    token = request.headers.get("X-API-Key")
    if not token:
        parts = request.headers.get("Authorization", "").split()
        if len(parts) == 2 and parts[0].lower() in ("api-key", "bearer"):
            token = parts[1]
    return token if token and token.startswith(TOKEN_PREFIX) else None


def _masked_query(request):
    pairs = [(name, "***" if any(word in name.lower() for word in SENSITIVE_PARAMS) else value)
             for name, value in parse_qsl(request.META.get("QUERY_STRING", ""), keep_blank_values=True)]
    return urlencode(pairs)[:1000]


def _error_text(response):
    if response.status_code < 400 or getattr(response, "streaming", False):
        return ""
    try:
        return response.content[:ERROR_LIMIT].decode("utf-8", errors="replace")
    except Exception:
        return ""


def record_request(request, response, token, started):
    from apps.tenant.models import Company
    from .models import CompanyAPIKey
    key = getattr(request, "auth", None)
    if not isinstance(key, CompanyAPIKey):
        # Rejected or inactive keys are still attributed when the token is known.
        key = CompanyAPIKey.objects.filter(token=token).first()
    company_id = key.company_scope_reference if key else None
    user = getattr(request, "user", None)
    authenticated = bool(user and getattr(user, "is_authenticated", False))
    ApiRequestLog.objects.create(
        api_key=key,
        key_label=key.label if key else "",
        key_prefix=token[:14],
        company_scope_reference=company_id,
        company_name=(Company.objects.filter(pk=company_id).values_list("name", flat=True).first() or "") if company_id else "",
        entity_reference=getattr(user, "entity_id", None) if authenticated else None,
        user_reference=user.pk if authenticated else None,
        storefront_reference=(request.headers.get("X-CIXCI-Storefront") or request.GET.get("integration_scope_id") or "")[:64],
        method=request.method[:10],
        path=request.path[:500],
        query_string=_masked_query(request),
        status_code=response.status_code,
        duration_ms=int((time.monotonic() - started) * 1000),
        # nginx sets X-Real-IP from the connecting address; X-Forwarded-For can be supplied by the caller.
        ip_address=request.headers.get("X-Real-IP") or request.META.get("REMOTE_ADDR") or None,
        user_agent=request.headers.get("User-Agent", "")[:300],
        error_message=_error_text(response),
    )


class ApiKeyRequestLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = presented_token(request) if request.path.startswith("/api/") else None
        if not token:
            return self.get_response(request)
        started = time.monotonic()
        response = self.get_response(request)
        try:
            record_request(request, response, token, started)
        except Exception:
            logger.exception("Could not record API key request %s %s", request.method, request.path)
        return response


def purge_old_request_logs():
    days = getattr(settings, "API_REQUEST_LOG_RETENTION_DAYS", 90)
    deleted, _ = ApiRequestLog.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()
    from .vendor_activity import purge_old_vendor_logs
    deleted += purge_old_vendor_logs(days)
    if deleted:
        logger.info("Purged %s API request log rows older than %s days", deleted, days)
    return deleted


STATUS_FILTERS = {
    "errors": Q(status_code__gte=400),
    "success": Q(status_code__lt=400),
    "4xx": Q(status_code__gte=400, status_code__lt=500),
    "5xx": Q(status_code__gte=500),
}


class ApiRequestLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = ApiRequestLog
        fields = [
            "id", "created_at", "api_key", "key_label", "key_prefix", "company_scope_reference", "company_name",
            "entity_reference", "storefront_reference", "method", "path", "query_string", "status_code",
            "duration_ms", "ip_address", "user_agent", "error_message",
        ]
        read_only_fields = fields


class ApiRequestLogViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    """CIXCI admins only: request history for every company API key."""
    serializer_class = ApiRequestLogSerializer
    permission_classes = [IsAuthenticated]
    required_capability = "integration.operations.view"

    def _filtered(self, *, with_key=True):
        if not getattr(self.request.user, "is_cixci_admin", False):
            return ApiRequestLog.objects.none()
        params = self.request.query_params
        qs = ApiRequestLog.objects.all()
        for name, field in (("company", "company_scope_reference"), ("api_key", "api_key_id")):
            if params.get(name) and (with_key or name != "api_key"):
                try:
                    qs = qs.filter(**{field: uuid.UUID(params[name])})
                except ValueError:
                    return ApiRequestLog.objects.none()
        if params.get("unknown_key") == "true":
            qs = qs.filter(api_key__isnull=True)
        if with_key and params.get("key_prefix"):
            qs = qs.filter(key_prefix=params["key_prefix"])
        if params.get("status") in STATUS_FILTERS:
            qs = qs.filter(STATUS_FILTERS[params["status"]])
        elif (params.get("status") or "").isdigit():
            qs = qs.filter(status_code=int(params["status"]))
        if params.get("search"):
            qs = qs.filter(path__icontains=params["search"])
        try:
            hours = int(params.get("since_hours") or 0)
        except ValueError:
            hours = 0
        if hours > 0:
            qs = qs.filter(created_at__gte=timezone.now() - timedelta(hours=hours))
        return qs

    def get_queryset(self):
        return self._filtered()

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """One row per key (and one for unrecognised keys) over the selected period."""
        qs = self._filtered(with_key=False)
        groups = list(qs.values("api_key", "key_label", "key_prefix", "company_scope_reference", "company_name")
                      .annotate(total=Count("id"), errors=Count("id", filter=Q(status_code__gte=400)), last_at=Max("created_at"))
                      .order_by("-last_at")[:200])
        for group in groups:
            same = qs.filter(api_key=group["api_key"]) if group["api_key"] else qs.filter(api_key__isnull=True, key_prefix=group["key_prefix"])
            last_error = same.filter(status_code__gte=400).order_by("-created_at").values("created_at", "status_code", "path").first()
            group["last_error"] = last_error
        return Response({
            "retention_days": getattr(settings, "API_REQUEST_LOG_RETENTION_DAYS", 90),
            "total": qs.count(),
            "errors": qs.filter(status_code__gte=400).count(),
            "keys": groups,
        })
