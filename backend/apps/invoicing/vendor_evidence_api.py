"""Vendor Financial API, evidence part (format approved by the CIXCI admin, 2026-12-10).

Under /api/v1/vendor-finance/:
  POST reconciliation-submissions/            the vendor's invoices, as JSON
  POST reconciliation-submissions/csv/        the same as a CSV file (manual vendors)
  GET  reconciliation-submissions/            own batches
  GET  reconciliation-submissions/{id}/       status, counts and check errors of one batch
  POST credit-memos/                          one credit memo, as JSON
  POST credit-memos/csv/                      credit memos as a CSV file
  GET  reconciliations/{id}/                  summary of the comparison of batch {id}
  GET  reconciliations/{id}/exceptions/       each difference
Under /api/v1/invoicing/ (CIXCI admin):
  GET  reconciliation-exceptions/             differences, by statement, vendor or status
  POST reconciliation-exceptions/{id}/resolve/

A vendor reaches only its own batches; another vendor's id answers "not found". No answer
carries a buyer price or a commission: CIXCI's side is always the Vendor Wholesale price.
"""
import uuid

from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.tenant.mixins import CheckAccessMixin

from . import evidence
from .models import VendorEvidenceSubmission, VendorReconciliationException

READ = "invoicing.reconciliation.read"
SUBMIT = "invoicing.reconciliation.upload"


def require_key_permission(request, permission):
    """A company API key carries its own finance permissions; a signed-in user is not limited here."""
    from apps.integration.models import CompanyAPIKey
    key = getattr(request, "auth", None)
    if isinstance(key, CompanyAPIKey) and permission not in (key.finance_permissions or []):
        raise PermissionDenied(f"This API key does not have the {permission} permission.")


def vendor_company(user):
    company = getattr(getattr(user, "entity", None), "company", None)
    return company if company is not None and company.company_type == "vendor" else None


def submission_data(submission):
    data = {
        "id": str(submission.pk), "kind": submission.kind, "source": submission.source,
        "submission_reference": submission.submission_reference, "status": submission.status,
        "statement_id": str(submission.statement_id) if submission.statement_id else None,
        "data_through": submission.data_through.isoformat() if submission.data_through else None,
        "document_count": submission.document_count, "line_count": submission.line_count,
        "received_at": submission.created_at.isoformat(),
        "completed_at": submission.completed_at.isoformat() if submission.completed_at else None,
        "errors": submission.errors if submission.status == VendorEvidenceSubmission.VALIDATION_FAILED else [],
    }
    if submission.status == VendorEvidenceSubmission.COMPLETE:
        data["reconciliation_id"] = str(submission.pk)
    return data


def exception_data(item):
    line = item.evidence_line
    return {
        "id": str(item.pk), "kind": item.kind, "status": item.status, "resolution": item.resolution,
        "submission_id": str(item.submission_id), "statement_id": str(item.statement_id) if item.statement_id else None,
        "statement_number": item.statement.invoice_number if item.statement_id else None,
        "document_number": line.document.number if line else "", "line_id": line.line_id if line else "",
        "order_reference": item.order_reference or (item.statement_line.buyer_order_number if item.statement_line_id else ""),
        "sku": item.sku, "vendor_value": item.vendor_value, "cixci_value": item.cixci_value, "detail": item.detail,
        "resolution_note": item.resolution_note, "created_at": item.created_at.isoformat(),
        "resolved_at": item.resolved_at.isoformat() if item.resolved_at else None,
    }


def _exceptions(queryset):
    return queryset.select_related("statement", "statement_line", "evidence_line__document").order_by("created_at", "pk")


class _VendorScoped(CheckAccessMixin):
    def submissions(self):
        user = self.request.user
        rows = VendorEvidenceSubmission.objects.order_by("-created_at")
        if getattr(user, "is_cixci_admin", False):
            return rows
        company = vendor_company(user)
        if company is None:
            raise PermissionDenied("Vendor evidence is available to vendor companies only.")
        return rows.filter(vendor_company_reference=company.id)


class CreditMemoViewSet(_VendorScoped, viewsets.GenericViewSet):
    """Receives credit memos. Their status is read under reconciliation-submissions/{id}/."""
    kind = VendorEvidenceSubmission.CREDIT_MEMOS
    action_capability_map = {"create": SUBMIT, "csv": SUBMIT}

    def get_queryset(self):
        return self.submissions()

    def _receive(self, request, payload, source):
        require_key_permission(request, "finance:submit")
        company = vendor_company(request.user)
        if company is None:
            raise PermissionDenied("Only a vendor company sends its own invoices and credit memos.")
        try:
            submission, created = evidence.receive(company.id, self.kind, payload, source=source, user_id=request.user.id)
        except evidence.Rejected as refused:
            detail = refused.detail if isinstance(refused.detail, dict) else {"detail": refused.detail}
            return Response(detail, status=refused.status)
        if created:
            from apps.audit.models import AuditRecord
            AuditRecord.objects.create(
                event_code="invoicing.vendor_evidence.received",
                event_description=f"Vendor evidence batch {submission.submission_reference} ({submission.kind}, {source}) received.",
                status="success", actor_reference=request.user.id, company_scope_reference=company.id,
                source_module="invoicing", source_record_type="VendorEvidenceSubmission", source_record_id=submission.pk)
            answer = submission_data(submission)  # "received": the check runs after this answer is built
            evidence.enqueue(submission.pk)
            return Response(answer, status=202)
        return Response(submission_data(submission), status=200)

    def create(self, request):
        return self._receive(request, request.data, "api")

    @action(detail=False, methods=["post"])
    def csv(self, request):
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"file": "Attach the CSV file as \"file\"."}, status=400)
        try:
            payload = evidence.csv_payload(self.kind, upload.read(), upload.name, request.data.get("statement_id") or "")
        except evidence.Rejected as refused:
            return Response({"detail": refused.detail}, status=refused.status)
        return self._receive(request, payload, "csv")


class EvidenceSubmissionViewSet(CreditMemoViewSet):
    kind = VendorEvidenceSubmission.INVOICES
    action_capability_map = {"list": READ, "retrieve": READ, "create": SUBMIT, "csv": SUBMIT}

    def list(self, request):
        require_key_permission(request, "finance:read")
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response([submission_data(row) for row in page])

    def retrieve(self, request, pk=None):
        require_key_permission(request, "finance:read")
        return Response(submission_data(self.get_object()))


class ReconciliationViewSet(_VendorScoped, viewsets.GenericViewSet):
    """The comparison of one batch; its id is the batch id."""
    action_capability_map = {"retrieve": READ, "exceptions": READ}

    def get_queryset(self):
        return self.submissions().filter(status=VendorEvidenceSubmission.COMPLETE)

    def retrieve(self, request, pk=None):
        require_key_permission(request, "finance:read")
        submission = self.get_object()
        return Response({"id": str(submission.pk), "submission_reference": submission.submission_reference,
                         "kind": submission.kind, "statement_id": str(submission.statement_id) if submission.statement_id else None,
                         "completed_at": submission.completed_at.isoformat() if submission.completed_at else None,
                         **evidence.summary(submission)})

    @action(detail=True, methods=["get"])
    def exceptions(self, request, pk=None):
        require_key_permission(request, "finance:read")
        rows = _exceptions(self.get_object().exceptions.all())
        page = self.paginate_queryset(rows)
        if page is not None:
            return self.get_paginated_response([exception_data(row) for row in page])
        return Response([exception_data(row) for row in rows])


class ReconciliationExceptionViewSet(CheckAccessMixin, viewsets.GenericViewSet):
    """CIXCI admin: every difference between vendor evidence and a statement, and its resolution."""
    action_capability_map = {"list": READ, "resolve": "invoicing.invoice.update"}

    def get_queryset(self):
        if not getattr(self.request.user, "is_cixci_admin", False):
            raise PermissionDenied("Only CIXCI admins review reconciliation differences.")
        rows = VendorReconciliationException.objects.all()
        params = self.request.query_params
        if params.get("status"):
            rows = rows.filter(status=params["status"])
        for name, field in (("statement", "statement_id"), ("vendor", "vendor_company_reference")):
            if params.get(name):
                try:
                    rows = rows.filter(**{field: uuid.UUID(params[name])})
                except ValueError:
                    return VendorReconciliationException.objects.none()
        return _exceptions(rows)

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        from config.cache_service import company_cache
        rows = []
        for item in page:
            row = exception_data(item)
            row["vendor_company"] = str(item.vendor_company_reference)
            row["vendor_name"] = company_cache.get_name(item.vendor_company_reference) or ""
            rows.append(row)
        return self.get_paginated_response(rows)

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        item = self.get_object()
        note = str(request.data.get("note") or "").strip()
        if not note:
            return Response({"note": "Say how the difference was resolved."}, status=400)
        if item.status != VendorReconciliationException.OPEN:
            return Response({"detail": "This difference is already resolved."}, status=400)
        item.status = VendorReconciliationException.RESOLVED
        item.resolution = "admin"
        item.resolution_note = note
        item.resolved_by = request.user.id
        item.resolved_at = timezone.now()
        item.save(update_fields=["status", "resolution", "resolution_note", "resolved_by", "resolved_at"])
        from apps.audit.models import AuditRecord
        AuditRecord.objects.create(
            event_code="invoicing.reconciliation_exception.resolved",
            event_description=f"Reconciliation difference {item.pk} ({item.kind}) resolved: {note}"[:1000],
            status="success", actor_reference=request.user.id, company_scope_reference=item.vendor_company_reference,
            source_module="invoicing", source_record_type="VendorReconciliationException", source_record_id=item.pk)
        return Response(exception_data(item))
