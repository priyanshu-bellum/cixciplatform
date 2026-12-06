"""
Vendor Activity: what CIXCI sent to each vendor API, what came back, and every
webhook a vendor sent. Bodies keep their shape with the customer's name, street
lines, phone and email masked and credentials redacted (user decision, TASK-043).
Recording never changes or blocks the integration itself.
"""
import contextvars
import json
import logging
import uuid
from contextlib import contextmanager
from datetime import timedelta
from urllib.parse import urlsplit

from django.db.models import Count, Max, Q
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.tenant.mixins import CheckAccessMixin
from .vendor_activity_models import VendorRequestLog

logger = logging.getLogger(__name__)

BODY_LIMIT = 20000
PERSONAL_KEYS = {"name", "first_name", "last_name", "addressee", "line1", "line2", "addr1", "addr2", "address1", "address2",
                 "address_1", "address_2", "street", "phone", "phone_number", "email", "customer_email", "customer_first_name",
                 "customer_last_name"}
SECRET_KEYS = {"secret", "signing_secret", "token", "api_key", "password", "authorization", "credential"}
_context = contextvars.ContextVar("vendor_activity", default=None)


def mask(value):
    """The same structure with personal fields as *** and secrets as [REDACTED]."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            lowered = str(key).casefold()
            if lowered in SECRET_KEYS or lowered.endswith("_secret"):
                result[key] = "[REDACTED]"
            elif lowered in PERSONAL_KEYS and item not in (None, ""):
                result[key] = "***"
            else:
                result[key] = mask(item)
        return result
    if isinstance(value, list):
        return [mask(item) for item in value]
    return value


def body_text(value, credentials=()):
    if value is None or value == "":
        return ""
    if isinstance(value, (bytes, bytearray)):
        try:
            value = json.loads(value)
        except (ValueError, UnicodeDecodeError):
            value = value.decode("utf-8", errors="replace")
    text = json.dumps(mask(value), default=str) if isinstance(value, (dict, list)) else str(value)
    for secret in credentials:
        if secret:
            text = text.replace(str(secret), "[REDACTED]")
    return text[:BODY_LIMIT]


@contextmanager
def vendor_activity(kind, *, vendor_company_id=None, bodies=True, **links):
    """Requests made inside this block are recorded with these links (dispatch, order, PO…)."""
    token = _context.set({"kind": kind, "vendor_company_id": vendor_company_id, "bodies": bodies, **links})
    try:
        yield
    finally:
        _context.reset(token)


def _vendor_name(company_id):
    if not company_id:
        return ""
    from apps.tenant.models import Company
    return Company.objects.filter(pk=company_id).values_list("name", flat=True).first() or ""


def record_outbound(*, method, url, params, body, status, response, error, duration_ms, credentials=()):
    context = _context.get()
    if context is None:
        return
    try:
        bodies = context.get("bodies", True)
        parts = urlsplit(url)
        failure_body = getattr(error, "provider_body", None) if error is not None else None
        VendorRequestLog.objects.create(
            direction=VendorRequestLog.OUTBOUND, kind=context["kind"][:40],
            vendor_company_id=context.get("vendor_company_id"), vendor_name=_vendor_name(context.get("vendor_company_id")),
            connection_id=context.get("connection_id"), profile_id=context.get("profile_id"),
            method=method[:10], url=f"{parts.scheme}://{parts.netloc}{parts.path}"[:500],
            query=body_text(params or {}, credentials)[:500] if params else "",
            status_code=status if status is not None else getattr(error, "status", None),
            duration_ms=duration_ms,
            request_body=body_text(body, credentials) if bodies else "",
            response_body=body_text(response if error is None else failure_body, credentials) if (bodies or error is not None) else "",
            error_code=((getattr(error, "provider_code", None) or getattr(error, "code", "")) if error is not None else "")[:100],
            error_message=(getattr(error, "provider_message", "") or "")[:2000] if error is not None else "",
            provider_request_id=(getattr(error, "request_id", "") or "")[:100] if error is not None else str(context.get("provider_request_id") or "")[:100],
            dispatch_id=context.get("dispatch_id"), suborder_id=context.get("suborder_id"), order_id=context.get("order_id"),
            buyer_order_number=str(context.get("buyer_order_number") or "")[:200], po_number=str(context.get("po_number") or "")[:200],
        )
    except Exception:
        logger.exception("Could not record vendor request %s %s", method, url)


def record_dispatch_note(dispatch, *, error_code, message, payload=None):
    """An order CIXCI tried to send but did not put on the wire (setup missing, preview mode,
    invalid data), so Vendor Activity shows every attempt, not only HTTP calls."""
    try:
        suborder = dispatch.suborder
        profile = dispatch.profile
        VendorRequestLog.objects.create(
            direction=VendorRequestLog.OUTBOUND, kind="order_not_sent",
            vendor_company_id=dispatch.vendor_company_id, vendor_name=_vendor_name(dispatch.vendor_company_id),
            connection_id=getattr(profile, "connection_id", None), profile_id=getattr(profile, "pk", None),
            method="POST", url=(dispatch.transport_origin or "") + ((dispatch.config_snapshot or {}).get("order", {}).get("path") or ""),
            status_code=None, request_body=body_text(payload) if payload is not None else "",
            error_code=str(error_code)[:100], error_message=str(message)[:2000],
            dispatch_id=dispatch.pk, suborder_id=dispatch.suborder_id, order_id=getattr(suborder, "order_id", None),
            buyer_order_number=str((getattr(suborder, "routing_snapshot", None) or {}).get("buyer_order_number") or "")[:200],
            po_number=dispatch.po_number,
        )
    except Exception:
        logger.exception("Could not record unsent order %s", getattr(dispatch, "pk", None))


def record_inbound(*, profile, receiver_id, request, response, duration_ms):
    """One row per webhook delivery, accepted or refused."""
    try:
        try:
            payload = json.loads(request.body or b"{}")
        except (ValueError, UnicodeDecodeError):
            payload = None
        try:
            answer = json.loads(response.content or b"{}")
        except (ValueError, UnicodeDecodeError):
            answer = {}
        event_type = po_number = ""
        if isinstance(payload, dict):
            config = (profile.config or {}).get("webhook", {}) if profile else {}
            from .catalog_config import path_value
            event_type = str(path_value(payload, config.get("type_path") or "type") or "")[:100]
            data = path_value(payload, config.get("data_path") or "data") or {}
            record = next((value for value in data.values() if isinstance(value, dict)), {}) if isinstance(data, dict) else {}
            po_number = str(record.get("po_number") or "")[:200]
        from .models import SupplierOrderDispatch
        dispatch = SupplierOrderDispatch.objects.filter(po_number=po_number).select_related("suborder").first() if po_number else None
        failed = response.status_code >= 400
        VendorRequestLog.objects.create(
            direction=VendorRequestLog.INBOUND, kind="webhook",
            vendor_company_id=getattr(profile, "vendor_company_id", None), vendor_name=_vendor_name(getattr(profile, "vendor_company_id", None)),
            connection_id=getattr(profile, "connection_id", None), profile_id=getattr(profile, "pk", None),
            method=request.method, url=f"/api/v1/integration/webhooks/{receiver_id}/", status_code=response.status_code,
            duration_ms=duration_ms, request_body=body_text(request.body), response_body=body_text(answer),
            error_code=str(answer.get("error") or "")[:100] if failed and isinstance(answer, dict) else "",
            event_type=event_type, po_number=po_number,
            dispatch_id=getattr(dispatch, "pk", None), suborder_id=getattr(dispatch, "suborder_id", None),
            order_id=getattr(getattr(dispatch, "suborder", None), "order_id", None),
        )
    except Exception:
        logger.exception("Could not record vendor webhook for receiver %s", receiver_id)


def purge_old_vendor_logs(days):
    deleted, _ = VendorRequestLog.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()
    return deleted


class VendorRequestLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorRequestLog
        fields = [
            "id", "created_at", "direction", "kind", "vendor_company", "vendor_name", "method", "url", "query", "status_code",
            "duration_ms", "request_body", "response_body", "error_code", "error_message", "provider_request_id", "event_type",
            "dispatch_id", "suborder_id", "order_id", "buyer_order_number", "po_number",
        ]
        read_only_fields = fields


class VendorRequestLogViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    """CIXCI admins only: vendor API traffic in both directions."""
    serializer_class = VendorRequestLogSerializer
    permission_classes = [IsAuthenticated]
    required_capability = "integration.operations.view"

    def _filtered(self):
        if not getattr(self.request.user, "is_cixci_admin", False):
            return VendorRequestLog.objects.none()
        params = self.request.query_params
        qs = VendorRequestLog.objects.all()
        if params.get("vendor"):
            try:
                qs = qs.filter(vendor_company_id=uuid.UUID(params["vendor"]))
            except ValueError:
                return VendorRequestLog.objects.none()
        if params.get("direction") in (VendorRequestLog.OUTBOUND, VendorRequestLog.INBOUND):
            qs = qs.filter(direction=params["direction"])
        if params.get("kind"):
            qs = qs.filter(kind=params["kind"])
        if params.get("status") == "errors":
            qs = qs.filter(Q(status_code__gte=400) | Q(status_code__isnull=True) | ~Q(error_code=""))
        if params.get("search"):
            term = params["search"].strip()
            qs = qs.filter(Q(po_number__icontains=term) | Q(buyer_order_number__icontains=term) | Q(url__icontains=term)
                           | Q(provider_request_id__icontains=term) | Q(event_type__icontains=term))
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
        qs = self._filtered()
        failed = Q(status_code__gte=400) | Q(status_code__isnull=True) | ~Q(error_code="")
        vendors = list(qs.values("vendor_company", "vendor_name").annotate(
            total=Count("id"), errors=Count("id", filter=failed), outbound=Count("id", filter=Q(direction="outbound")),
            inbound=Count("id", filter=Q(direction="inbound")), last_at=Max("created_at")).order_by("-last_at")[:100])
        for row in vendors:
            last = qs.filter(failed, vendor_company=row["vendor_company"]).order_by("-created_at").values(
                "created_at", "kind", "status_code", "error_code", "error_message").first()
            row["last_error"] = last
        from django.conf import settings
        return Response({"retention_days": getattr(settings, "API_REQUEST_LOG_RETENTION_DAYS", 90), "total": qs.count(), "errors": qs.filter(failed).count(), "vendors": vendors})

    @action(detail=False, methods=["get"], url_path="order-trace")
    def order_trace(self, request):
        """One order end to end: buyer request, accepted lines, vendor requests, webhooks, dispatch state."""
        if not getattr(request.user, "is_cixci_admin", False):
            return Response({"detail": "Only CIXCI admins can trace orders."}, status=403)
        from apps.routing.models import Order
        from apps.tenant.models import Company
        from .models import ApiRequestLog, SupplierOrderDispatch
        term = (request.query_params.get("order") or "").strip()
        order = None
        try:
            order = Order.objects.filter(pk=uuid.UUID(term)).first()
        except ValueError:
            order = Order.objects.filter(buyer_order_number_reference=term).order_by("-created_at").first()
        if order is None:
            dispatch = SupplierOrderDispatch.objects.filter(po_number=term).select_related("suborder").first()
            order = dispatch.suborder.order if dispatch else None
        if order is None:
            return Response({"detail": "No order matches that id, buyer order number or supplier PO."}, status=404)
        suborders = []
        for sub in order.routed_suborders.all():
            dispatch = SupplierOrderDispatch.objects.filter(suborder=sub).first()
            suborders.append({
                "suborder_id": str(sub.pk), "vendor": Company.objects.filter(pk=sub.vendor_company_reference).values_list("name", flat=True).first(),
                "status": sub.status,
                "dispatch": {"po_number": dispatch.po_number, "mode": dispatch.mode, "status": dispatch.status, "error_code": dispatch.last_error_code,
                             "attempts": dispatch.attempt_count, "external_order_id": dispatch.external_order_id,
                             "summary": mask(dispatch.response_summary or {})} if dispatch else None,
            })
        shipping = {}
        first = order.routed_suborders.first()
        if first and isinstance(first.routing_snapshot, dict):
            from apps.routing.acceptance import current_customer_shipping
            shipping = mask(current_customer_shipping(first))
        lines = [{"sku": line.source_snapshot.get("sku"), "product_name": line.source_snapshot.get("product_name"), "quantity": line.quantity,
                  "vendor": line.source_snapshot.get("vendor_name")} for line in order.accepted_lines.all()]
        window = (order.created_at - timedelta(minutes=2), order.created_at + timedelta(minutes=2))
        buyer_requests = list(ApiRequestLog.objects.filter(company_scope_reference=order.company_scope_reference,
            path__startswith="/api/v1/routing/orders", method="POST", created_at__range=window).values(
            "created_at", "key_label", "status_code", "duration_ms", "error_message", "user_agent"))
        vendor_rows = VendorRequestLogSerializer(VendorRequestLog.objects.filter(
            Q(order_id=order.pk) | Q(po_number__in=[s["dispatch"]["po_number"] for s in suborders if s["dispatch"]])).order_by("created_at"), many=True).data
        return Response({
            "order": {"id": str(order.pk), "buyer": Company.objects.filter(pk=order.company_scope_reference).values_list("name", flat=True).first(),
                      "buyer_order_number": order.buyer_order_number_reference, "status": order.status, "created_at": order.created_at,
                      "shipping": shipping, "lines": lines},
            "buyer_requests": buyer_requests, "suborders": suborders, "vendor_requests": vendor_rows,
        })
