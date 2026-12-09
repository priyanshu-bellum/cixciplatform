"""Vendor Financial API: a vendor reads its own CIXCI statements and answers them.

Routes (names approved by the client, 2026-12-08), under /api/v1/vendor-finance/:
  GET  statements/                 own issued statements
  GET  statements/{id}/            one statement with totals and the latest response
  GET  statements/{id}/lines/      its lines (Vendor Wholesale; no buyer price or commission)
  GET  statements/{id}/adjustments/  its return adjustments, each linked to the line it reverses
  POST statements/{id}/responses/  confirm or dispute it; the statement itself is not changed

A vendor user and a vendor company API key reach the same data; a key needs the
finance:read permission to read and finance:dispute to answer a statement. Evidence
submission, credit memos and reconciliation results are in vendor_evidence_api.py.
"""
from django.urls import include, path
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.tenant.mixins import CheckAccessMixin

from .models import Invoice, InvoiceAdjustment, InvoiceLine, InvoiceStatus, InvoiceType, VendorStatementResponse
from .vendor_evidence_api import (
    CreditMemoViewSet, EvidenceSubmissionViewSet, ReconciliationViewSet, require_key_permission,
)

# A statement reaches the vendor once CIXCI has issued it.
NOT_ISSUED = (InvoiceStatus.DRAFT, InvoiceStatus.PENDING_VALIDATION, InvoiceStatus.VALIDATION_FAILED, InvoiceStatus.READY)


def _amount(source=None):
    """A document amount: cents (client decision 2026-12-09). Unit prices keep 4 places."""
    return serializers.DecimalField(source=source, max_digits=14, decimal_places=2, read_only=True)


class StatementResponseSerializer(serializers.ModelSerializer):
    statement_grand_total = _amount()

    class Meta:
        model = VendorStatementResponse
        fields = ["id", "response", "note", "references", "statement_status", "statement_grand_total", "created_at"]
        read_only_fields = ["id", "statement_status", "statement_grand_total", "created_at"]

    def validate_references(self, value):
        if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() or len(item) > 200 for item in value) or len(value) > 50:
            raise serializers.ValidationError("Send up to 50 references, each a text of at most 200 characters.")
        return [item.strip() for item in value]

    def validate(self, attrs):
        if attrs.get("response") == VendorStatementResponse.DISPUTED and not str(attrs.get("note") or "").strip():
            raise serializers.ValidationError({"note": "Say what is disputed."})
        return attrs


class StatementSerializer(serializers.ModelSerializer):
    period_start = serializers.DateField(source="period.period_start", read_only=True)
    period_end = serializers.DateField(source="period.period_end", read_only=True)
    subtotal = _amount()
    vendor_commission_total = _amount("commission_total")
    adjustment_total = _amount()
    grand_total = _amount()
    line_count = serializers.SerializerMethodField()
    latest_response = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            "id", "invoice_number", "status", "period_start", "period_end", "currency", "subtotal", "vendor_commission_total",
            "adjustment_total", "grand_total", "issued_at", "line_count", "latest_response",
        ]
        read_only_fields = fields

    def get_line_count(self, obj):
        return obj.lines.count()

    def get_latest_response(self, obj):
        latest = obj.vendor_responses.order_by("-created_at").first()
        return StatementResponseSerializer(latest).data if latest else None


class StatementLineSerializer(serializers.ModelSerializer):
    suborder = serializers.UUIDField(source="source_suborder_reference", read_only=True)
    description = serializers.CharField(source="line_description", read_only=True)
    unit_price = serializers.DecimalField(source="unit_price_snapshot", max_digits=12, decimal_places=4, read_only=True)
    line_total = _amount()

    class Meta:
        model = InvoiceLine
        fields = ["id", "suborder", "buyer_order_number", "sku", "upc", "description", "quantity", "unit_price",
                  "line_total", "currency", "delivered_date"]
        read_only_fields = fields


class StatementAdjustmentSerializer(serializers.ModelSerializer):
    kind = serializers.CharField(source="adjustment_kind", read_only=True)
    amount = _amount()
    line = serializers.UUIDField(source="original_line_id", read_only=True)
    line_statement = serializers.UUIDField(source="original_line.invoice_id", read_only=True, default=None)
    sku = serializers.CharField(source="original_line.sku", read_only=True, default="")
    buyer_order_number = serializers.CharField(source="original_line.buyer_order_number", read_only=True, default="")

    class Meta:
        model = InvoiceAdjustment
        fields = ["id", "kind", "amount", "currency", "reason", "line", "line_statement", "sku", "buyer_order_number", "created_at"]
        read_only_fields = fields


class VendorStatementViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = StatementSerializer
    action_capability_map = {
        "list": "invoicing.invoice.list",
        "retrieve": "invoicing.invoice.read",
        "lines": "invoicing.invoice.read",
        "adjustments": "invoicing.invoice.read",
        "responses": "invoicing.statement.respond",
    }

    def _vendor_company(self):
        user = self.request.user
        company = getattr(getattr(user, "entity", None), "company", None)
        return company if company is not None and company.company_type == "vendor" else None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_key_permission(request, "finance:dispute" if self.action == "responses" else "finance:read")

    def get_queryset(self):
        user = self.request.user
        statements = Invoice.objects.select_related("period").filter(
            invoice_type=InvoiceType.VENDOR_STATEMENT).order_by("-created_at")
        if getattr(user, "is_cixci_admin", False):
            return statements
        company = self._vendor_company()
        if company is None:
            raise PermissionDenied("Vendor statements are available to vendor companies only.")
        return statements.filter(counterparty_reference=company.id, company_scope_reference=company.id).exclude(status__in=NOT_ISSUED)

    @action(detail=True, methods=["get"])
    def lines(self, request, pk=None):
        statement = self.get_object()
        rows = statement.lines.all().order_by("delivered_date", "buyer_order_number", "sku", "created_at")
        page = self.paginate_queryset(rows)
        if page is not None:
            return self.get_paginated_response(StatementLineSerializer(page, many=True).data)
        return Response(StatementLineSerializer(rows, many=True).data)

    @action(detail=True, methods=["get"])
    def adjustments(self, request, pk=None):
        statement = self.get_object()
        rows = statement.adjustments.select_related("original_line").order_by("created_at")
        return Response(StatementAdjustmentSerializer(rows, many=True).data)

    @action(detail=True, methods=["post"])
    def responses(self, request, pk=None):
        """Confirm or dispute this statement. Nothing on the statement changes."""
        company = self._vendor_company()
        if company is None:
            raise PermissionDenied("Only the vendor a statement belongs to can answer it.")
        statement = self.get_object()
        serializer = StatementResponseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        answer = serializer.save(
            statement=statement, vendor_company_reference=company.id, responded_by=request.user.id,
            statement_status=statement.status, statement_grand_total=statement.grand_total)

        from apps.audit.models import AuditRecord
        AuditRecord.objects.create(
            event_code=f"invoicing.vendor_statement.{answer.response}",
            event_description=f"Vendor {answer.response} statement {statement.id} (total {statement.grand_total} {statement.currency}).",
            status="success", actor_reference=request.user.id, company_scope_reference=company.id,
            source_module="invoicing", source_record_type="Invoice", source_record_id=statement.id)
        return Response(StatementResponseSerializer(answer).data, status=201)


router = DefaultRouter()
router.register("statements", VendorStatementViewSet, basename="vendor-finance-statement")
router.register("reconciliation-submissions", EvidenceSubmissionViewSet, basename="vendor-finance-submission")
router.register("credit-memos", CreditMemoViewSet, basename="vendor-finance-credit-memo")
router.register("reconciliations", ReconciliationViewSet, basename="vendor-finance-reconciliation")

urlpatterns = [path("", include(router.urls))]
