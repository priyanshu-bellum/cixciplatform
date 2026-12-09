"""Invoice Management — Serializers + ViewSets + URLs"""
import logging
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from rest_framework import serializers, viewsets, filters, status as http_status
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from django.db import transaction

from apps.tenant.mixins import CheckAccessMixin
from apps.tenant.services import check_access
from django.db.models import Q
from .models import (
    InvoiceRun, InvoiceRunStatus, InvoiceStatus,
    InvoicePeriod, Invoice, InvoiceLine, InvoiceAdjustment,
    InvoiceExceptionRecord, InvoiceReport,
    VendorReconciliationUploadJob, VendorReconciliationMatchResult,
)

logger = logging.getLogger(__name__)

# ─── State Machine: valid transitions ────────────────────────────────────────

INVOICE_RUN_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"scheduled", "queued", "running", "cancelled"},
    "scheduled": {"queued", "running", "cancelled"},
    "queued": {"initializing", "cancelled"},
    "initializing": {"running", "failed", "cancelled"},
    "running": {"paused", "partially_complete", "complete", "failed"},
    "paused": {"running", "cancelled"},
    "partially_complete": {"running", "complete", "failed", "pending_review"},
    "pending_review": {"complete", "cancelled", "running"},
    "complete": {"archived", "superseded"},
    "failed": {"rolled_back", "draft"},
    "rolled_back": {"draft"},
    "validation_failed": {"draft", "cancelled"},
    "cancelled": set(),
    "superseded": {"archived"},
    "archived": set(),
}

INVOICE_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"pending_validation", "ready", "void"},
    "pending_validation": {"validation_failed", "ready"},
    "validation_failed": {"draft", "void"},
    "ready": {"issued", "void"},
    "issued": {"sent", "disputed", "void", "superseded"},
    "sent": {"acknowledged", "disputed", "overdue", "void"},
    "acknowledged": {"partially_paid", "paid", "disputed", "overdue"},
    "disputed": {"acknowledged", "void", "superseded"},
    "partially_paid": {"paid", "overdue", "disputed"},
    "paid": {"archived"},
    "overdue": {"paid", "partially_paid", "void", "disputed"},
    "void": {"archived"},
    "superseded": {"archived"},
    "archived": set(),
}


NOT_ISSUED_STATUSES = ("draft", "pending_validation", "validation_failed", "ready")
VENDOR_DOCUMENT_TYPES = ("vendor_statement", "vendor_payable_package")


# ─── Serializers ──────────────────────────────────────────────────────────────

class InvoiceRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceRun
        fields = [
            "id", "status", "company_scope_reference", "run_label",
            "idempotency_key", "scheduled_for", "started_at", "completed_at",
            "error_detail", "created_at",
        ]
        read_only_fields = ["id", "created_at", "started_at", "completed_at"]


class InvoicePeriodSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoicePeriod
        fields = [
            "id", "run", "company_scope_reference",
            "period_start", "period_end", "channel",
            "is_closed", "closed_at", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class InvoiceListSerializer(serializers.ModelSerializer):
    counterparty_name = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            "id", "invoice_number", "invoice_type", "status",
            "counterparty_role", "counterparty_reference", "counterparty_name",
            "company_scope_reference", "company_name",
            "grand_total", "currency", "issued_at", "created_at",
        ]
        read_only_fields = ["id", "invoice_number", "created_at"]

    def get_counterparty_name(self, obj):
        try:
            from apps.tenant.models import Company
            c = Company.objects.filter(id=obj.counterparty_reference).first()
            return c.name if c else str(obj.counterparty_reference)[:8]
        except Exception:
            return str(obj.counterparty_reference)[:8]

    def get_company_name(self, obj):
        try:
            from apps.tenant.models import Company
            c = Company.objects.filter(id=obj.company_scope_reference).first()
            return c.name if c else str(obj.company_scope_reference)[:8]
        except Exception:
            return str(obj.company_scope_reference)[:8]


class InvoiceDetailSerializer(serializers.ModelSerializer):
    counterparty_name = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = "__all__"
        read_only_fields = [
            "id", "invoice_number", "created_at", "updated_at",
            "quickbooks_payment_status_reference", "auto_payment_submitted",
        ]

    def get_counterparty_name(self, obj):
        try:
            from apps.tenant.models import Company
            c = Company.objects.filter(id=obj.counterparty_reference).first()
            return c.name if c else str(obj.counterparty_reference)[:8]
        except Exception:
            return str(obj.counterparty_reference)[:8]

    def get_company_name(self, obj):
        try:
            from apps.tenant.models import Company
            c = Company.objects.filter(id=obj.company_scope_reference).first()
            return c.name if c else str(obj.company_scope_reference)[:8]
        except Exception:
            return str(obj.company_scope_reference)[:8]


class InvoiceLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLine
        fields = [
            "id", "invoice", "idempotency_key",
            "source_module", "source_order_line_reference",
            "source_product_reference", "source_pricing_snapshot_reference",
            "source_fulfillment_evidence_reference", "source_order_reference", "source_suborder_reference",
            "buyer_order_number", "sku", "upc", "delivered_date",
            "unit_price_snapshot", "quantity", "line_total", "currency",
            "line_description", "created_at",
        ]
        read_only_fields = ["id", "created_at"]  # immutable after creation


class InvoiceAdjustmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceAdjustment
        fields = [
            "id", "invoice", "original_line",
            "adjustment_kind", "amount", "currency",
            "reason", "evidence_reference", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class ReconciliationUploadJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorReconciliationUploadJob
        fields = [
            "id", "invoice", "vendor_company_reference", "status",
            "file_reference", "row_count", "matched_count", "unmatched_count",
            "uploaded_at", "completed_at", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class InvoiceExceptionRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceExceptionRecord
        fields = [
            "id", "run", "invoice", "exception_kind", "description",
            "source_reference", "is_blocking", "resolved", "resolved_at",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class InvoiceReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceReport
        fields = [
            "id", "run", "report_type", "generated_at",
            "file_reference", "company_scope_reference",
        ]
        read_only_fields = ["id", "generated_at"]


class ReconciliationMatchResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorReconciliationMatchResult
        fields = [
            "id", "upload_job", "invoice_line", "match_result_status",
            "cixci_line_total", "vendor_reported_total", "vendor_line_reference",
            "variance_amount", "resolution_note", "resolved_at", "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs):
        job = attrs.get("upload_job") or getattr(self.instance, "upload_job", None)
        line = attrs.get("invoice_line") if "invoice_line" in attrs else getattr(self.instance, "invoice_line", None)
        request = self.context.get("request")
        if job is not None and not _is_cixci_admin(getattr(request, "user", None)):
            # A company writes only into its own reconciliation job.
            if _user_company_id(getattr(request, "user", None)) != job.vendor_company_reference:
                raise serializers.ValidationError({"upload_job": "Reconciliation job not found."})
        if job is not None and line is not None and line.invoice_id != job.invoice_id:
            raise serializers.ValidationError({"invoice_line": "This line does not belong to the invoice being reconciled."})
        return super().validate(attrs)


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _is_cixci_admin(user) -> bool:
    return bool(user is not None and (getattr(user, "is_cixci_admin", False) or (
        getattr(user, "company", None) and user.company.company_type == "cixci_internal"
    )))


def _user_company_id(user):
    entity = getattr(user, "entity", None)
    return getattr(entity, "company_id", None)


def _audit_invoice(request, invoice, event_code, description):
    """Logs & Audit record for an invoice action (who, what, which tenant)."""
    from apps.audit.models import AuditRecord
    AuditRecord.objects.create(
        event_code=event_code,
        event_description=description,
        status="success",
        actor_reference=request.user.id,
        company_scope_reference=invoice.company_scope_reference,
        source_module="invoicing",
        source_record_type="Invoice",
        source_record_id=invoice.id,
    )



def _validate_status_transition(current: str, new: str, transitions: dict) -> str | None:
    """Return error message if transition is invalid, else None."""
    allowed = transitions.get(current, set())
    if new not in allowed:
        return f"Invalid status transition: '{current}' → '{new}'. Allowed: {sorted(allowed) if allowed else 'none (terminal state)'}."
    return None


# ─── ViewSets ─────────────────────────────────────────────────────────────────

class InvoiceRunViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    queryset = InvoiceRun.objects.all()
    serializer_class = InvoiceRunSerializer
    action_capability_map = {
        "list": "invoicing.run.list",
        "retrieve": "invoicing.run.read",
        "create": "invoicing.run.create",
        "update": "invoicing.run.manage",
        "partial_update": "invoicing.run.manage",
        "destroy": "invoicing.run.manage",
        "exceptions": "invoicing.run.read",
        "reports": "invoicing.run.read",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status", "company_scope_reference"]

    def get_queryset(self):
        user = self.request.user
        qs = InvoiceRun.objects.all()
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if is_admin:
            return qs
        if hasattr(user, "entity") and user.entity and user.entity.company:
            return qs.filter(company_scope_reference=user.entity.company.id)
        return qs.none()

    def perform_update(self, serializer):
        """Enforce state machine transitions for InvoiceRun status changes."""
        instance = self.get_object()
        new_status = serializer.validated_data.get("status")
        if new_status and new_status != instance.status:
            error = _validate_status_transition(instance.status, new_status, INVOICE_RUN_TRANSITIONS)
            if error:
                from rest_framework.exceptions import ValidationError
                raise ValidationError({"status": error})
        serializer.save()

    @action(detail=True, methods=["get"])
    def exceptions(self, request, pk=None):
        """Exception records for this invoice run."""
        run = self.get_object()
        qs = run.exceptions.all().order_by("-created_at")
        resolved = request.query_params.get("resolved")
        if resolved is not None:
            qs = qs.filter(resolved=resolved.lower() == "true")
        return Response(InvoiceExceptionRecordSerializer(qs, many=True).data)

    @action(detail=True, methods=["get"])
    def reports(self, request, pk=None):
        """Reports generated for this invoice run."""
        run = self.get_object()
        return Response(InvoiceReportSerializer(run.reports.all(), many=True).data)


class InvoiceViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    queryset = Invoice.objects.select_related("run", "period")
    action_capability_map = {
        "list": "invoicing.invoice.list",
        "retrieve": "invoicing.invoice.read",
        "create": "invoicing.invoice.create",
        "create_manual": "invoicing.invoice.create",
        "update": "invoicing.invoice.update",
        "partial_update": "invoicing.invoice.update",
        "destroy": "invoicing.invoice.manage",
        "lines": "invoicing.invoice.read",
        "adjustments": "invoicing.invoice.read",
        "reconciliation": "invoicing.reconciliation.read",
        "issue": "invoicing.invoice.issue",
        "export_csv": "invoicing.invoice.read",
        "generate_month": "invoicing.invoice.create",
    }
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = [
        "invoice_type", "status", "counterparty_reference",
        "company_scope_reference",
    ]
    ordering = ["-created_at"]

    def get_queryset(self):
        user = self.request.user
        qs = Invoice.objects.select_related("run", "period")
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if is_admin:
            return qs
        if hasattr(user, "entity") and user.entity and user.entity.company:
            company = user.entity.company
            cid = company.id
            # Rule (Invoice module): a vendor must NOT see buyer invoices. Buyers
            # must see only their own invoices. Only the buyer's own scope may
            # surface buyer_invoice records.
            vendor_types = [
                "vendor_statement",
                "vendor_payable_package",
                "commission_report",
                "adjustment_report",
            ]
            # A counterparty sees a document once CIXCI has issued it, not while it is prepared.
            qs = qs.exclude(status__in=NOT_ISSUED_STATUSES)
            if company.company_type == "vendor":
                return qs.filter(
                    Q(counterparty_reference=cid)
                    | Q(company_scope_reference=cid)
                ).filter(invoice_type__in=vendor_types).distinct()
            # Buyer (or manufacturer): strictly their own invoices.
            return qs.filter(
                Q(company_scope_reference=cid) | Q(counterparty_reference=cid)
            ).distinct()
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied("Invoice access requires a company-scoped identity.")

    def get_serializer_class(self):
        return InvoiceDetailSerializer if self.action == "retrieve" else InvoiceListSerializer

    def perform_update(self, serializer):
        """Enforce state machine transitions for Invoice status changes.

        Only a draft can be edited. After that the invoice is financial evidence:
        the status may move through the state machine, nothing else changes
        (corrections are adjustments).
        """
        from rest_framework.exceptions import ValidationError
        instance = self.get_object()
        if instance.status != InvoiceStatus.DRAFT:
            changed = sorted(
                field for field, value in serializer.validated_data.items()
                if field != "status" and getattr(instance, field) != value
            )
            if changed:
                raise ValidationError({
                    field: "This invoice is no longer a draft and cannot be edited. Create an adjustment instead."
                    for field in changed
                })
        new_status = serializer.validated_data.get("status")
        if new_status and new_status != instance.status:
            error = _validate_status_transition(instance.status, new_status, INVOICE_TRANSITIONS)
            if error:
                raise ValidationError({"status": error})
            from .evidence import payment_blocked
            blocked = payment_blocked(instance, new_status)
            if blocked:
                raise ValidationError({"status": blocked})
            if new_status == InvoiceStatus.ISSUED:
                # Issuing has its own capability and timestamp; see the issue action.
                raise ValidationError({"status": "Use the issue action to issue an invoice."})
        old_status = instance.status
        invoice = serializer.save()
        _audit_invoice(
            self.request, invoice, "invoicing.invoice.updated",
            f"Invoice {invoice.id} updated; fields: {', '.join(sorted(serializer.validated_data)) or 'none'}; "
            f"status {old_status} -> {invoice.status}.",
        )

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError
        if instance.status != InvoiceStatus.DRAFT:
            raise ValidationError({"detail": "Only a draft invoice can be deleted. Void it instead."})
        with transaction.atomic():
            _audit_invoice(self.request, instance, "invoicing.invoice.deleted", f"Draft invoice {instance.id} deleted.")
            instance.delete()

    @action(detail=True, methods=["get"])
    def lines(self, request, pk=None):
        """Invoice lines — immutable after creation."""
        invoice = self.get_object()
        return Response(InvoiceLineSerializer(invoice.lines.all(), many=True).data)

    @action(detail=True, methods=["get"], url_path="export-csv")
    def export_csv(self, request, pk=None):
        """The document as a CSV file: its lines, its adjustments and its totals.

        The same scope as reading the document (a buyer or vendor gets only its own,
        once issued). The column headers are the developer's proposal until the client
        approves a final layout.
        """
        import csv
        from django.http import HttpResponse
        invoice = self.get_object()
        name = f"{invoice.invoice_type}_{invoice.invoice_number or 'draft-' + str(invoice.id)[:8]}.csv"
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        writer = csv.writer(response)
        writer.writerow([
            "Invoice Number", "Document Type", "Status", "Company", "Period Start", "Period End", "Issued At", "Entry",
            "Buyer Order Number", "SKU", "UPC", "Description", "Delivered Date", "Quantity", "Unit Price", "Amount", "Currency"])
        head = [invoice.invoice_number or "", invoice.get_invoice_type_display(), invoice.get_status_display(),
                InvoiceListSerializer().get_counterparty_name(invoice), invoice.period.period_start.isoformat(),
                invoice.period.period_end.isoformat(), invoice.issued_at.isoformat() if invoice.issued_at else ""]

        def amount(value):
            return str(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

        for line in invoice.lines.all().order_by("delivered_date", "buyer_order_number", "sku", "created_at"):
            writer.writerow(head + ["Line", line.buyer_order_number, line.sku, line.upc, line.line_description,
                                    line.delivered_date.isoformat() if line.delivered_date else "", line.quantity,
                                    str(line.unit_price_snapshot), amount(line.line_total), line.currency])
        for item in invoice.adjustments.select_related("original_line").order_by("created_at"):
            source = item.original_line
            writer.writerow(head + [f"Adjustment ({item.adjustment_kind.replace('_', ' ')})",
                                    source.buyer_order_number if source else "", source.sku if source else "",
                                    source.upc if source else "", item.reason, "", "", "", amount(item.amount), item.currency])
        for label, value in (("Subtotal", invoice.subtotal), ("Commission", -invoice.commission_total),
                             ("Adjustments", invoice.adjustment_total), ("Total", invoice.grand_total)):
            writer.writerow(head + [label, "", "", "", "", "", "", "", amount(value), invoice.currency])
        _audit_invoice(request, invoice, "invoicing.invoice.exported", f"Invoice {invoice.id} exported as CSV ({name}).")
        return response

    @action(detail=False, methods=["post"], url_path="generate-month")
    def generate_month(self, request):
        """Draft documents for every active buyer and vendor for one calendar month. CIXCI admin only.

        Payload: { "month": "YYYY-MM" }; without it, the month before the current one in
        US Eastern time. Nothing is issued: each draft is reviewed and issued by an admin.
        """
        result = check_access(request.user, "invoicing.invoice.create")
        if not result.granted:
            return Response({"error": result.reason}, status=403)
        if not _is_cixci_admin(request.user):
            return Response({"error": "Only CIXCI admins can generate invoices."}, status=403)
        from datetime import date, timedelta
        from . import generation
        month = str(request.data.get("month") or "").strip()
        if month:
            try:
                year, number = month.split("-")
                period_start = date(int(year), int(number), 1)
            except (ValueError, TypeError):
                return Response({"errors": {"month": "Use YYYY-MM."}}, status=400)
            period_end = (period_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
            if period_end >= generation.previous_month()[1] + timedelta(days=1):
                return Response({"errors": {"month": "Choose a month that has ended (US Eastern time)."}}, status=400)
        else:
            period_start, period_end = generation.previous_month()
        results = generation.generate_month(period_start, period_end, actor_id=request.user.id)
        created = [row for row in results if row["outcome"] == "created"]
        # One audit record per draft, in the scope of the company it belongs to.
        for invoice in Invoice.objects.filter(pk__in=[row["invoice_id"] for row in created]):
            _audit_invoice(
                request, invoice, "invoicing.invoice.generated",
                f"{invoice.invoice_type} {invoice.id} generated by the monthly run, {period_start.isoformat()} to "
                f"{period_end.isoformat()}: {invoice.lines.count()} lines, {invoice.adjustments.count()} return adjustments, "
                f"total {invoice.grand_total} {invoice.currency}.")
        return Response({"period_start": period_start.isoformat(), "period_end": period_end.isoformat(),
                         "created": len(created), "results": results})

    @action(detail=True, methods=["get", "post"])
    def adjustments(self, request, pk=None):
        """Adjustments applied to this invoice. POST to create a new adjustment."""
        invoice = self.get_object()
        if request.method == "GET":
            return Response(InvoiceAdjustmentSerializer(invoice.adjustments.all(), many=True).data)
        # POST: create adjustment
        result = check_access(request.user, "invoicing.invoice.update")
        if not result.granted:
            return Response({"error": result.reason}, status=403)
        data = request.data.copy()
        data["invoice"] = invoice.id
        sz = InvoiceAdjustmentSerializer(data=data)
        sz.is_valid(raise_exception=True)
        sz.save()
        return Response(sz.data, status=201)

    @action(detail=True, methods=["get", "post"])
    def reconciliation(self, request, pk=None):
        """
        Vendor reconciliation upload jobs for this invoice.
        Core rule: vendor file is comparison evidence — NOT source truth.
        """
        invoice = self.get_object()
        if request.method == "GET":
            jobs = invoice.reconciliation_jobs.all().order_by("-created_at")
            return Response(ReconciliationUploadJobSerializer(jobs, many=True).data)
        # POST: create a new reconciliation upload job
        result = check_access(request.user, "invoicing.reconciliation.upload")
        if not result.granted:
            return Response({"error": result.reason}, status=403)

        if invoice.invoice_type not in VENDOR_DOCUMENT_TYPES:
            return Response({"error": "Reconciliation applies to vendor statements and payable packages."}, status=400)
        # The job belongs to the vendor the document is for, whoever starts it (the
        # vendor itself or a CIXCI admin), so that vendor can read its results.
        job = VendorReconciliationUploadJob.objects.create(
            invoice=invoice,
            vendor_company_reference=invoice.counterparty_reference,
            uploaded_by=request.user.id,
        )
        return Response(ReconciliationUploadJobSerializer(job).data, status=201)

    @action(detail=True, methods=["post"])
    def issue(self, request, pk=None):
        """Mark an invoice as issued (state machine enforced)."""
        result = check_access(request.user, "invoicing.invoice.issue")
        if not result.granted:
            return Response({"error": result.reason}, status=403)
        from . import numbering
        invoice, error = numbering.issue(
            self.get_object().pk,
            lambda current: _validate_status_transition(current.status, "issued", INVOICE_TRANSITIONS))
        if error:
            return Response({"error": error}, status=400)
        _audit_invoice(request, invoice, "invoicing.invoice.issued",
                       f"Invoice {invoice.id} issued as number {invoice.invoice_number}.")
        return Response(InvoiceDetailSerializer(invoice).data)

    @action(detail=True, methods=["post"], url_path="transition")
    def transition(self, request, pk=None):
        """Generic status transition endpoint with state machine validation."""
        result = check_access(request.user, "invoicing.invoice.update")
        if not result.granted:
            return Response({"error": result.reason}, status=403)
        new_status = request.data.get("status")
        if not new_status:
            return Response({"error": "Missing 'status' field."}, status=400)
        invoice = self.get_object()
        error = _validate_status_transition(invoice.status, new_status, INVOICE_TRANSITIONS)
        if error:
            return Response({"error": error}, status=400)
        # An open difference with the vendor's invoices is resolved by a CIXCI admin before the
        # statement moves toward payment (CIXCI admin, 2026-12-10).
        from .evidence import payment_blocked
        blocked = payment_blocked(invoice, new_status)
        if blocked:
            return Response({"error": blocked}, status=400)
        old_status = invoice.status
        if new_status == InvoiceStatus.ISSUED:
            # Same rule as the issue action: its own capability, the issue time and the number.
            result = check_access(request.user, "invoicing.invoice.issue")
            if not result.granted:
                return Response({"error": result.reason}, status=403)
            from . import numbering
            invoice, error = numbering.issue(
                invoice.pk, lambda current: _validate_status_transition(current.status, "issued", INVOICE_TRANSITIONS))
            if error:
                return Response({"error": error}, status=400)
        else:
            invoice.status = new_status
            invoice.save(update_fields=["status", "updated_at"])
        _audit_invoice(
            request, invoice, "invoicing.invoice.status_changed",
            f"Invoice {invoice.id} status {old_status} -> {new_status}.",
        )
        return Response(InvoiceDetailSerializer(invoice).data)

    @action(detail=False, methods=["post"], url_path="create-manual")
    def create_manual(self, request):
        """
        Create a complete invoice with lines in a single request.
        Handles Run + Period + Invoice + Lines atomically.

        Expected payload:
        {
            "invoice_type": "buyer_invoice",
            "counterparty_role": "buyer",
            "counterparty_reference": "<uuid>",
            "period_start": "2024-01-01",
            "period_end": "2024-01-31",
            "currency": "USD",
            "run_label": "Manual — Oct 2024",
            "lines": [
                { "description": "Case for iPhone 15", "quantity": 100, "unit_price": "12.50" },
                ...
            ]
        }
        """
        result = check_access(request.user, "invoicing.invoice.create")
        if not result.granted:
            return Response({"error": result.reason}, status=403)

        data = request.data
        # ── Validate required fields ──
        errors = {}
        for field in ("invoice_type", "counterparty_role", "counterparty_reference",
                       "period_start", "period_end"):
            if not data.get(field):
                errors[field] = "This field is required."
        lines = data.get("lines", [])
        if not lines:
            errors["lines"] = "At least one line item is required."
        for i, line in enumerate(lines):
            if not line.get("description"):
                errors[f"lines[{i}].description"] = "Description is required."
            try:
                qty = int(line.get("quantity", 0))
                if qty <= 0:
                    errors[f"lines[{i}].quantity"] = "Quantity must be positive."
            except (ValueError, TypeError):
                errors[f"lines[{i}].quantity"] = "Invalid quantity."
            try:
                price = Decimal(str(line.get("unit_price", 0)))
                if price < 0:
                    errors[f"lines[{i}].unit_price"] = "Unit price cannot be negative."
            except (InvalidOperation, TypeError):
                errors[f"lines[{i}].unit_price"] = "Invalid unit price."
        if errors:
            return Response({"errors": errors}, status=400)

        currency = data.get("currency", "USD")
        user_id = request.user.id
        company_id = None
        if hasattr(request.user, "entity") and request.user.entity and request.user.entity.company:
            company_id = request.user.entity.company.id
        elif hasattr(request.user, "company") and request.user.company:
            company_id = request.user.company.id
        if not company_id:
            company_id = data.get("counterparty_reference")

        try:
            with transaction.atomic():
                # 1) InvoiceRun
                run = InvoiceRun.objects.create(
                    status="draft",
                    company_scope_reference=company_id,
                    run_label=data.get("run_label", f"Manual — {data['period_start']} to {data['period_end']}"),
                    idempotency_key=f"manual-{uuid.uuid4()}",
                    created_by=user_id,
                )
                # 2) InvoicePeriod
                period = InvoicePeriod.objects.create(
                    run=run,
                    company_scope_reference=company_id,
                    period_start=data["period_start"],
                    period_end=data["period_end"],
                    channel=data.get("channel", ""),
                )
                # 3) Compute totals from lines
                subtotal = Decimal("0")
                line_objects = []
                for line in lines:
                    qty = int(line["quantity"])
                    price = Decimal(str(line["unit_price"]))
                    # Invoice amounts are in cents (client decision 2026-12-09).
                    total = (price * qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    subtotal += total
                    line_objects.append({
                        "description": line["description"],
                        "quantity": qty,
                        "unit_price": price,
                        "line_total": total,
                    })

                # 4) Invoice
                invoice = Invoice.objects.create(
                    run=run,
                    period=period,
                    company_scope_reference=company_id,
                    invoice_type=data["invoice_type"],
                    status="draft",
                    counterparty_role=data["counterparty_role"],
                    counterparty_reference=data["counterparty_reference"],
                    subtotal=subtotal,
                    commission_total=Decimal("0"),
                    adjustment_total=Decimal("0"),
                    grand_total=subtotal,
                    currency=currency,
                )
                # 5) InvoiceLines
                for i, lo in enumerate(line_objects):
                    InvoiceLine.objects.create(
                        invoice=invoice,
                        idempotency_key=f"{period.id}-{invoice.counterparty_reference}-manual-{i}",
                        source_module="manual",
                        source_order_line_reference=uuid.uuid4(),
                        source_pricing_snapshot_reference=uuid.uuid4(),
                        unit_price_snapshot=lo["unit_price"],
                        quantity=lo["quantity"],
                        line_total=lo["line_total"],
                        currency=currency,
                        line_description=lo["description"],
                    )
                # Mark run as complete
                run.status = "complete"
                run.save(update_fields=["status"])

            return Response(InvoiceDetailSerializer(invoice).data, status=201)
        except Exception as exc:
            logger.exception("Manual invoice creation failed: %s", exc)
            return Response({"error": str(exc)}, status=400)

    @staticmethod
    def _order_document_request(data, counterparty_key):
        """Validated (side, counterparty id, period start, period end) or an error Response."""
        from datetime import date
        from . import generation

        errors = {}
        for field in ("invoice_type", counterparty_key, "period_start", "period_end"):
            if not data.get(field):
                errors[field] = "This field is required."
        if errors:
            return None, Response({"errors": errors}, status=400)
        side = {"buyer_invoice": generation.BUYER, "vendor_statement": generation.VENDOR}.get(str(data["invoice_type"]))
        if side is None:
            return None, Response({"errors": {"invoice_type":
                "Only a Buyer Invoice or a Vendor Statement can be generated from delivered orders."}}, status=400)
        try:
            counterparty = uuid.UUID(str(data[counterparty_key]))
        except ValueError:
            return None, Response({"errors": {counterparty_key: "Invalid company id."}}, status=400)
        try:
            period_start = date.fromisoformat(str(data["period_start"]))
            period_end = date.fromisoformat(str(data["period_end"]))
        except ValueError:
            return None, Response({"errors": {"period": "Invalid date format. Use YYYY-MM-DD."}}, status=400)
        if period_end < period_start:
            return None, Response({"errors": {"period": "Period end must be on or after period start."}}, status=400)
        return (side, counterparty, period_start, period_end), None

    @action(detail=False, methods=["post"], url_path="create-from-orders")
    def create_from_orders(self, request):
        """
        Generate a draft Buyer Invoice or Vendor Statement from delivered order lines.
        CIXCI Admin only.
        Payload: { invoice_type, counterparty_reference, period_start, period_end, currency }

        A line is billed when its shipment was delivered inside the period and it is not
        already on a live document of the same type, so running a period again never
        bills a line twice. One invoice line per order line, at the order's own price
        snapshot (Buyer Wholesale for the buyer, Vendor Wholesale for the vendor).
        """
        result = check_access(request.user, "invoicing.invoice.create")
        if not result.granted:
            return Response({"error": result.reason}, status=403)
        if not _is_cixci_admin(request.user):
            return Response({"error": "Only CIXCI admins can generate invoices."}, status=403)

        from . import generation
        parsed, error = self._order_document_request(request.data, "counterparty_reference")
        if error is not None:
            return error
        side, counterparty, period_start, period_end = parsed
        try:
            invoice, exceptions = generation.generate(
                side, counterparty, period_start, period_end, actor_id=request.user.id,
                currency=request.data.get("currency") or None, run_label=request.data.get("run_label") or "")
        except generation.GenerationError as exc:
            return Response({"error": exc.detail, "exceptions": exc.exceptions}, status=400)
        except Exception as exc:
            logger.exception("Auto invoice creation failed: %s", exc)
            return Response({"error": str(exc)}, status=400)

        _audit_invoice(
            request, invoice, "invoicing.invoice.generated",
            f"{invoice.invoice_type} {invoice.id} generated from delivered orders, "
            f"{period_start.isoformat()} to {period_end.isoformat()}: {invoice.lines.count()} lines, "
            f"{invoice.adjustments.count()} return adjustments, total {invoice.grand_total} {invoice.currency}.",
        )
        resp = InvoiceDetailSerializer(invoice).data
        resp["exceptions"] = exceptions
        return Response(resp, status=201)

    @action(detail=False, methods=["get"], url_path="preview-from-orders")
    def preview_from_orders(self, request):
        """
        Preview the delivered order lines create-from-orders would bill.
        GET params: buyer_id (or counterparty_reference), period_start, period_end,
        invoice_type (buyer_invoice by default, or vendor_statement).
        """
        result = check_access(request.user, "invoicing.invoice.create")
        if not result.granted:
            return Response({"error": result.reason}, status=403)
        if not _is_cixci_admin(request.user):
            return Response({"error": "Only CIXCI admins can generate invoices."}, status=403)

        from . import generation
        from apps.tenant.models import Company
        params = request.query_params
        data = {
            "invoice_type": params.get("invoice_type") or "buyer_invoice",
            "buyer_id": params.get("counterparty_reference") or params.get("buyer_id"),
            "period_start": params.get("period_start"), "period_end": params.get("period_end"),
        }
        parsed, error = self._order_document_request(data, "buyer_id")
        if error is not None:
            return error
        side, counterparty, period_start, period_end = parsed
        company = Company.objects.filter(id=counterparty).first()
        expected_type = "buyer" if side == generation.BUYER else "vendor"
        if company is None or company.company_type != expected_type:
            return Response({"errors": {"buyer_id": f"Choose a {expected_type} company."}}, status=400)

        summary = generation.preview(side, counterparty, period_start, period_end)
        return Response({
            "buyer": {"id": str(company.id), "name": company.name},
            "invoice_type": data["invoice_type"],
            "period_start": data["period_start"],
            "period_end": data["period_end"],
            **summary,
        })


class InvoiceExceptionRecordViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    """Exception records across all runs. Filterable by run, blocking status, resolution."""
    queryset = InvoiceExceptionRecord.objects.all().order_by("-created_at")
    serializer_class = InvoiceExceptionRecordSerializer
    action_capability_map = {
        "list": "invoicing.exception.list",
        "retrieve": "invoicing.exception.read",
        "create": "invoicing.exception.create",
        "update": "invoicing.exception.manage",
        "partial_update": "invoicing.exception.manage",
        "destroy": "invoicing.exception.manage",
        "resolve": "invoicing.exception.manage",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["run", "invoice", "is_blocking", "resolved", "exception_kind"]

    def get_queryset(self):
        user = self.request.user
        qs = InvoiceExceptionRecord.objects.all().order_by("-created_at")
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if is_admin:
            return qs
        if hasattr(user, "entity") and user.entity and user.entity.company:
            cid = user.entity.company.id
            return qs.filter(run__company_scope_reference=cid)
        return qs.none()

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        """Resolve an exception record."""
        from django.utils import timezone
        exc = self.get_object()
        if exc.resolved:
            return Response({"error": "Exception is already resolved."}, status=400)
        exc.resolved = True
        exc.resolved_at = timezone.now()
        exc.save(update_fields=["resolved", "resolved_at"])
        from apps.audit.models import AuditRecord
        AuditRecord.objects.create(
            event_code="invoicing.exception.resolved",
            event_description=f"Invoice exception {exc.id} ({exc.exception_kind}) marked resolved.",
            status="success", actor_reference=request.user.id, company_scope_reference=exc.run.company_scope_reference,
            source_module="invoicing", source_record_type="InvoiceExceptionRecord", source_record_id=exc.id)
        return Response(InvoiceExceptionRecordSerializer(exc).data)


class ReconciliationMatchResultViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    """Match results for reconciliation upload jobs."""
    queryset = VendorReconciliationMatchResult.objects.all().order_by("-created_at")
    serializer_class = ReconciliationMatchResultSerializer
    action_capability_map = {
        "list": "invoicing.reconciliation.read",
        "retrieve": "invoicing.reconciliation.read",
        "create": "invoicing.reconciliation.upload",
        "update": "invoicing.reconciliation.manage",
        "partial_update": "invoicing.reconciliation.manage",
        "destroy": "invoicing.reconciliation.manage",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["upload_job", "match_result_status"]

    def get_queryset(self):
        user = self.request.user
        qs = VendorReconciliationMatchResult.objects.all().order_by("-created_at")
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if is_admin:
            return qs
        if hasattr(user, "entity") and user.entity and user.entity.company:
            cid = user.entity.company.id
            return qs.filter(upload_job__vendor_company_reference=cid)
        return qs.none()


# ─── URLs ─────────────────────────────────────────────────────────────────────

router = DefaultRouter()
router.register("runs", InvoiceRunViewSet, basename="invoice-run")
router.register("invoices", InvoiceViewSet, basename="invoice")
router.register("exceptions", InvoiceExceptionRecordViewSet, basename="invoice-exception")
router.register("match-results", ReconciliationMatchResultViewSet, basename="reconciliation-match-result")
from .vendor_evidence_api import ReconciliationExceptionViewSet  # noqa: E402
router.register("reconciliation-exceptions", ReconciliationExceptionViewSet, basename="reconciliation-exception")

urlpatterns = [path("", include(router.urls))]
