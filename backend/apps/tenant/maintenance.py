"""
Maintenance mode (admin decisions, TASK-035):
- CIXCI admins keep full access to the app and API; everyone else, including
  company API keys, receives 503 with the expected end time.
- The window ends by itself at ``ends_at``.
- Signed inbound webhooks (vendor commerce, carrier tracking) are still accepted
  so provider events are not lost.
- Celery beat does not publish scheduled jobs during the window.
"""
import json
import logging
import math

from django.core.cache import cache
from django.http import JsonResponse
from django.urls import Resolver404, resolve
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers, status
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

CACHE_KEY = "platform_maintenance_state"
CACHE_SECONDS = 10
DEFAULT_MESSAGE = "CIXCI is undergoing scheduled maintenance. Please try again after the time shown."
OPEN_PREFIXES = ("/api/v1/maintenance/", "/api/v1/auth/", "/admin/", "/api/img/")
OPEN_ROUTES = {"vendor-webhook-receiver", "carrier-webhook", "health-check"}


def _stored_state():
    state = cache.get(CACHE_KEY)
    if state is None:
        from .maintenance_models import PlatformMaintenance
        row = PlatformMaintenance.objects.filter(pk=1).first()
        state = {
            "enabled": bool(row and row.is_enabled),
            "started_at": row.started_at.isoformat() if row and row.started_at else None,
            "ends_at": row.ends_at.isoformat() if row and row.ends_at else None,
            "message": (row.message if row else "") or "",
        }
        cache.set(CACHE_KEY, state, CACHE_SECONDS)
    return state


def current_maintenance():
    """Public view of the window; ``active`` is false once ``ends_at`` has passed."""
    state = _stored_state()
    ends_at = parse_datetime(state["ends_at"]) if state["ends_at"] else None
    active = state["enabled"] and (ends_at is None or timezone.now() < ends_at)
    return {
        "active": active,
        "started_at": state["started_at"] if active else None,
        "ends_at": state["ends_at"] if active else None,
        "message": (state["message"] or DEFAULT_MESSAGE) if active else "",
    }


def is_platform_admin(user):
    return bool(user and getattr(user, "is_authenticated", False) and (
        getattr(user, "is_cixci_admin", False)
        or getattr(getattr(user, "company", None), "company_type", None) == "cixci_internal"))


def _request_user(request):
    """The request is checked before DRF runs, so the JWT is read here."""
    user = getattr(request, "user", None)
    if is_platform_admin(user):
        return user
    header = request.headers.get("Authorization", "").split()
    if len(header) != 2 or header[0] != "Bearer" or header[1].startswith("cixci_key_"):
        return None
    try:
        from rest_framework_simplejwt.authentication import JWTAuthentication
        result = JWTAuthentication().authenticate(request)
    except Exception:
        return None
    return result[0] if result else None


def _retry_after(state):
    ends_at = parse_datetime(state["ends_at"]) if state["ends_at"] else None
    return max(60, math.ceil((ends_at - timezone.now()).total_seconds())) if ends_at else 3600


def maintenance_payload(state):
    return {"error": True, "status_code": 503, "code": "maintenance", "detail": state["message"], "maintenance": state}


class MaintenanceModeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/api/") or request.path.startswith(OPEN_PREFIXES):
            return self.get_response(request)
        state = current_maintenance()
        if not state["active"]:
            return self.get_response(request)
        try:
            if resolve(request.path_info).url_name in OPEN_ROUTES:
                return self.get_response(request)
        except Resolver404:
            pass
        if is_platform_admin(_request_user(request)):
            return self.get_response(request)
        response = JsonResponse(maintenance_payload(state), status=503)
        response["Retry-After"] = str(_retry_after(state))
        return response


class MaintenanceActive(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "maintenance"


def reject_login_during_maintenance(user):
    state = current_maintenance()
    if state["active"] and not is_platform_admin(user):
        raise MaintenanceActive(state["message"])


class MaintenanceSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    ends_at = serializers.DateTimeField(required=False, allow_null=True)
    message = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    def validate(self, attrs):
        if attrs["enabled"]:
            ends_at = attrs.get("ends_at")
            if not ends_at:
                raise serializers.ValidationError({"ends_at": "Set when maintenance should end."})
            if ends_at <= timezone.now():
                raise serializers.ValidationError({"ends_at": "The end time must be in the future."})
        return attrs


class MaintenanceView(APIView):
    """GET is public so the sign-in page can show the window; PUT is CIXCI admins only."""
    permission_classes = [AllowAny]
    # Every open tab polls the status; it is served from a 10 second cache.
    throttle_classes = []

    def perform_authentication(self, request):
        # A stale token on the sign-in page must not turn the public GET into a 401.
        if request.method != "GET":
            request.user  # noqa: B018 - triggers authentication

    def get(self, request):
        state = current_maintenance()
        stored = _stored_state()
        # Admin screens also need the switch as saved, including a window that ended by itself.
        return Response({**state, "enabled": stored["enabled"], "saved_ends_at": stored["ends_at"]})

    def put(self, request):
        if not is_platform_admin(request.user):
            return Response({"detail": "Only CIXCI admins can change maintenance mode."}, status=status.HTTP_403_FORBIDDEN)
        serializer = MaintenanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        from .maintenance_models import PlatformMaintenance
        row, _ = PlatformMaintenance.objects.get_or_create(pk=1)
        before = {"enabled": row.is_enabled, "ends_at": row.ends_at, "message": row.message}
        was_active = current_maintenance()["active"]
        row.is_enabled = data["enabled"]
        if data["enabled"]:
            row.ends_at = data["ends_at"]
            row.message = data.get("message", row.message)
            if not was_active:
                row.started_at = timezone.now()
        row.updated_by = request.user
        row.updated_at = timezone.now()
        row.save()
        cache.delete(CACHE_KEY)
        _audit(request.user, row, before)
        return self.get(request)


def _audit(user, row, before):
    import uuid
    from apps.audit.models import AuditRecord
    after = {"enabled": row.is_enabled, "ends_at": row.ends_at, "message": row.message}
    AuditRecord.objects.create(
        event_code="platform.maintenance." + ("enabled" if row.is_enabled else "disabled"),
        event_description=json.dumps({"before": before, "after": after}, default=str),
        status="success", actor_reference=user.id,
        company_scope_reference=getattr(getattr(user, "entity", None), "company_id", None) or uuid.UUID(int=0),
        source_module="tenant", source_record_type="PlatformMaintenance", source_record_id=uuid.UUID(int=row.pk),
    )


try:
    from django_celery_beat.schedulers import DatabaseScheduler

    class MaintenanceAwareScheduler(DatabaseScheduler):
        """Scheduled jobs are skipped (not queued) while maintenance is active."""

        def apply_entry(self, entry, producer=None):
            try:
                active = current_maintenance()["active"]
            except Exception:
                logger.exception("Could not read maintenance state; running %s", entry.name)
                active = False
            if active:
                logger.info("Maintenance active: skipped scheduled job %s", entry.name)
                return
            return super().apply_entry(entry, producer=producer)
except ImportError:  # pragma: no cover - beat is not installed in every image
    pass
