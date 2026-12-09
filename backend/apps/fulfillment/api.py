"""Fulfillment & Returns — Serializers + ViewSets + URLs"""
from rest_framework import serializers, viewsets, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.tenant.mixins import CheckAccessMixin
from .models import (
    FulfillmentHandoff, VendorFulfillmentResponseSLAPolicy, SLAEvaluationRecord,
    LateFulfillmentImportException, MissingFulfillmentImportException,
    SLAOverrideExcuseEvidence, DeliveryDateEvidence, BuyerUpdateReadySignal,
    ReturnRequest, VendorReturnImportLog, ReturnStatus, VendorShippingImportLog,
)
import re

def upc_matches(db_upc, csv_upc):
    db_upc = (db_upc or "").strip()
    csv_upc = (csv_upc or "").strip()
    if not db_upc or not csv_upc:
        return False
    
    db_clean = re.sub(r'\D', '', db_upc).lstrip('0')
    if not db_clean:
        return False
        
    csv_clean_exact = re.sub(r'\D', '', csv_upc).lstrip('0')
    if db_clean == csv_clean_exact:
        return True
        
    if re.match(r'^\d+(\.\d+)?[eE][+-]?\d+$', csv_upc):
        try:
            parts = re.split(r'[eE]', csv_upc)
            significand = parts[0]
            exponent = int(parts[1])
            
            if '.' in significand:
                left, right = significand.split('.')
                significant_digits = left + right
            else:
                significant_digits = significand
                
            csv_clean = significant_digits.lstrip('0')
            if csv_clean and db_clean.startswith(csv_clean):
                return True
        except Exception:
            pass
            
    return False

# ─── Serializers ──────────────────────────────────────────────────────────────

class FulfillmentHandoffSerializer(serializers.ModelSerializer):
    buyer_order_number = serializers.SerializerMethodField()
    buyer_id = serializers.SerializerMethodField()
    vendor_order = serializers.SerializerMethodField()
    shipping_tracking_number = serializers.SerializerMethodField()
    order_status = serializers.SerializerMethodField()
    tracking = serializers.SerializerMethodField()

    def get_tracking(self, obj):
        from .tracking import tracking_summary
        return tracking_summary(obj)

    class Meta:
        model = FulfillmentHandoff
        fields = [
            "id", "routed_suborder_reference", "vendor_company_reference",
            "company_scope_reference", "status", "tracking_source", "tracking",
            "delivery_evidence_reference",
            # Required Shipping Info Data Specification fields
            "buyer_order_number", "buyer_id", "vendor_order", "shipping_carrier",
            "shipping_tracking_number", "order_status", "shipped_date", "delivered_date",
            # Retained legacy/internal field names
            "vendor_order_number", "tracking_number", "additional_tracking",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "additional_tracking"]

    def get_vendor_order(self, obj):
        """The order number assigned by the vendor or manufacturer."""
        if obj.vendor_order_number:
            return obj.vendor_order_number
        try:
            from apps.routing.models import RoutedSuborder
            sub = RoutedSuborder.objects.filter(id=obj.routed_suborder_reference).first()
            if sub and sub.routing_snapshot:
                if sub.routing_snapshot.get("vendor_order"):
                    return str(sub.routing_snapshot.get("vendor_order"))
                if sub.routing_snapshot.get("vendor_order_number"):
                    return str(sub.routing_snapshot.get("vendor_order_number"))
        except Exception:
            pass
        return ""

    def get_shipping_tracking_number(self, obj):
        """The tracking number provided by the shipping carrier."""
        return obj.tracking_number or ""

    def get_buyer_order_number(self, obj):
        """Resolve the buyer's native order number from the routing snapshot or linked order."""
        try:
            from apps.routing.models import RoutedSuborder
            sub = RoutedSuborder.objects.filter(id=obj.routed_suborder_reference).first()
            if sub and sub.routing_snapshot:
                if sub.routing_snapshot.get("buyer_order_number"):
                    return str(sub.routing_snapshot.get("buyer_order_number"))
                if sub.routing_snapshot.get("buyer_reference"):
                    return str(sub.routing_snapshot.get("buyer_reference"))
                if sub.routing_snapshot.get("po_number"):
                    return str(sub.routing_snapshot.get("po_number"))
            if sub and sub.order:
                if hasattr(sub.order, "buyer_order_number") and sub.order.buyer_order_number:
                    return str(sub.order.buyer_order_number)
                if hasattr(sub.order, "buyer_reference") and sub.order.buyer_reference:
                    return str(sub.order.buyer_reference)
                return str(sub.order_id)
        except Exception:
            pass
        return ""

    def get_buyer_id(self, obj):
        """Return the buyer identifier associated with the order."""
        if obj.company_scope_reference:
            return str(obj.company_scope_reference)
        try:
            from apps.routing.models import RoutedSuborder
            sub = RoutedSuborder.objects.filter(id=obj.routed_suborder_reference).first()
            if sub and sub.order and sub.order.company_scope_reference:
                return str(sub.order.company_scope_reference)
        except Exception:
            pass
        return ""

    def get_order_status(self, obj):
        """Map handoff status to buyer-facing order status (e.g. 'Shipped', 'Delivered')."""
        status_map = {
            "received": "Processing",
            "processing": "Processing",
            "shipped": "Shipped",
            "delivered": "Delivered",
            "exception": "Exception",
            "closed": "Closed",
            "tracking_missing": "Processing",
            "tracking_invalid": "Processing",
            "review_required": "Processing",
            "delivery_exception": "Exception",
        }
        return status_map.get(str(obj.status).lower(), str(obj.status).capitalize())

    def validate_status(self, value):
        valid_statuses = {"received", "shipment_pending", "delivered", "exception", "failed", "processing"}
        if value not in valid_statuses:
            raise serializers.ValidationError(f"'{value}' is not a valid status choice.")
        return value


class SLAPolicySerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorFulfillmentResponseSLAPolicy
        fields = [
            "id", "vendor_company_reference", "status",
            "response_window_hours", "partial_threshold_percent",
            "effective_from", "effective_to", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class SLAEvaluationRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = SLAEvaluationRecord
        fields = [
            "id", "handoff", "sla_policy",
            "delivery_evidence_reference", "expected_response_by",
            "fulfillment_import_received_timestamp",
            "outcome", "evaluated_at", "created_at",
        ]
        read_only_fields = ["id", "created_at"]  # immutable after creation


class LateFulfillmentExceptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = LateFulfillmentImportException
        fields = [
            "id", "sla_evaluation", "status",
            "actual_import_received_at", "delay_hours", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class MissingFulfillmentExceptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = MissingFulfillmentImportException
        fields = [
            "id", "sla_evaluation", "status",
            "late_arrival_reference", "closed_at", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class SLAOverrideEvidenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = SLAOverrideExcuseEvidence
        fields = [
            "id", "sla_evaluation", "exception_type", "exception_reference",
            "override_reason", "override_category",
            "actor_reference", "reversal_reference", "is_reversal", "created_at",
        ]
        read_only_fields = ["id", "created_at"]  # immutable


class DeliveryDateEvidenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryDateEvidence
        fields = [
            "id", "handoff", "shipment_line_reference",
            "vendor_reported_delivery_date", "validation_outcome",
            "triggers_delivered_state", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class BuyerUpdateSignalSerializer(serializers.ModelSerializer):
    class Meta:
        model = BuyerUpdateReadySignal
        fields = [
            "id", "order_reference", "buyer_reference",
            "update_kind", "status",
            "expected_vendor_count", "confirmed_vendor_count",
            "all_vendors_confirmed", "dispatched_at", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class ReturnRequestSerializer(serializers.ModelSerializer):
    ran = serializers.CharField(required=False, allow_blank=True)
    buyer_reference = serializers.UUIDField(required=False)
    version = serializers.SerializerMethodField()
    schema_version = serializers.SerializerMethodField()
    confirmation_id = serializers.SerializerMethodField()
    buyer_order_number = serializers.SerializerMethodField()

    class Meta:
        model = ReturnRequest
        fields = "__all__"

    def get_version(self, obj):
        return getattr(obj, "version", 1) or 1

    def get_schema_version(self, obj):
        return getattr(obj, "schema_version", "1.0") or "1.0"

    def get_confirmation_id(self, obj):
        return str(obj.id)

    def get_buyer_order_number(self, obj):
        """Resolve the buyer's native order number from the routed suborder snapshot or order."""
        try:
            from apps.routing.models import RoutedSuborder
            sub = RoutedSuborder.objects.filter(id=obj.suborder_reference).first()
            if sub and sub.routing_snapshot:
                return sub.routing_snapshot.get("buyer_order_number", "")
            if sub and sub.order:
                return str(sub.order_id)
        except Exception:
            pass
        return ""

    def _buyer_side(self):
        """Buyers never see or set the vendor's wholesale price (TASK-056)."""
        request = self.context.get("request")
        from apps.routing.buyer_view import hides_vendor_identity
        return request is None or hides_vendor_identity(request.user)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        if self._buyer_side():
            ret.pop("vendor_wholesale_price", None)
        return ret

    # What the vendor reports about a return. Buyers read it and never write it
    # (client decision 2026-12-09).
    VENDOR_OUTCOME_FIELDS = ("return_received_date", "return_refunded_amount", "rejected_reason")
    VENDOR_OUTCOME_STATUSES = ("return_received", "return_refunded", "return_rejected")

    def validate(self, attrs):
        buyer_side = self._buyer_side()
        if buyer_side:
            # The price comes from the order (perform_create), never from the buyer.
            attrs.pop("vendor_wholesale_price", None)
            errors = {}
            for field in self.VENDOR_OUTCOME_FIELDS:
                if field in attrs and attrs[field] != getattr(self.instance, field, None) and attrs[field] not in (None, ""):
                    errors[field] = "The vendor reports the outcome of a return; a buyer cannot enter it."
            if attrs.get("status") in self.VENDOR_OUTCOME_STATUSES and attrs["status"] != getattr(self.instance, "status", None):
                errors["status"] = "The vendor reports the outcome of a return; a buyer cannot set it."
            if errors:
                raise serializers.ValidationError(errors)
        if attrs.get("restocking_fee"):
            raise serializers.ValidationError({"restocking_fee": "CIXCI does not support restocking fees."})
        if self.instance is not None:
            if "ran" in attrs and attrs["ran"] != self.instance.ran:
                raise serializers.ValidationError({"ran": "Return Authorization Number (RAN) is immutable."})
            if "return_refunded_amount" in attrs:
                new_refund = attrs["return_refunded_amount"]
                if self.instance.return_refunded_amount is not None and new_refund != self.instance.return_refunded_amount:
                    raise serializers.ValidationError({"return_refunded_amount": "Refund amount is immutable once set."})
                if new_refund is not None:
                    allowed = self.instance.allowed_refund_amount
                    if allowed is not None and new_refund > allowed:
                        if buyer_side:
                            raise serializers.ValidationError({"return_refunded_amount": "Refund amount exceeds the maximum allowed for this return."})
                        raise serializers.ValidationError({"return_refunded_amount": f"Refund amount {new_refund} exceeds maximum allowed {allowed} (vendor wholesale × quantity)."})
                    elif allowed is None:
                        raise serializers.ValidationError({"return_refunded_amount": "Cannot apply refund without an approved allowed refund amount threshold."})
        return super().validate(attrs)


class VendorReturnImportLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorReturnImportLog
        fields = "__all__"


class VendorShippingImportLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorShippingImportLog
        fields = "__all__"


# ─── ViewSets ─────────────────────────────────────────────────────────────────

class FulfillmentHandoffViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    serializer_class = FulfillmentHandoffSerializer
    action_capability_map = {
        "list": "fulfillment.handoff.list",
        "retrieve": "fulfillment.handoff.read",
        "create": "fulfillment.handoff.create",
        "update": "fulfillment.handoff.update",
        "partial_update": "fulfillment.handoff.update",
        "destroy": "fulfillment.handoff.manage",
        "sla_evaluations": "fulfillment.sla.read",
        "delivery_dates": "fulfillment.handoff.read",
        "debug_order": "fulfillment.handoff.list",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company_reference", "status"]

    def get_throttles(self):
        """Apply strict throttling to CSV import operations."""
        if self.action in ['import_shipping', 'import_returns']:
            from config.throttling import CSVImportThrottle
            return [CSVImportThrottle()]
        return super().get_throttles()

    def get_queryset(self):
        user = self.request.user
        qs = FulfillmentHandoff.objects.select_related("tracker")
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if not is_admin:
            # A user outside a vendor or buyer company has no tenant, so no rows.
            company = user.entity.company if getattr(user, "entity", None) else None
            if company is not None and company.company_type == "vendor":
                qs = qs.filter(vendor_company_reference=company.id)
            elif company is not None and company.company_type == "buyer":
                qs = qs.filter(company_scope_reference=company.id)
            else:
                qs = qs.none()
        # Newest order first; lists are read without pagination, which had no order at all.
        from django.db.models import F, OuterRef, Subquery
        from apps.routing.models import RoutedSuborder
        placed = RoutedSuborder.objects.filter(pk=OuterRef("routed_suborder_reference")).values("order__placed_at")[:1]
        return qs.annotate(order_placed_at=Subquery(placed)).order_by(F("order_placed_at").desc(nulls_last=True), "-created_at")

    @action(detail=False, methods=["get"], url_path="debug-order")
    def debug_order(self, request):
        # Diagnostic read of any purchase order: CIXCI staff only.
        if not getattr(request.user, "is_cixci_admin", False):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Admin only.")
        from apps.procurement.models import PurchaseOrderLine
        from apps.catalog.models import Product
        
        order_id = request.query_params.get("order_id", "")
        from apps.routing.models import Order
        from apps.routing.acceptance import order_purchase_lines
        from django.core.exceptions import ValidationError as DjangoValidationError
        try:
            order = Order.objects.filter(pk=order_id).first()
        except (ValueError, DjangoValidationError):
            order = None
        po_lines = order_purchase_lines(order) if order else PurchaseOrderLine.objects.none()
        
        lines_data = []
        for line in po_lines:
            prod_info = None
            try:
                prod = Product.objects.get(id=line.product_reference)
                prod_info = {
                    "id": str(prod.id),
                    "name": prod.name,
                    "sku": prod.sku,
                    "upc": prod.upc,
                }
            except Product.DoesNotExist:
                prod_info = "Product Not Found"
                
            lines_data.append({
                "line_id": str(line.id),
                "product_reference": str(line.product_reference),
                "quantity": line.quantity,
                "product": prod_info,
            })
            
        return Response({
            "order_id": order_id,
            "lines": lines_data
        })

    @action(detail=True, methods=["get"])
    def sla_evaluations(self, request, pk=None):
        """SLA evaluation records for this handoff."""
        handoff = self.get_object()
        evals = handoff.sla_evaluations.select_related("sla_policy").all()
        return Response(SLAEvaluationRecordSerializer(evals, many=True).data)

    @action(detail=True, methods=["get"])
    def delivery_dates(self, request, pk=None):
        """Delivery date evidence for this handoff."""
        handoff = self.get_object()
        evidence = handoff.delivery_date_evidence.all()
        return Response(DeliveryDateEvidenceSerializer(evidence, many=True).data)

    @action(detail=False, methods=["post"], url_path="import-shipping")
    def import_shipping(self, request):
        """
        Import buyer shipping update CSV.

        Expected columns (from the standard exported orders CSV):
          Buyer, First Name, Last Name, Address 1, Address 2, City, State, Zip Code,
          Suborder, SKU, UPC, Quantity, Vendor Confirmation Number,
          Shipping Carrier, Shipping Tracking Number, Shipped Date, Delivered Date

        Updatable fields per row: Vendor Confirmation Number, Shipping Carrier,
        Shipping Tracking Number, Shipped Date, Delivered Date.
        Status is auto-transitioned: shipped_date → 'shipped', delivered_date → 'delivered'.
        """
        import csv
        import io
        from datetime import datetime
        from django.db import transaction
        from django.utils import timezone

        user = request.user
        file_obj = request.FILES.get("file") or request.data.get("file")
        if not file_obj:
            return Response({"errors": [{"row": "file", "errors": ["No CSV file provided"]}]}, status=400)

        try:
            csv_content = file_obj.read()
            if isinstance(csv_content, bytes):
                csv_content = csv_content.decode("utf-8-sig")
        except Exception as e:
            return Response({"errors": [{"row": "file", "errors": [f"Failed to read file: {e}"]}]}, status=400)

        if not csv_content.strip():
            return Response({"errors": [{"row": "file", "errors": ["Uploaded file is empty"]}]}, status=400)

        f = io.StringIO(csv_content)
        reader = csv.reader(f)
        try:
            raw_headers = next(reader)
        except StopIteration:
            return Response({"errors": [{"row": "header", "errors": ["No headers found"]}]}, status=400)

        headers_lower = [h.strip().lower() for h in raw_headers]

        def col(name_variants):
            for v in name_variants:
                if v in headers_lower:
                    return headers_lower.index(v)
            return None

        idx_suborder       = col(["suborder", "suborder id", "suborder_id"])
        idx_sku            = col(["sku"])
        idx_upc            = col(["upc"])
        idx_quantity       = col(["quantity", "qty", "quantity shipped", "quantity_shipped"])
        idx_buyer          = col(["buyer"])
        idx_first_name     = col(["first name", "first_name", "customer first name", "customer_first_name"])
        idx_last_name      = col(["last name", "last_name", "customer last name", "customer_last_name"])
        idx_address_1      = col(["address 1", "address_1", "address1"])
        idx_address_2      = col(["address 2", "address_2", "address2"])
        idx_city           = col(["city"])
        idx_state          = col(["state"])
        idx_zip            = col(["zip code", "zip_code", "zip"])
        idx_vendor_confirm = col(["vendor confirmation number", "vendor_confirmation_number", "vendor order number", "vendor_order_number", "vendor confirmation"])
        idx_carrier        = col(["shipping carrier", "shipping_carrier", "carrier"])
        idx_tracking       = col(["shipping tracking number", "shipping_tracking_number", "tracking number", "tracking_number", "tracking"])
        idx_shipped        = col(["shipped date", "shipped_date"])
        idx_delivered      = col(["delivered date", "delivered_date"])

        if idx_suborder is None:
            return Response({"errors": [{"row": "header", "errors": ["Missing required column: 'Suborder'"]}]}, status=400)
        if idx_sku is None:
            return Response({"errors": [{"row": "header", "errors": ["Missing required column: 'SKU'"]}]}, status=400)
        if idx_quantity is None:
            return Response({"errors": [{"row": "header", "errors": ["Missing required column: 'Quantity'"]}]}, status=400)

        def cell(row, idx, default=""):
            if idx is None or idx >= len(row):
                return default
            return row[idx].strip()

        def parse_date(val):
            if not val:
                return None
            for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y", "%m-%d-%Y", "%m.%d.%Y"):
                try:
                    return datetime.strptime(val.strip(), fmt).date()
                except ValueError:
                    continue
            # Handle partial dates without year (e.g. "10/2", "10.2", "10-2")
            import re
            partial = re.match(r'^(\d{1,2})[/.\-](\d{1,2})$', val.strip())
            if partial:
                month_val, day_val = int(partial.group(1)), int(partial.group(2))
                if 1 <= month_val <= 12 and 1 <= day_val <= 31:
                    from django.utils import timezone as _tz
                    current_year = _tz.now().year
                    try:
                        return datetime(current_year, month_val, day_val).date()
                    except ValueError:
                        pass
            return None

        # Determine company scope
        company = None
        is_admin = user.is_cixci_admin
        if not is_admin:
            company = user.company
            if not company:
                return Response({"detail": "User has no company scope."}, status=403)

        # Pre-scan CSV to collect suborder UUIDs, then batch-load all related data
        import uuid as _uuid
        all_rows = list(reader)
        sub_uuids = set()
        for row in all_rows:
            if not row or not any(cell(row, idx).strip() for idx in range(len(row)) if cell(row, idx)):
                continue
            sv = cell(row, idx_suborder)
            if sv:
                try:
                    sub_uuids.add(_uuid.UUID(sv))
                except ValueError:
                    pass

        from apps.routing.models import RoutedSuborder
        from apps.procurement.models import PurchaseOrderLine
        from apps.catalog.models import Product
        from apps.tenant.models import Company as _Company

        _sub_cache = {s.id: s for s in RoutedSuborder.objects.select_related('order').filter(id__in=sub_uuids)} if sub_uuids else {}
        from apps.routing.acceptance import suborder_purchase_lines
        # Keyed by suborder: an accepted order has one purchase order per supplier.
        _po_lines_by_suborder = {sid: list(suborder_purchase_lines(s)) for sid, s in _sub_cache.items()}
        _product_ids = set()
        for lines in _po_lines_by_suborder.values():
            for pl in lines:
                _product_ids.add(pl.product_reference)
        _product_cache = {p.id: p for p in Product.objects.filter(id__in=_product_ids)} if _product_ids else {}
        _scope_ids = set(s.order.company_scope_reference for s in _sub_cache.values())
        _company_cache = {c.id: c for c in _Company.objects.filter(id__in=_scope_ids)} if _scope_ids else {}
        _handoff_cache = {h.routed_suborder_reference: h for h in
                          FulfillmentHandoff.objects.filter(routed_suborder_reference__in=sub_uuids)} if sub_uuids else {}

        rows_analysis = []
        ops_to_execute = []
        applied = skipped = rejected = 0
        has_rejections = False
        seen_suborders = {}

        for row_idx, row in enumerate(all_rows, 1):
            if not row or not any(cell(row, idx).strip() for idx in range(len(row)) if cell(row, idx)):
                continue

            suborder_val = cell(row, idx_suborder)
            row_errors = []
            row_status = "applied"

            if not suborder_val:
                row_errors.append("Suborder ID is missing")
                row_status = "rejected"

            sku_val = cell(row, idx_sku)
            upc_val = cell(row, idx_upc)
            seen_key = (suborder_val, sku_val, upc_val)

            # Duplicate within batch
            if row_status != "rejected" and seen_key in seen_suborders:
                row_errors.append(f"Duplicate row for Suborder {suborder_val} and SKU/UPC '{sku_val}/{upc_val}' in import (first at row {seen_suborders[seen_key]})")
                row_status = "review_required"
            elif row_status != "rejected":
                seen_suborders[seen_key] = row_idx

            sub = None
            if row_status == "applied":
                try:
                    suborder_uuid = _uuid.UUID(suborder_val)
                    sub = _sub_cache.get(suborder_uuid)
                    if sub is None:
                        row_errors.append(f"No suborder found for Suborder {suborder_val}")
                        row_status = "rejected"
                    elif not is_admin and company:
                        if company.company_type == "buyer":
                            if str(sub.order.company_scope_reference) != str(company.id):
                                row_errors.append("Permission denied: suborder belongs to a different company")
                                row_status = "rejected"
                        elif company.company_type == "vendor":
                            if str(sub.vendor_company_reference) != str(company.id):
                                row_errors.append("Permission denied: suborder belongs to a different company")
                                row_status = "rejected"
                        else:
                            row_errors.append("Permission denied: invalid company type")
                            row_status = "rejected"
                except ValueError:
                    row_errors.append(f"Invalid Suborder UUID format: {suborder_val}")
                    row_status = "rejected"

            # Validate Product & PO Line match (verifies quantity, SKU, and UPC against the PO lines for that suborder's order)
            if row_status == "applied" and sub:
                sku_val = cell(row, idx_sku)
                upc_val = cell(row, idx_upc)
                qty_val = cell(row, idx_quantity)
                
                try:
                    row_qty = int(qty_val) if qty_val else None
                    if row_qty is not None and row_qty <= 0:
                        row_errors.append("Quantity must be greater than 0")
                        row_status = "rejected"
                except (ValueError, TypeError):
                    row_errors.append("Quantity is not numeric")
                    row_status = "rejected"
                    row_qty = None
                
                if row_status == "applied":
                    po_lines = _po_lines_by_suborder.get(sub.id, [])
                    matched_line = None
                    for line in po_lines:
                        prod = _product_cache.get(line.product_reference)
                        if prod and prod.sku.strip() == sku_val.strip() and upc_matches(prod.upc or "", upc_val):
                            matched_line = line
                            break
                            
                    if not matched_line:
                        row_errors.append(f"SKU/UPC mismatch: No line matching SKU '{sku_val}' and UPC '{upc_val}' in order {sub.order_id}")
                        row_status = "rejected"
                    elif row_qty is not None and row_qty > matched_line.quantity:
                        row_errors.append(f"mismatch: Quantity {row_qty} exceeds ordered quantity {matched_line.quantity}")
                        row_status = "rejected"

            # Validate Locked Fields
            if row_status == "applied" and sub:
                buyer_val = cell(row, idx_buyer)
                buyer_company = _company_cache.get(sub.order.company_scope_reference)
                db_buyer_name = buyer_company.name if buyer_company else ""
                if buyer_val and buyer_val.strip().lower() != db_buyer_name.strip().lower():
                    row_errors.append(f"mismatch: Buyer '{buyer_val}' does not match original '{db_buyer_name}'")
                    row_status = "rejected"

                from apps.routing.acceptance import current_customer_shipping, customer_shipping_fields
                shipping = customer_shipping_fields(current_customer_shipping(sub))
                db_first_name = shipping.get("customer_first_name") or ""
                db_last_name = shipping.get("customer_last_name") or ""
                db_address_1 = shipping.get("address_1") or ""
                db_address_2 = shipping.get("address_2") or ""
                db_city = shipping.get("city") or ""
                db_state = shipping.get("state") or ""
                db_zip = shipping.get("zip") or ""
                
                first_name_val = cell(row, idx_first_name)
                last_name_val = cell(row, idx_last_name)
                address_1_val = cell(row, idx_address_1)
                address_2_val = cell(row, idx_address_2)
                city_val = cell(row, idx_city)
                state_val = cell(row, idx_state)
                zip_val = cell(row, idx_zip)
                
                if first_name_val and first_name_val.strip().lower() != db_first_name.strip().lower():
                    row_errors.append(f"mismatch: First Name '{first_name_val}' does not match original '{db_first_name}'")
                    row_status = "rejected"
                if last_name_val and last_name_val.strip().lower() != db_last_name.strip().lower():
                    row_errors.append(f"mismatch: Last Name '{last_name_val}' does not match original '{db_last_name}'")
                    row_status = "rejected"
                if address_1_val and address_1_val.strip().lower() != db_address_1.strip().lower():
                    row_errors.append(f"mismatch: Address 1 '{address_1_val}' does not match original '{db_address_1}'")
                    row_status = "rejected"
                if address_2_val and address_2_val.strip().lower() != db_address_2.strip().lower():
                    row_errors.append(f"mismatch: Address 2 '{address_2_val}' does not match original '{db_address_2}'")
                    row_status = "rejected"
                if city_val and city_val.strip().lower() != db_city.strip().lower():
                    row_errors.append(f"mismatch: City '{city_val}' does not match original '{db_city}'")
                    row_status = "rejected"
                if state_val and state_val.strip().lower() != db_state.strip().lower():
                    row_errors.append(f"mismatch: State '{state_val}' does not match original '{db_state}'")
                    row_status = "rejected"
                if zip_val and zip_val.strip().lower() != db_zip.strip().lower():
                    row_errors.append(f"mismatch: Zip Code '{zip_val}' does not match original '{db_zip}'")
                    row_status = "rejected"

            handoff = None
            if row_status == "applied" and sub:
                handoff = _handoff_cache.get(sub.id)
                if handoff and handoff.status in ("delivered", "closed"):
                    row_status = "skipped"
                    row_errors.append(f"Handoff is already in terminal status '{handoff.status}'")

            if row_status == "applied":
                vendor_confirm = cell(row, idx_vendor_confirm)
                carrier        = cell(row, idx_carrier)
                tracking       = cell(row, idx_tracking)
                shipped_raw    = cell(row, idx_shipped)
                delivered_raw  = cell(row, idx_delivered)

                shipped_date   = parse_date(shipped_raw)   if shipped_raw   else None
                delivered_date = parse_date(delivered_raw) if delivered_raw else None

                if shipped_raw and shipped_date is None:
                    row_errors.append(f"Invalid Shipped Date format: '{shipped_raw}' (use MM/DD/YYYY)")
                    row_status = "rejected"

                if delivered_raw and delivered_date is None:
                    row_errors.append(f"Invalid Delivered Date format: '{delivered_raw}' (use MM/DD/YYYY)")
                    row_status = "rejected"

                today = timezone.now().date()
                placed_date = None
                if sub and sub.order:
                    placed_date = (sub.order.placed_at or sub.order.created_at).date() if hasattr(sub.order, 'placed_at') and sub.order.placed_at else sub.order.created_at.date()

                if shipped_date and shipped_date > today:
                    row_errors.append(f"Invalid chronology: Shipped Date ({shipped_date}) cannot be in the future")
                    row_status = "rejected"

                if shipped_date and placed_date and shipped_date < placed_date:
                    row_errors.append(f"Invalid chronology: Shipped Date ({shipped_date}) cannot be before Order Placed Date ({placed_date})")
                    row_status = "rejected"

                if delivered_date and delivered_date > today:
                    row_errors.append(f"Invalid chronology: Delivered Date ({delivered_date}) cannot be in the future")
                    row_status = "rejected"

                if delivered_date and placed_date and delivered_date < placed_date:
                    row_errors.append(f"Invalid chronology: Delivered Date ({delivered_date}) cannot be before Order Placed Date ({placed_date})")
                    row_status = "rejected"

                effective_shipped_date = shipped_date or (handoff.shipped_date if handoff else None)
                if delivered_date and effective_shipped_date and delivered_date < effective_shipped_date:
                    row_errors.append(f"Invalid chronology: Delivered Date ({delivered_date}) cannot precede Shipped Date ({effective_shipped_date})")
                    row_status = "rejected"

                if row_status == "applied":
                    effective_carrier = carrier or (handoff.shipping_carrier if handoff else "")
                    effective_tracking = tracking or (handoff.tracking_number if handoff else "")

                    if (shipped_date or effective_tracking) and not effective_carrier:
                        row_errors.append("Carrier is required when tracking number or shipped date is provided")
                        row_status = "rejected"

                    if shipped_date and not effective_tracking:
                        row_errors.append("Tracking number is required when shipped date is provided")
                        row_status = "rejected"

                if row_status == "applied":
                    # Check if there's anything to update
                    updates = {}
                    if vendor_confirm:
                        updates["vendor_order_number"] = vendor_confirm
                    if carrier:
                        updates["shipping_carrier"] = carrier
                    if tracking:
                        updates["tracking_number"] = tracking
                    if shipped_date:
                        updates["shipped_date"] = shipped_date
                    if delivered_date:
                        updates["delivered_date"] = delivered_date

                    if not updates:
                        row_status = "skipped"
                        row_errors.append("No shipping fields provided — nothing to update")
                    else:
                        # Determine new status
                        current_status = handoff.status if handoff else "received"
                        new_status = current_status
                        is_partial_qty = matched_line and row_qty is not None and row_qty < matched_line.quantity
                        if is_partial_qty:
                            new_status = "partially_shipped"
                        elif delivered_date:
                            new_status = "delivered"
                        elif shipped_date or carrier or tracking:
                            if current_status not in ("shipped", "delivered", "partially_shipped"):
                                new_status = "shipped"

                        # Check idempotency — skip if data already matches
                        is_same = False
                        if handoff:
                            is_same = all(
                                str(getattr(handoff, k) or "") == str(v or "")
                                for k, v in updates.items()
                            ) and new_status == handoff.status
                            
                        if is_same:
                            row_status = "skipped"
                        else:
                            ops_to_execute.append({
                                "sub": sub,
                                "handoff": handoff,
                                "updates": updates,
                                "new_status": new_status,
                            })
                            applied += 1

            if row_status == "skipped":
                skipped += 1
            elif row_status == "rejected":
                rejected += 1
                has_rejections = True
            elif row_status == "review_required":
                rejected += 1
                has_rejections = True

            rows_analysis.append({
                "row_index": row_idx,
                "suborder": suborder_val,
                "status": row_status,
                "errors": row_errors,
            })

        if has_rejections:
            return Response({
                "errors": [
                    {"row": r["row_index"], "errors": r["errors"]}
                    for r in rows_analysis if r["status"] in ("rejected", "review_required")
                ]
            }, status=400)

        summary = {"applied": applied, "skipped": skipped, "rejected": rejected}

        confirm_val = request.data.get("confirm", request.query_params.get("confirm", True))
        if isinstance(confirm_val, str):
            confirm = confirm_val.lower() in ("true", "1", "yes")
        else:
            confirm = bool(confirm_val)

        if not confirm:
            return Response({
                "detail": "Shipping import preview generated. Set confirm=true to apply.",
                "confirm_required": True,
                "summary": summary,
                "rows": rows_analysis,
            })

        with transaction.atomic():
            from apps.routing.models import RoutingStatus
            from apps.fulfillment.models import BuyerUpdateReadySignal, BuyerUpdateKind, BuyerSignalStatus
            
            for op in ops_to_execute:
                sub = op["sub"]
                h = op["handoff"]
                if not h:
                    h = FulfillmentHandoff.objects.create(
                        routed_suborder_reference=sub.id,
                        vendor_company_reference=sub.vendor_company_reference,
                        company_scope_reference=sub.order.company_scope_reference,
                        status="received",
                        tracking_source="manual_csv",
                    )
                for k, v in op["updates"].items():
                    setattr(h, k, v)
                h.status = op["new_status"]
                if not h.tracking_source:
                    h.tracking_source = "manual_csv"
                h.save()
                # Carrier tracking takes over from here when the admin enabled it.
                from .tracking import ensure_tracker
                ensure_tracker(h)

                # Suborder, order and buyer signals follow the shipment through the
                # same service as vendor API and carrier updates.
                from .tracking import sync_order_progress
                sync_order_progress(h)

            log_vendor_id = None
            log_scope_id = None
            if ops_to_execute:
                first_sub = ops_to_execute[0]["sub"]
                log_vendor_id = first_sub.vendor_company_reference
                log_scope_id = first_sub.order.company_scope_reference
            else:
                from apps.routing.models import RoutedSuborder
                import uuid as _uuid
                for r_info in rows_analysis:
                    sub_val = r_info.get("suborder")
                    if sub_val:
                        try:
                            sub_uuid = _uuid.UUID(sub_val)
                            sub = RoutedSuborder.objects.filter(id=sub_uuid).first()
                            if sub:
                                log_vendor_id = sub.vendor_company_reference
                                log_scope_id = sub.order.company_scope_reference
                                break
                        except ValueError:
                            continue

            if not log_vendor_id:
                if company:
                    log_vendor_id = company.id
                elif hasattr(user, "entity") and user.entity and user.entity.company:
                    log_vendor_id = user.entity.company.id
                else:
                    log_vendor_id = user.id
            if not log_scope_id:
                if company:
                    log_scope_id = company.id
                elif hasattr(user, "entity") and user.entity and user.entity.company:
                    log_scope_id = user.entity.company.id
                else:
                    log_scope_id = user.id

            VendorShippingImportLog.objects.create(
                vendor_company_reference=log_vendor_id,
                company_scope_reference=log_scope_id,
                uploaded_by=user if user.is_authenticated else None,
                csv_filename=getattr(file_obj, "name", "shipping_import.csv"),
                csv_content=csv_content,
                rows_applied=applied,
                rows_skipped=skipped,
                rows_rejected=rejected,
                results_payload={"rows": rows_analysis, "summary": summary},
            )

        return Response({
            "success_count": applied,
            "skipped_count": skipped,
            "rejected_count": rejected,
            "detail": "Shipping import applied successfully.",
        })


class SLAEvaluationRecordViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = SLAEvaluationRecordSerializer
    action_capability_map = {
        "list": "fulfillment.sla.list",
        "retrieve": "fulfillment.sla.read",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["handoff", "outcome"]

    def get_queryset(self):
        user = self.request.user
        qs = SLAEvaluationRecord.objects.all()
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if not is_admin:
            # A user outside a vendor or buyer company has no tenant, so no rows.
            company = user.entity.company if getattr(user, "entity", None) else None
            if company is not None and company.company_type == "vendor":
                qs = qs.filter(handoff__vendor_company_reference=company.id)
            elif company is not None and company.company_type == "buyer":
                qs = qs.filter(handoff__company_scope_reference=company.id)
            else:
                qs = qs.none()
        return qs


class SLAPolicyViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    queryset = VendorFulfillmentResponseSLAPolicy.objects.all()
    serializer_class = SLAPolicySerializer
    action_capability_map = {
        "list": "fulfillment.sla.list",
        "retrieve": "fulfillment.sla.read",
        "create": "fulfillment.sla.manage",
        "update": "fulfillment.sla.manage",
        "partial_update": "fulfillment.sla.manage",
        "destroy": "fulfillment.sla.manage",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company_reference", "status"]

    def get_queryset(self):
        # A vendor's response policy is that vendor's; other tenants do not see it.
        user = self.request.user
        qs = VendorFulfillmentResponseSLAPolicy.objects.all()
        if getattr(user, "is_cixci_admin", False) or (getattr(user, "company", None) and user.company.company_type == "cixci_internal"):
            return qs
        company = user.entity.company if getattr(user, "entity", None) else None
        if company is None or company.company_type != "vendor":
            return qs.none()
        return qs.filter(vendor_company_reference=company.id)


class SLAOverrideViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    """
    Immutable SLA override records.
    Reversal = new record with is_reversal=True.
    Never mutate an existing record.
    """
    queryset = SLAOverrideExcuseEvidence.objects.all()
    serializer_class = SLAOverrideEvidenceSerializer
    action_capability_map = {
        "list": "fulfillment.sla.list",
        "retrieve": "fulfillment.sla.read",
        "create": "fulfillment.sla.override",
    }
    http_method_names = ["get", "post", "head", "options"]  # No PUT/PATCH/DELETE

    def get_queryset(self):
        user = self.request.user
        qs = SLAOverrideExcuseEvidence.objects.all()
        if getattr(user, "is_cixci_admin", False) or (getattr(user, "company", None) and user.company.company_type == "cixci_internal"):
            return qs
        company = user.entity.company if getattr(user, "entity", None) else None
        if company is None or company.company_type != "vendor":
            return qs.none()
        return qs.filter(sla_evaluation__handoff__vendor_company_reference=company.id)


class BuyerUpdateSignalViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = BuyerUpdateSignalSerializer

    def get_queryset(self):
        # Buyer signals belong to one buyer company; only CIXCI staff see all.
        user = self.request.user
        qs = BuyerUpdateReadySignal.objects.all()
        if getattr(user, "is_cixci_admin", False) or (getattr(user, "company", None) and user.company.company_type == "cixci_internal"):
            return qs
        company = user.entity.company if getattr(user, "entity", None) else None
        if company is None or company.company_type != "buyer":
            return qs.none()
        return qs.filter(company_scope_reference=company.id)
    action_capability_map = {
        "list": "fulfillment.buyer_signal.list",
        "retrieve": "fulfillment.buyer_signal.read",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["order_reference", "update_kind", "status"]

class VendorShippingImportLogViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    queryset = VendorShippingImportLog.objects.all().order_by("-uploaded_at", "-id")
    serializer_class = VendorShippingImportLogSerializer
    action_capability_map = {
        "list": "fulfillment.handoff.list",
        "retrieve": "fulfillment.handoff.read",
    }
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ["vendor_company_reference", "company_scope_reference"]
    ordering_fields = ["uploaded_at", "id"]
    ordering = ["-uploaded_at", "-id"]

    def get_queryset(self):
        user = self.request.user
        qs = VendorShippingImportLog.objects.all().order_by("-uploaded_at", "-id")
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if not is_admin:
            # A user outside a vendor or buyer company has no tenant, so no rows.
            company = user.entity.company if getattr(user, "entity", None) else None
            if company is not None and company.company_type == "vendor":
                qs = qs.filter(vendor_company_reference=company.id)
            elif company is not None and company.company_type == "buyer":
                qs = qs.filter(company_scope_reference=company.id)
            else:
                qs = qs.none()
        return qs


class VendorReturnImportLogViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    queryset = VendorReturnImportLog.objects.all().order_by("-uploaded_at", "-id")
    serializer_class = VendorReturnImportLogSerializer
    action_capability_map = {
        "list": "fulfillment.return.list",
        "retrieve": "fulfillment.return.read",
    }
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ["vendor_company_reference", "company_scope_reference"]
    ordering_fields = ["uploaded_at", "id"]
    ordering = ["-uploaded_at", "-id"]

    def get_queryset(self):
        user = self.request.user
        qs = VendorReturnImportLog.objects.all().order_by("-uploaded_at", "-id")
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if not is_admin:
            # A user outside a vendor or buyer company has no tenant, so no rows.
            company = user.entity.company if getattr(user, "entity", None) else None
            if company is not None and company.company_type == "vendor":
                qs = qs.filter(vendor_company_reference=company.id)
            elif company is not None and company.company_type == "buyer":
                qs = qs.filter(company_scope_reference=company.id)
            else:
                qs = qs.none()
        return qs


class ReturnRequestViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    queryset = ReturnRequest.objects.all()
    serializer_class = ReturnRequestSerializer
    action_capability_map = {
        "list": "fulfillment.return.list",
        "retrieve": "fulfillment.return.read",
        "create": "fulfillment.return.create",
        "update": "fulfillment.return.update",
        "partial_update": "fulfillment.return.update",
        "destroy": "fulfillment.return.manage",
        "import_returns": "fulfillment.return.update",
        "export_returns_csv": "fulfillment.return.list",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status", "suborder_reference", "buyer_reference"]

    def get_queryset(self):
        user = self.request.user
        qs = ReturnRequest.objects.all()
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if not is_admin:
            company = getattr(user, "company", None) or (getattr(user, "entity", None) and getattr(user.entity, "company", None))
            if company:
                if company.company_type == "vendor":
                    from apps.routing.models import RoutedSuborder
                    from apps.catalog.models import Product
                    from django.db.models import Q
                    vendor_suborders = list(RoutedSuborder.objects.filter(vendor_company_reference=company.id).values_list("id", flat=True))
                    vendor_skus = list(Product.objects.filter(vendor_company_reference=company.id).values_list("sku", flat=True))

                    filter_q = Q(suborder_reference__in=vendor_suborders)
                    if vendor_skus:
                        filter_q |= Q(sku__in=vendor_skus)
                    qs = qs.filter(filter_q)
                elif company.company_type == "buyer":
                    qs = qs.filter(buyer_reference=company.id)
                else:
                    qs = qs.none()
            else:
                qs = qs.none()
        # Newest first.
        return qs.order_by("-created_at")

    @action(detail=False, methods=["get"], url_path="export-csv")
    def export_returns_csv(self, request):
        """
        Export returns matching the queryset to CSV format.
        """
        import csv
        from django.http import HttpResponse
        from apps.tenant.models import Company

        qs = self.get_queryset()
        # Only the returns the user ticked; ids outside the caller's scope are simply not found.
        ids = [value.strip() for value in str(request.query_params.get("ids") or "").split(",") if value.strip()]
        if ids:
            import uuid as _uuid
            try:
                qs = qs.filter(id__in=[_uuid.UUID(value) for value in ids])
            except ValueError:
                return Response({"detail": "Use return request ids to export a selection."}, status=400)

        # Emit audit record and notification request for return export
        user = request.user
        company = getattr(user, "company", None)
        company_id = company.id if company else (getattr(user, "entity", None) and user.entity.company_id)
        if company_id:
            try:
                from apps.audit.models import AuditRecord, EvidenceRecord, FileTrackingRecord, FileDirection, FilePurpose, FileLifecycleStatus
                from apps.notification.models import NotificationRequest, NotificationChannel, NotificationClassification

                audit_rec = AuditRecord.objects.create(
                    event_code="vendor.return_export",
                    event_description=f"Vendor return export batch generated for {qs.count()} return requests.",
                    source_module="fulfillment",
                    source_record_type="ReturnRequest",
                    company_scope_reference=company_id,
                    actor_reference=user.id,
                    status="success"
                )
                ev_rec = EvidenceRecord.objects.create(
                    audit_record=audit_rec,
                    evidence_type="export_file",
                    evidence_payload={"count": qs.count(), "filename": "export_returns.csv"},
                    company_scope_reference=company_id
                )
                FileTrackingRecord.objects.create(
                    audit_record=audit_rec,
                    evidence_record=ev_rec,
                    file_direction=FileDirection.OUTBOUND,
                    file_purpose=FilePurpose.VENDOR_RETURN_EXPORT,
                    file_lifecycle_status=FileLifecycleStatus.CONFIRMED,
                    file_name="export_returns.csv",
                    file_type="text/csv",
                    source_module="fulfillment",
                    company_scope_reference=company_id,
                    actor_reference=user.id
                )
                NotificationRequest.objects.create(
                    event_type="vendor.return_export",
                    channel=NotificationChannel.EMAIL,
                    classification=NotificationClassification.TRANSACTIONAL,
                    recipient_reference=user.id,
                    company_scope_reference=company_id,
                    source_module="fulfillment",
                    template_code="tpl_vendor_return_export_email",
                    payload={"count": qs.count(), "batch_id": str(audit_rec.id)}
                )
            except Exception as e:
                import logging
                logging.getLogger(__name__).warning("Failed to emit return export audit/notification: %s", e)

        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="export_returns.csv"'

        # Same columns for every role; a buyer's file leaves the vendor price empty.
        from apps.routing.buyer_view import hides_vendor_identity
        hide_vendor_price = hides_vendor_identity(user)

        writer = csv.writer(response)
        writer.writerow([
            "Buyer", "suborder", "RAN", "Reason", "Return Initiation Date",
            "Return Quantity", "Vendor Wholesale Price", "SKU", "UPC",
            "Return Received Date", "Return Refunded Amount", "Rejected Reason"
        ])

        for req in qs:
            buyer_company = Company.objects.filter(id=req.buyer_reference).first()
            buyer_name = buyer_company.name if buyer_company else ""
            
            init_date = req.return_initiation_date.strftime("%Y-%m-%d") if req.return_initiation_date else ""
            received_date = req.return_received_date.strftime("%Y-%m-%d") if req.return_received_date else ""
            
            price_ref = ""
            if hide_vendor_price:
                pass
            elif req.vendor_wholesale_price is not None:
                price_ref = str(req.vendor_wholesale_price)
            elif req.pricing_snapshot_reference is not None:
                price_ref = str(req.pricing_snapshot_reference)
                
            writer.writerow([
                buyer_name,
                str(req.suborder_reference),
                req.ran,
                req.reason or "",
                init_date,
                req.return_quantity,
                price_ref,
                req.sku,
                req.upc or "",
                received_date,
                str(req.return_refunded_amount) if req.return_refunded_amount is not None else "",
                req.rejected_reason or ""
            ])

        return response

    def perform_create(self, serializer):
        user = self.request.user
        buyer_id = None
        if not user.is_cixci_admin and user.entity:
            buyer_id = user.entity.company_id
        else:
            buyer_id = serializer.validated_data.get("buyer_reference")
        
        # Verify suborder & auto-populate buyer_id if missing
        suborder_id = serializer.validated_data.get("suborder_reference")
        suborder = None
        if suborder_id:
            from apps.routing.models import RoutedSuborder
            suborder = RoutedSuborder.objects.filter(id=suborder_id).first()
            from rest_framework.exceptions import ValidationError
            if not suborder:
                raise ValidationError("Suborder does not exist.")
            if not user.is_cixci_admin and user.entity:
                if suborder.order.company_scope_reference != user.entity.company_id:
                    raise ValidationError("Unauthorized suborder reference.")

        # Fallback to suborder's buyer scope reference if buyer_id is still missing
        if not buyer_id and suborder:
            buyer_id = suborder.order.company_scope_reference

        # Generate RAN if not provided
        ran = serializer.validated_data.get("ran")
        if not ran:
            import uuid
            ran = f"RAN-{uuid.uuid4().hex[:8].upper()}"

        # Default wholesale price snapshot from suborder line item if not provided
        vendor_price = serializer.validated_data.get("vendor_wholesale_price")
        if vendor_price is None and suborder:
            from apps.procurement.models import PurchaseOrderLine
            from apps.catalog.models import Product
            target_sku = serializer.validated_data.get("sku")
            line_item = None
            # The returned SKU is looked up among the suborder's own vendor's products.
            prod = Product.objects.filter(sku=target_sku, vendor_company_reference=suborder.vendor_company_reference).first() if target_sku else None
            if suborder.order.mapping_contract_version:
                # Accepted orders keep the vendor's own price; the purchase order line holds the buyer price.
                accepted = suborder.accepted_lines.all()
                accepted_line = (accepted.filter(product_reference=prod.id).first() if prod else None) or accepted.first()
                if accepted_line:
                    vendor_price = accepted_line.vendor_unit_price_snapshot
            else:
                from apps.routing.acceptance import suborder_purchase_lines
                suborder_lines = suborder_purchase_lines(suborder)
                if prod:
                    line_item = suborder_lines.filter(product_reference=prod.id).first()
                if not line_item:
                    line_item = suborder_lines.first()
                if line_item:
                    vendor_price = getattr(line_item, "unit_price_snapshot", None)

        serializer.save(buyer_reference=buyer_id, ran=ran, vendor_wholesale_price=vendor_price)

    @action(detail=False, methods=["post"], url_path="import-returns")
    def import_returns(self, request):
        """
        Import vendor return outcome CSV file.
        Supports two-step preview and confirm workflow.
        """
        from apps.routing.buyer_view import hides_vendor_identity
        if hides_vendor_identity(request.user):
            # The outcome file is the vendor's report (client decision 2026-12-09).
            return Response({"detail": "The vendor's return outcome file is uploaded by the vendor or by CIXCI. "
                                       "Buyers can read the outcome on each return."}, status=403)

        file_obj = request.FILES.get("file") or request.data.get("file")
        if not file_obj:
            return Response({
                "errors": [
                    {
                        "row": "file",
                        "errors": ["No CSV file provided"]
                    }
                ]
            }, status=400)
            
        try:
            csv_content = file_obj.read()
            if isinstance(csv_content, bytes):
                csv_content = csv_content.decode("utf-8-sig")
        except Exception as e:
            return Response({
                "errors": [
                    {
                        "row": "file",
                        "errors": [f"Failed to read file: {str(e)}"]
                    }
                ]
            }, status=400)
            
        if not csv_content.strip():
            return Response({
                "errors": [
                    {
                        "row": "file",
                        "errors": ["Uploaded file is empty"]
                    }
                ]
            }, status=400)
            
        import csv
        import io
        from decimal import Decimal
        from datetime import datetime
        from django.db import transaction
        from django.utils import timezone
        from apps.tenant.models import Company
        
        user = request.user
        
        # Read lines
        f = io.StringIO(csv_content)
        reader = csv.reader(f)
        try:
            headers = next(reader)
        except StopIteration:
            return Response({
                "errors": [
                    {
                        "row": "header",
                        "errors": ["No headers found in CSV file"]
                    }
                ]
            }, status=400)
            
        headers_cleaned = [h.strip() for h in headers]
        headers_lower = [h.lower() for h in headers_cleaned]
        
        field_aliases = {
            "buyer": ["buyer"],
            "suborder": ["suborder", "suborder id", "suborder_id"],
            "ran": ["ran", "return authorization number", "return_authorization_number"],
            "reason": ["reason", "return reason", "return_reason"],
            "return_initiation_date": ["return initiation date", "return_initiation_date", "initiation date", "initiation_date"],
            "return_quantity": ["return quantity", "return_quantity", "quantity", "qty"],
            "price_reference": ["vendor wholesale price or pricing snapshot reference", "vendor_wholesale_price_or_pricing_snapshot_reference", "vendor wholesale price", "pricing snapshot reference", "wholesale price", "price reference"],
            "sku": ["sku"],
            "upc": ["upc"],
            "return_received_date": ["return received date", "return_received_date", "received date", "received_date"],
            "return_refunded_amount": ["return refunded amount", "return_refunded_amount", "refunded amount", "refunded_amount", "refund amount", "refund_amount"],
            "rejected_reason": ["rejected reason", "rejected_reason", "rejection reason", "rejection_reason", "reject reason", "reject_reason"],
        }
        
        indices = {}
        for std_field, aliases in field_aliases.items():
            for alias in aliases:
                if alias in headers_lower:
                    indices[std_field] = headers_lower.index(alias)
                    break
                    
        # Check required field RAN
        if "ran" not in indices:
            return Response({
                "errors": [
                    {
                        "row": "header",
                        "errors": ["Missing required CSV column: RAN"]
                    }
                ]
            }, status=400)
            
        def get_val(row, field, default=""):
            if field in indices:
                idx = indices[field]
                if idx < len(row):
                    return row[idx].strip()
            return default
            
        def parse_date_flexible(val):
            if not val:
                return None
            for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
                try:
                    return datetime.strptime(val.strip(), fmt).date()
                except ValueError:
                    continue
            from django.utils.dateparse import parse_date
            try:
                d = parse_date(val)
                if d:
                    return d
            except Exception:
                pass
            return None
            
        confirm_val = request.data.get("confirm", request.query_params.get("confirm", True))
        if isinstance(confirm_val, str):
            confirm = confirm_val.lower() in ["true", "1", "yes"]
        else:
            confirm = bool(confirm_val)
            
        rows_analysis = []
        has_any_rejections = False
        
        applied_count = 0
        skipped_count = 0
        rejected_count = 0
        review_required_count = 0
        
        ops_to_execute = []
        seen_rans = {}
        
        for idx, row in enumerate(reader, 1):
            if not row or not any(row):
                continue
                
            row_errors = []
            row_status = "applied"
            
            ran_val = get_val(row, "ran")
            if not ran_val:
                row_errors.append("RAN is missing")
                row_status = "rejected"
                
            # Duplicate RAN within batch
            if row_status != "rejected" and ran_val:
                if ran_val in seen_rans:
                    row_errors.append(f"Duplicate RAN {ran_val} in import batch (first seen at row {seen_rans[ran_val]})")
                    row_status = "review_required"
                else:
                    seen_rans[ran_val] = idx
                
            return_req = None
            if row_status not in ["rejected", "review_required"]:
                try:
                    return_req = ReturnRequest.objects.get(ran=ran_val)
                except ReturnRequest.DoesNotExist:
                    row_errors.append(f"Return Request with RAN {ran_val} not found")
                    row_status = "rejected"
                    
            if row_status not in ["rejected", "review_required"] and return_req:
                from apps.routing.models import RoutedSuborder
                try:
                    suborder = RoutedSuborder.objects.get(id=return_req.suborder_reference)
                except RoutedSuborder.DoesNotExist:
                    suborder = None
                    
                if not user.is_cixci_admin:
                    if not hasattr(user, "entity") or not user.entity or not user.entity.company:
                        row_errors.append("permission: User has no associated company")
                        row_status = "rejected"
                    elif suborder and str(suborder.vendor_company_reference) != str(user.entity.company.id):
                        row_errors.append("permission: Vendor is not authorized to update this return request")
                        row_status = "rejected"
                        
            # Locked Field Verification
            if row_status not in ["rejected", "review_required"] and return_req:
                buyer_val = get_val(row, "buyer")
                if buyer_val:
                    buyer_company = Company.objects.filter(id=return_req.buyer_reference).first()
                    db_buyer_name = buyer_company.name if buyer_company else ""
                    if buyer_val.strip().lower() != db_buyer_name.strip().lower():
                        row_errors.append(f"mismatch: Buyer {buyer_val} does not match original {db_buyer_name}")
                        row_status = "rejected"

                suborder_val = get_val(row, "suborder")
                if suborder_val:
                    if suborder_val.strip().lower() != str(return_req.suborder_reference).lower():
                        row_errors.append(f"mismatch: Suborder {suborder_val} does not match original {return_req.suborder_reference}")
                        row_status = "rejected"

                reason_val = get_val(row, "reason")
                if reason_val:
                    if reason_val.strip().lower() != (return_req.reason or "").strip().lower():
                        row_errors.append(f"mismatch: Reason {reason_val} does not match original {return_req.reason}")
                        row_status = "rejected"

                init_date_val = get_val(row, "return_initiation_date")
                if init_date_val:
                    csv_init_date = parse_date_flexible(init_date_val)
                    db_init_date = return_req.return_initiation_date.date() if return_req.return_initiation_date else None
                    if csv_init_date != db_init_date:
                        row_errors.append(f"mismatch: Return Initiation Date {init_date_val} does not match original {db_init_date}")
                        row_status = "rejected"

                qty_val = get_val(row, "return_quantity")
                if qty_val:
                    try:
                        csv_qty = int(qty_val)
                    except (ValueError, TypeError):
                        csv_qty = None
                    if csv_qty != return_req.return_quantity:
                        row_errors.append(f"mismatch: Return Quantity {qty_val} does not match original {return_req.return_quantity}")
                        row_status = "rejected"

                price_ref_val = get_val(row, "price_reference").strip()
                if price_ref_val:
                    # Strip currency symbols, commas, whitespace for numeric comparison
                    clean_price = re.sub(r'[$€£,\s]', '', price_ref_val)
                    matched_price = False

                    has_price = return_req.vendor_wholesale_price is not None and return_req.vendor_wholesale_price != 0
                    has_snapshot = return_req.pricing_snapshot_reference is not None

                    # If ReturnRequest has no meaningful price data, accept CSV value
                    if not has_price and not has_snapshot:
                        matched_price = True
                    else:
                        if has_price:
                            try:
                                csv_price = Decimal(clean_price)
                                # Allow small tolerance (0.01) for decimal precision differences
                                if abs(csv_price - return_req.vendor_wholesale_price) <= Decimal("0.01"):
                                    matched_price = True
                            except Exception:
                                pass
                        if has_snapshot:
                            if clean_price.lower() == str(return_req.pricing_snapshot_reference).lower():
                                matched_price = True
                        if clean_price == str(return_req.vendor_wholesale_price) or clean_price == str(return_req.pricing_snapshot_reference):
                            matched_price = True
                    if not matched_price:
                        expected = (
                            str(return_req.vendor_wholesale_price)
                            if has_price
                            else (str(return_req.pricing_snapshot_reference) if has_snapshot else "(none)")
                        )
                        from apps.routing.buyer_view import hides_vendor_identity
                        if hides_vendor_identity(request.user):
                            # Never echo the vendor's wholesale price to a buyer.
                            row_errors.append(f"mismatch: Price Reference '{price_ref_val}' does not match the original")
                        else:
                            row_errors.append(
                                f"mismatch: Price Reference '{price_ref_val}' does not match original '{expected}'"
                            )
                        row_status = "rejected"

                sku_val = get_val(row, "sku")
                if sku_val:
                    if sku_val.strip().lower() != (return_req.sku or "").strip().lower():
                        row_errors.append(f"mismatch: SKU {sku_val} does not match original {return_req.sku}")
                        row_status = "rejected"

                upc_val = get_val(row, "upc")
                if upc_val:
                    if not upc_matches(return_req.upc or "", upc_val):
                        row_errors.append(f"mismatch: UPC {upc_val} does not match original {return_req.upc}")
                        row_status = "rejected"
                    
            # Outcome Fields parsing
            if row_status not in ["rejected", "review_required"] and return_req:
                received_date_val = get_val(row, "return_received_date")
                refund_amount_val = get_val(row, "return_refunded_amount")
                rejected_reason_val = get_val(row, "rejected_reason")
                
                target_status = None
                target_updates = {}
                # The received date is kept on every outcome: a vendor usually fills it on
                # the same row as the refund amount or rejected reason.
                received_dt = None
                if received_date_val:
                    parsed_received_date = parse_date_flexible(received_date_val)
                    if parsed_received_date:
                        from django.utils.timezone import make_aware
                        from datetime import time
                        received_dt = make_aware(datetime.combine(parsed_received_date, time.min))
                        target_updates["return_received_date"] = received_dt
                
                # Mutual exclusivity: refund amount and rejected reason cannot both be present
                if refund_amount_val and rejected_reason_val:
                    row_errors.append("Return Refunded Amount and Rejected Reason cannot both be present on the same row")
                    row_status = "rejected"
                elif rejected_reason_val:
                    target_status = ReturnStatus.RETURN_REJECTED
                    target_updates["rejected_reason"] = rejected_reason_val
                elif refund_amount_val:
                    try:
                        refund_amt = Decimal(refund_amount_val)
                        if refund_amt <= 0:
                            row_errors.append("Refund amount must be greater than 0")
                            row_status = "rejected"
                        else:
                            # Refund ceiling check (skip when wholesale price is 0/unset — no meaningful ceiling)
                            max_allowed = return_req.allowed_refund_amount
                            if max_allowed is not None and max_allowed > 0 and refund_amt > max_allowed:
                                row_errors.append(f"Refund amount {refund_amt} exceeds maximum allowed {max_allowed} (vendor wholesale × quantity)")
                                row_status = "rejected"
                            else:
                                target_status = ReturnStatus.RETURN_REFUNDED
                                target_updates["return_refunded_amount"] = refund_amt
                    except Exception:
                        row_errors.append("Refunded amount must be a numeric value")
                        row_status = "rejected"
                elif received_date_val:
                    if received_dt is None:
                        row_errors.append("Invalid Return Received Date format")
                        row_status = "rejected"
                    else:
                        target_status = ReturnStatus.RETURN_RECEIVED
                else:
                    if return_req.status == ReturnStatus.RETURN_SENT_TO_VENDOR:
                        row_errors.append("No return outcome details (received date, refund amount, or rejected reason) were provided")
                        row_status = "rejected"
                if received_date_val and received_dt is None and row_status != "rejected":
                    row_errors.append("Invalid Return Received Date format")
                    row_status = "rejected"
                        
                # Transition / Terminal State checks
                if row_status not in ["rejected", "review_required"] and target_status:
                    current_status = return_req.status
                    status_rank = {
                        ReturnStatus.RETURN_SENT_TO_VENDOR: 1,
                        ReturnStatus.RETURN_RECEIVED: 2,
                        ReturnStatus.RETURN_REFUNDED: 3,
                        ReturnStatus.RETURN_REJECTED: 3,
                        ReturnStatus.RETURN_CLOSED: 4,
                    }
                    cur_rank = status_rank.get(current_status, 1)
                    tgt_rank = status_rank.get(target_status, 1)
                    
                    # Already closed — nothing more to do
                    if current_status == ReturnStatus.RETURN_CLOSED:
                        row_status = "skipped"
                        row_errors.append("Return is already closed")
                    elif tgt_rank < cur_rank:
                        row_errors.append(f"Cannot transition from terminal status {current_status} to {target_status}")
                        row_status = "rejected"
                    elif tgt_rank == cur_rank:
                        if target_status != current_status:
                            row_errors.append(f"Cannot transition from terminal status {current_status} to {target_status}")
                            row_status = "rejected"
                        elif current_status == ReturnStatus.RETURN_REFUNDED:
                            if "return_refunded_amount" in target_updates and target_updates["return_refunded_amount"] != return_req.return_refunded_amount:
                                row_errors.append("Cannot modify terminal return status: refund amount mismatch")
                                row_status = "rejected"
                            else:
                                row_status = "skipped"
                        elif current_status == ReturnStatus.RETURN_REJECTED:
                            if "rejected_reason" in target_updates and target_updates["rejected_reason"] != return_req.rejected_reason:
                                row_errors.append("Cannot modify terminal return status: rejected reason mismatch")
                                row_status = "rejected"
                            else:
                                row_status = "skipped"
                        elif current_status == ReturnStatus.RETURN_RECEIVED:
                            if "return_received_date" in target_updates:
                                if return_req.return_received_date and target_updates["return_received_date"].date() == return_req.return_received_date.date():
                                    row_status = "skipped"
                    
                if row_status == "applied" and target_status:
                    ops_to_execute.append({
                        "return_req": return_req,
                        "status": target_status,
                        "updates": target_updates
                    })
                    applied_count += 1
                elif row_status == "skipped":
                    skipped_count += 1
                    
            if row_status == "rejected":
                rejected_count += 1
                has_any_rejections = True
            elif row_status == "review_required":
                review_required_count += 1
                
            rows_analysis.append({
                "row_index": idx,
                "ran": ran_val,
                "status": row_status,
                "errors": row_errors
            })
            
        if has_any_rejections:
            formatted_errors = []
            formatted_review = []
            for r in rows_analysis:
                if r["status"] == "rejected":
                    formatted_errors.append({
                        "row": r["row_index"],
                        "errors": r["errors"]
                    })
                elif r["status"] == "review_required":
                    formatted_review.append({
                        "row": r["row_index"],
                        "errors": r["errors"]
                    })
            return Response({
                "errors": formatted_errors,
                "review_required": formatted_review,
            }, status=400)
            
        summary = {
            "applied": applied_count,
            "skipped": skipped_count,
            "rejected": rejected_count,
            "review_required": review_required_count
        }
        
        if not confirm:
            return Response({
                "detail": "Return CSV import preview generated. Confirm to apply.",
                "confirm_required": True,
                "summary": summary,
                "rows": rows_analysis
            })
            
        save_errors = []
        with transaction.atomic():
            for idx, op in enumerate(ops_to_execute):
                try:
                    req = op["return_req"]
                    req.status = op["status"]
                    for k, v in op["updates"].items():
                        setattr(req, k, v)
                    req.save()

                    # Auto-close: after refunded or rejected, transition to Return Closed
                    if op["status"] in [ReturnStatus.RETURN_REFUNDED, ReturnStatus.RETURN_REJECTED]:
                        req.status = ReturnStatus.RETURN_CLOSED
                        req.save()
                except Exception as e:
                    save_errors.append({"row": idx, "error": str(e)})

        # ── Audit log: record every import attempt (success or partial failure) ──
        log_vendor_id = None
        log_scope_id = None
        if ops_to_execute:
            from apps.routing.models import RoutedSuborder
            first_req = ops_to_execute[0]["return_req"]
            sub = RoutedSuborder.objects.filter(id=first_req.suborder_reference).first()
            if sub:
                log_vendor_id = sub.vendor_company_reference
                log_scope_id = sub.order.company_scope_reference
        if not log_vendor_id:
            if hasattr(user, "entity") and user.entity and user.entity.company:
                log_vendor_id = user.entity.company.id
            else:
                log_vendor_id = user.id

        VendorReturnImportLog.objects.create(
            vendor_company_reference=log_vendor_id,
            company_scope_reference=log_scope_id,
            uploaded_by=user if user.is_authenticated else None,
            csv_filename=getattr(file_obj, "name", "return_import.csv"),
            csv_content=csv_content,
            rows_applied=applied_count,
            rows_skipped=skipped_count,
            rows_rejected=rejected_count,
            rows_review_required=review_required_count,
            results_payload={
                "rows": rows_analysis,
                "summary": summary,
                "save_errors": save_errors if save_errors else None,
            }
        )

        if save_errors:
            return Response({
                "detail": "Some rows failed to save.",
                "save_errors": save_errors,
            }, status=400)

        return Response({
            "success_count": applied_count,
            "skipped_count": skipped_count,
            "rejected_count": rejected_count,
            "review_required_count": review_required_count,
            "detail": "Return import completed successfully."
        })


class BuyerShipmentSerializer(serializers.ModelSerializer):
    """Optimized read-only serializer for buyer shipment tracking."""

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        request = self.context.get("request")
        from apps.routing.buyer_view import hides_vendor_identity
        if request is None or hides_vendor_identity(request.user):
            ret.pop("vendor_name", None)  # buyers never see vendor names (TASK-052)
        return ret

    order_id = serializers.SerializerMethodField()
    buyer_order_number = serializers.SerializerMethodField()
    vendor_name = serializers.SerializerMethodField()
    order_status = serializers.SerializerMethodField()
    tracking_source_label = serializers.SerializerMethodField()
    tracking = serializers.SerializerMethodField()
    tracking_events = serializers.SerializerMethodField()

    def get_tracking(self, obj):
        from .tracking import tracking_summary
        return tracking_summary(obj)

    def get_tracking_events(self, obj):
        # The scan history is returned for one shipment, never for a whole list.
        if not self.context.get("include_tracking_events"):
            return None
        from .tracking import tracking_events
        return tracking_events(obj)

    class Meta:
        model = FulfillmentHandoff
        fields = [
            "id", "order_id", "routed_suborder_reference",
            "buyer_order_number", "vendor_name", "vendor_company_reference",
            "status", "order_status", "tracking_source", "tracking_source_label",
            "tracking", "tracking_events",
            "shipping_carrier", "tracking_number", "additional_tracking", "vendor_order_number",
            "shipped_date", "delivered_date", "easypost_tracker_id",
            "created_at", "updated_at",
        ]

    def get_order_id(self, obj):
        cache = self.context.get('_suborder_cache', {})
        sub = cache.get(obj.routed_suborder_reference)
        if sub:
            order = getattr(sub, '_prefetched_order', None) or sub.order
            return str(order.order_id or order.pk)
        try:
            from apps.routing.models import RoutedSuborder
            sub = RoutedSuborder.objects.select_related('order').filter(id=obj.routed_suborder_reference).first()
            if sub:
                return str(sub.order.order_id or sub.order.pk)
        except Exception:
            pass
        return ""

    def get_buyer_order_number(self, obj):
        cache = self.context.get('_suborder_cache', {})
        sub = cache.get(obj.routed_suborder_reference)
        if sub and isinstance(sub.routing_snapshot, dict):
            return sub.routing_snapshot.get("buyer_order_number", "")
        try:
            from apps.routing.models import RoutedSuborder
            sub = RoutedSuborder.objects.filter(id=obj.routed_suborder_reference).first()
            if sub and isinstance(sub.routing_snapshot, dict):
                return sub.routing_snapshot.get("buyer_order_number", "")
        except Exception:
            pass
        return ""

    def get_vendor_name(self, obj):
        cache = self.context.get('_vendor_cache', {})
        name = cache.get(obj.vendor_company_reference)
        if name:
            return name
        try:
            from apps.tenant.models import Company
            co = Company.objects.filter(id=obj.vendor_company_reference).values_list('name', flat=True).first()
            return co or ""
        except Exception:
            return ""

    def get_order_status(self, obj):
        status_map = {
            "received": "Processing", "processing": "Processing",
            "shipped": "Shipped", "delivered": "Delivered",
            "exception": "Exception", "closed": "Closed",
            "tracking_missing": "Processing", "tracking_invalid": "Processing",
            "review_required": "Processing", "delivery_exception": "Exception",
        }
        return status_map.get(str(obj.status).lower(), str(obj.status).capitalize())

    def get_tracking_source_label(self, obj):
        labels = {"manual_csv": "Manual Upload", "vendor_api": "Vendor API", "easypost": "Carrier Tracking"}
        return labels.get(obj.tracking_source, "")


class BuyerShipmentTrackingViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    """
    Buyer shipment tracking — dedicated B2B endpoint for querying shipment status.
    Supports filtering by status, date range, and ordering.
    Rate-limited per buyer company.
    """
    serializer_class = BuyerShipmentSerializer
    action_capability_map = {
        "list": "fulfillment.handoff.list",
        "retrieve": "fulfillment.handoff.read",
    }
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ["status", "vendor_company_reference", "tracking_source"]
    ordering_fields = ["shipped_date", "delivered_date", "updated_at", "created_at"]
    ordering = ["-updated_at"]

    def get_throttles(self):
        from config.throttling import BuyerRateThrottle
        return [BuyerRateThrottle()]

    def get_queryset(self):
        user = self.request.user
        qs = FulfillmentHandoff.objects.select_related("tracker")
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if not is_admin:
            if not user.entity or not user.entity.company:
                return qs.none()
            company = user.entity.company
            if company.company_type != "buyer":
                return qs.none()
            qs = qs.filter(company_scope_reference=company.id)

        shipped_after = self.request.query_params.get("shipped_after")
        shipped_before = self.request.query_params.get("shipped_before")
        updated_after = self.request.query_params.get("updated_after")
        if shipped_after:
            qs = qs.filter(shipped_date__gte=shipped_after)
        if shipped_before:
            qs = qs.filter(shipped_date__lte=shipped_before)
        if updated_after:
            qs = qs.filter(updated_at__gte=updated_after)
        return qs

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['_batch_preload'] = True
        ctx['include_tracking_events'] = self.action == 'retrieve'
        return ctx

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        items = page if page is not None else list(queryset[:200])
        sub_ids = [h.routed_suborder_reference for h in items]
        vendor_ids = list(set(h.vendor_company_reference for h in items))
        from apps.routing.models import RoutedSuborder
        from apps.tenant.models import Company
        subs = {s.id: s for s in RoutedSuborder.objects.select_related('order').filter(id__in=sub_ids)}
        vendors = dict(Company.objects.filter(id__in=vendor_ids).values_list('id', 'name'))
        ctx = self.get_serializer_context()
        ctx['_suborder_cache'] = subs
        ctx['_vendor_cache'] = vendors
        serializer = self.get_serializer(items, many=True, context=ctx)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)


# ─── URLs ─────────────────────────────────────────────────────────────────────

router = DefaultRouter()
router.register("handoffs", FulfillmentHandoffViewSet, basename="handoff")
router.register("buyer-shipments", BuyerShipmentTrackingViewSet, basename="buyer-shipment")
router.register("sla-evaluations", SLAEvaluationRecordViewSet, basename="sla-evaluation")
router.register("sla-policies", SLAPolicyViewSet, basename="sla-policy")
router.register("sla-overrides", SLAOverrideViewSet, basename="sla-override")
router.register("buyer-signals", BuyerUpdateSignalViewSet, basename="buyer-signal")
router.register("return-requests", ReturnRequestViewSet, basename="return-request")
router.register("return-import-logs", VendorReturnImportLogViewSet, basename="return-import-log")
router.register("shipping-import-logs", VendorShippingImportLogViewSet, basename="shipping-import-log")

from .tracking_api import CarrierTrackingViewSet, CarrierWebhookView  # noqa: E402
router.register("carrier-tracking", CarrierTrackingViewSet, basename="carrier-tracking")

urlpatterns = [
    path("", include(router.urls)),
    path("carrier-webhooks/<slug:provider>/<uuid:receiver_id>/", CarrierWebhookView.as_view(), name="carrier-webhook"),
]
