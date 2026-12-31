"""Pricing — Serializers + ViewSets + URLs"""
import json
import uuid
from decimal import Decimal

from rest_framework import mixins, serializers, viewsets, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django.urls import path, include
from django.db import transaction
from rest_framework.routers import DefaultRouter

from apps.tenant.mixins import CheckAccessMixin
from .models import (
    PricingProfile, EffectivePriceSnapshot,
    BuyerFacingPricingVisibilityEvidence, POPricingBindability,
    VendorCommissionAgreement, MapException,
    VendorRegionalShippingFee, VendorProductShippingFee, ShippingFeeSnapshot, StandardCommissionRate,
    BuyerCommissionAgreement, AgreementNoticeRecipient,
)


# ─── Serializers ──────────────────────────────────────────────────────────────

def _vendor_owned_changes_only(serializer, attrs, initial_status):
    """Rules for a non-admin caller writing an agreement or a MAP exception.

    Approval is a CIXCI admin decision: a vendor may create or edit its own record
    while it is not approved, and can never set or change the status itself.
    """
    user = getattr(serializer.context.get("request"), "user", None)
    if getattr(user, "is_cixci_admin", False):
        return attrs
    company = getattr(getattr(user, "entity", None), "company", None)
    if company is None or company.company_type != "vendor":
        raise serializers.ValidationError("Only the vendor or a CIXCI admin can change this record.")
    instance = serializer.instance
    if instance is not None and instance.status == "approved":
        raise serializers.ValidationError("An approved record can only be changed by a CIXCI admin.")
    current = instance.status if instance is not None else initial_status
    if attrs.get("status", current) != current:
        raise serializers.ValidationError({"status": "Only a CIXCI admin can change the status."})
    vendor = attrs.get("vendor_company_reference", getattr(instance, "vendor_company_reference", None))
    if vendor != company.id:
        raise serializers.ValidationError({"vendor_company_reference": "Use your own company."})
    return attrs


class MapExceptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = MapException
        fields = [
            "id", "vendor_company_reference", "product_reference", "sku",
            "buyer_company_reference", "approved_minimum_price", "start_date",
            "end_date", "status", "approval_notes", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        return _vendor_owned_changes_only(self, super().validate(attrs), "pending")

class PricingProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = PricingProfile
        fields = [
            "id", "vendor_company_reference", "buyer_company_reference",
            "channel", "status",
            "vendor_side_commission_rate", "buyer_side_commission_rate",
            "markup_rate", "currency", "rounding_rule",
            "order_bindable", "procurement_bindable",
            "effective_from", "effective_to", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class EffectivePriceSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = EffectivePriceSnapshot
        fields = [
            "id", "product_reference", "channel",
            "vendor_wholesale_price",
            "vendor_side_commission_amount", "buyer_side_commission_amount",
            "buyer_facing_price", "currency",
            "bindability_status", "procurement_bindable", "invoice_bindable",
            "valid_from", "valid_to", "is_current",
            "superseded_by_snapshot", "created_at",
        ]
        read_only_fields = ["id", "created_at"]  # immutable after creation


class BuyerVisibilityEvidenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = BuyerFacingPricingVisibilityEvidence
        fields = [
            "id", "snapshot", "buyer_reference", "channel",
            "redaction_decision", "recheck_before_display",
            "visibility_granted", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class BuyerFacingPriceSerializer(serializers.ModelSerializer):
    """
    Buyer-safe view of a price.

    Exposes only what a buyer is allowed to see: the product it belongs to, the
    channel, the price the buyer pays and its bindability. Vendor wholesale
    price, commissions and markup are never included.
    """
    product_name = serializers.SerializerMethodField()
    sku = serializers.SerializerMethodField()

    class Meta:
        model = EffectivePriceSnapshot
        fields = [
            "id", "product_reference", "product_name", "sku", "channel",
            "buyer_facing_price", "currency", "bindability_status",
            "valid_from", "is_current",
        ]
        read_only_fields = fields

    def _product(self, obj):
        products = self.context.get("bulk_products")
        if not products:
            return None
        return products.get(str(obj.product_reference))

    def get_product_name(self, obj):
        product = self._product(obj)
        return product["name"] if product else ""

    def get_sku(self, obj):
        product = self._product(obj)
        return product["sku"] if product else ""


class VendorCommissionAgreementSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorCommissionAgreement
        fields = [
            "id", "vendor_company_reference", "commission_percentage",
            "status", "approved_at", "approved_by", "created_at", "updated_at"
        ]
        # Approval time and approver are written by the approve action only.
        read_only_fields = ["id", "approved_at", "approved_by", "created_at", "updated_at"]

    def validate(self, attrs):
        return _vendor_owned_changes_only(self, super().validate(attrs), "draft")


# ─── ViewSets ─────────────────────────────────────────────────────────────────

class PricingProfileViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    queryset = PricingProfile.objects.all()
    serializer_class = PricingProfileSerializer
    action_capability_map = {
        "list": "pricing.profile.list",
        "retrieve": "pricing.profile.read",
        "create": "pricing.profile.create",
        "update": "pricing.profile.update",
        "partial_update": "pricing.profile.update",
        "destroy": "pricing.profile.delete",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company_reference", "channel", "status"]

    def get_queryset(self):
        """
        A pricing profile belongs to a vendor and a buyer — a user may only
        ever see the profiles of their own company.
        """
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return PricingProfile.objects.none()
        if getattr(user, "is_cixci_admin", False):
            return qs

        company = getattr(user, "company", None) or (
            user.entity.company if getattr(user, "entity", None) else None
        )
        if not company:
            return PricingProfile.objects.none()
        if company.company_type == "vendor":
            return qs.filter(vendor_company_reference=company.id)
        return qs.filter(buyer_company_reference=company.id)


class EffectivePriceSnapshotViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    """
    Price snapshots are READ-ONLY for all consumers.
    Pricing module creates them internally — no external creation allowed.
    """
    queryset = EffectivePriceSnapshot.objects.filter(is_current=True)
    serializer_class = EffectivePriceSnapshotSerializer
    action_capability_map = {
        "list": "pricing.snapshot.list",
        "retrieve": "pricing.snapshot.read",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["product_reference", "channel", "bindability_status"]

    def get_queryset(self):
        """
        Snapshots carry vendor wholesale price and commission amounts, so they
        are scoped to the owning vendor. Buyers read prices through the
        buyer-facing endpoint instead.
        """
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return EffectivePriceSnapshot.objects.none()
        if getattr(user, "is_cixci_admin", False):
            return qs

        company = getattr(user, "company", None) or (
            user.entity.company if getattr(user, "entity", None) else None
        )
        if not company:
            return EffectivePriceSnapshot.objects.none()
        if company.company_type == "vendor":
            return qs.filter(pricing_profile__vendor_company_reference=company.id)
        # Buyers must not read the raw snapshot stream.
        return EffectivePriceSnapshot.objects.none()

    @action(detail=False, methods=["get"])
    def for_product(self, request):
        """Get current price snapshots for a specific product across all channels."""
        product_id = request.query_params.get("product_id")
        if not product_id:
            return Response({"error": "product_id required"}, status=400)
        snapshots = self.get_queryset().filter(product_reference=product_id)
        return Response(EffectivePriceSnapshotSerializer(snapshots, many=True).data)


class BuyerFacingPriceViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    """
    Prices a buyer is allowed to see.

    A price is visible to a buyer only when a
    BuyerFacingPricingVisibilityEvidence row grants visibility for that
    buyer's company and channel. There is no fallback to catalog pricing — if
    the evidence is missing the buyer simply does not see the price.

    Only buyer-safe fields are exposed (no vendor wholesale price, no
    commission, no markup).
    """
    serializer_class = BuyerFacingPriceSerializer
    action_capability_map = {
        "list": "pricing.buyer_price.list",
        "retrieve": "pricing.buyer_price.list",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["channel", "product_reference"]
    _rows = None

    def get_queryset(self):
        user = self.request.user
        if not user or user.is_anonymous:
            return EffectivePriceSnapshot.objects.none()

        company = getattr(user, "company", None) or (
            user.entity.company if getattr(user, "entity", None) else None
        )
        if not company or company.company_type != "buyer":
            return EffectivePriceSnapshot.objects.none()

        granted_snapshot_ids = BuyerFacingPricingVisibilityEvidence.objects.filter(
            company_scope_reference=company.id,
            visibility_granted=True,
            redaction_decision="allowed",
        ).values_list("snapshot_id", flat=True)

        return EffectivePriceSnapshot.objects.filter(
            id__in=granted_snapshot_ids
        ).select_related("pricing_profile").order_by("-valid_from")

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        # Resolve the product name / SKU for the page in one query.
        product_ids = {
            str(obj.product_reference)
            for obj in (self._rows or [])
        }
        products = {}
        if product_ids:
            from apps.catalog.models import Product
            for product in Product.objects.filter(id__in=product_ids).values("id", "name", "sku"):
                products[str(product["id"])] = product
        ctx["bulk_products"] = products
        return ctx

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        self._rows = page if page is not None else list(queryset)
        serializer = self.get_serializer(self._rows, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        self._rows = list(self.get_queryset().filter(pk=kwargs.get("pk")))
        serializer = self.get_serializer(self._rows, many=True)
        if not self._rows:
            from rest_framework.exceptions import NotFound
            raise NotFound()
        return Response(serializer.data[0])


class ApprovedRecordAdminDeleteMixin:
    """An approved agreement or MAP exception is removed by a CIXCI admin only."""

    def perform_destroy(self, instance):
        if instance.status == "approved" and not getattr(self.request.user, "is_cixci_admin", False):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("An approved record can only be removed by a CIXCI admin.")
        super().perform_destroy(instance)


class VendorCommissionAgreementViewSet(ApprovedRecordAdminDeleteMixin, CheckAccessMixin, viewsets.ModelViewSet):
    queryset = VendorCommissionAgreement.objects.all()
    serializer_class = VendorCommissionAgreementSerializer
    action_capability_map = {
        "list": "pricing.agreement.list",
        "retrieve": "pricing.agreement.read",
        "create": "pricing.agreement.create",
        "update": "pricing.agreement.update",
        "partial_update": "pricing.agreement.update",
        "destroy": "pricing.agreement.delete",
        "approve": "pricing.agreement.approve",
    }

    def get_queryset(self):
        """
        A commission agreement belongs to a vendor — a buyer must never see a
        vendor's commission terms.
        """
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return VendorCommissionAgreement.objects.none()
        if getattr(user, "is_cixci_admin", False):
            return qs

        company = getattr(user, "company", None) or (
            user.entity.company if getattr(user, "entity", None) else None
        )
        if not company:
            return VendorCommissionAgreement.objects.none()
        if company.company_type == "vendor":
            return qs.filter(vendor_company_reference=company.id)
        return VendorCommissionAgreement.objects.none()

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        if not request.user.is_cixci_admin:
            return Response({"error": "Only CIXCI system admins can approve agreements."}, status=403)
        from django.utils import timezone
        agreement = self.get_object()
        agreement.status = "approved"
        agreement.approved_at = timezone.now()
        agreement.approved_by = request.user.id
        agreement.save()
        return Response(VendorCommissionAgreementSerializer(agreement).data)


class MapExceptionViewSet(ApprovedRecordAdminDeleteMixin, CheckAccessMixin, viewsets.ModelViewSet):
    queryset = MapException.objects.all()
    serializer_class = MapExceptionSerializer
    action_capability_map = {
        "list": "pricing.exception.list",
        "retrieve": "pricing.exception.read",
        "create": "pricing.exception.create",
        "update": "pricing.exception.update",
        "partial_update": "pricing.exception.update",
        "destroy": "pricing.exception.delete",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company_reference", "sku", "status"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return MapException.objects.none()
        if user.is_cixci_admin:
            return qs
        company = user.company
        if not company:
            return MapException.objects.none()
            
        if company.company_type == "vendor":
            return qs.filter(vendor_company_reference=company.id)
        else:
            return qs.filter(buyer_company_reference=company.id)


class VendorRegionalShippingFeeSerializer(serializers.ModelSerializer):
    vendor_company_reference = serializers.UUIDField(required=False)
    # By Product fees: [{"product_reference": "<id>", "fee_amount": "10.00"}]; the list replaces the saved one.
    product_fees = serializers.ListField(child=serializers.DictField(), required=False, write_only=True)

    def _clean_product_fees(self, rows, vendor_id):
        from apps.catalog.models import Product
        amount_field = serializers.DecimalField(max_digits=12, decimal_places=4, min_value=Decimal("0"))
        cleaned = {}
        for row in rows:
            try:
                product_id = uuid.UUID(str(row.get("product_reference")))
            except ValueError:
                raise serializers.ValidationError({"product_fees": "Each row needs a product."})
            if product_id in cleaned:
                raise serializers.ValidationError({"product_fees": "A product can have one shipping fee per region."})
            try:
                cleaned[product_id] = amount_field.run_validation(row.get("fee_amount"))
            except serializers.ValidationError:
                raise serializers.ValidationError({"product_fees": "Each product needs a fee of 0 or more."})
        owned = Product.objects.filter(pk__in=cleaned, vendor_company_reference=vendor_id).count()
        if owned != len(cleaned):
            raise serializers.ValidationError({"product_fees": "Select products of this Vendor only."})
        return cleaned

    def _set_product_fees(self, fee, cleaned):
        """Replace the product rows; None leaves them as they are."""
        if cleaned is None:
            return
        before = {str(row.product_reference): str(row.fee_amount) for row in fee.product_fees.all()}
        after = {str(product_id): str(amount) for product_id, amount in cleaned.items()}
        if {key: Decimal(value) for key, value in before.items()} == {key: Decimal(value) for key, value in after.items()}:
            return
        fee.product_fees.all().delete()
        VendorProductShippingFee.objects.bulk_create([
            VendorProductShippingFee(regional_fee=fee, product_reference=product_id, fee_amount=amount)
            for product_id, amount in cleaned.items()
        ])
        from apps.audit.models import AuditRecord
        actor = getattr(self.context.get("request"), "user", None)
        AuditRecord.objects.create(
            event_code="pricing.shipping_fee.product_fees_set",
            event_description=json.dumps({"region": fee.region_code, "before": before, "after": after}),
            status="success", actor_reference=getattr(actor, "id", None),
            company_scope_reference=fee.vendor_company_reference, source_module="pricing",
            source_record_type="VendorRegionalShippingFee", source_record_id=fee.id,
        )

    @transaction.atomic
    def create(self, validated_data):
        product_fees = validated_data.pop("product_fees", None)
        fee = super().create(validated_data)
        self._set_product_fees(fee, product_fees)
        return fee

    @transaction.atomic
    def update(self, instance, validated_data):
        product_fees = validated_data.pop("product_fees", None)
        fee = super().update(instance, validated_data)
        # A fee that is no longer By Product keeps no product rows.
        self._set_product_fees(fee, product_fees if fee.fee_type == "per_product" else {})
        return fee

    def to_representation(self, instance):
        data = super().to_representation(instance)
        names = self.context.setdefault("_vendor_names", {})
        vendor_id = instance.vendor_company_reference
        if vendor_id not in names:
            from apps.tenant.models import Company
            vendor = Company.objects.filter(pk=vendor_id).only("name", "display_name").first()
            names[vendor_id] = (vendor.display_name or vendor.name) if vendor else ""
        data["vendor_name"] = names[vendor_id]
        rows = list(instance.product_fees.all())
        products = {}
        if rows:
            from apps.catalog.models import Product
            products = {product.id: product for product in Product.objects.filter(
                pk__in=[row.product_reference for row in rows]).only("id", "sku", "name")}
        data["product_fees"] = sorted(({
            "product_reference": str(row.product_reference), "fee_amount": str(row.fee_amount),
            "sku": getattr(products.get(row.product_reference), "sku", ""),
            "name": getattr(products.get(row.product_reference), "name", ""),
        } for row in rows), key=lambda row: (row["sku"], row["product_reference"]))
        return data

    def validate(self, attrs):
        from apps.tenant.models import Company, OperatingRegion
        from apps.tenant.services import check_access
        from django.utils import timezone
        from django.db.models import Q
        actor = self.context["request"].user
        admin = check_access(actor, "pricing.shipping_fee.update").reason == "cixci_admin"
        company = getattr(actor, "company", None)
        previous = self.instance
        vendor_id = attrs.get("vendor_company_reference", previous.vendor_company_reference if previous else None)
        if not admin:
            if not company or company.company_type != "vendor":
                raise serializers.ValidationError("Only an authorized Vendor or CIXCI Admin can configure regional fees.")
            if vendor_id and str(vendor_id) != str(company.id):
                raise serializers.ValidationError({"vendor_company_reference": "A Vendor can only configure its own fees."})
            attrs["vendor_company_reference"] = vendor_id = company.id
        if not Company.objects.filter(pk=vendor_id, company_type="vendor").exists():
            raise serializers.ValidationError({"vendor_company_reference": "Select an existing Vendor company."})
        if previous and vendor_id != previous.vendor_company_reference:
            raise serializers.ValidationError({"vendor_company_reference": "Fee ownership is immutable."})
        code = attrs.get("region_code", previous.region_code if previous else None)
        if not OperatingRegion.objects.filter(code=code, is_active=True).exists():
            raise serializers.ValidationError({"region_code": "Select an active canonical Operating Region."})
        if previous is None and not attrs.get("currency"):
            raise serializers.ValidationError({"currency": "Declare the approved fee currency explicitly; no currency is inferred."})
        if attrs.get("fee_amount", previous.fee_amount if previous else 0) < 0:
            raise serializers.ValidationError({"fee_amount": "Fee cannot be negative."})
        starts = attrs.get("effective_from", previous.effective_from if previous else timezone.now())
        ends = attrs.get("effective_to", previous.effective_to if previous else None)
        if ends and ends <= starts:
            raise serializers.ValidationError({"effective_to": "The effective end must follow the start."})
        if attrs.get("status", previous.status if previous else "draft") == "active":
            others = VendorRegionalShippingFee.objects.filter(vendor_company_reference=vendor_id, region_code=code, status="active")
            if previous:
                others = others.exclude(pk=previous.pk)
            others = others.filter(Q(effective_to__isnull=True) | Q(effective_to__gt=starts))
            if ends:
                others = others.filter(effective_from__lt=ends)
            if others.exists():
                raise serializers.ValidationError({"effective_from": "Another active fee overlaps this effective period; retire or end it explicitly."})
        fee_type = attrs.get("fee_type", previous.fee_type if previous else "flat")
        if "product_fees" in attrs:
            if fee_type != "per_product" and attrs["product_fees"]:
                raise serializers.ValidationError({"product_fees": "Product fees belong to a By Product shipping fee."})
            attrs["product_fees"] = self._clean_product_fees(attrs["product_fees"], vendor_id)
        return attrs

    class Meta:
        model = VendorRegionalShippingFee
        fields = [
            "id", "vendor_company_reference", "region_code",
            "fee_amount", "currency", "fee_type", "status",
            "effective_from", "effective_to", "superseded_by", "product_fees",
            "created_by", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]


class ShippingFeeSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShippingFeeSnapshot
        fields = [
            "id", "source_fee", "vendor_company_reference", "region_code",
            "fee_amount", "fee_type", "currency",
            "order_reference", "routed_suborder_reference",
            "applied_amount", "created_at",
        ]
        read_only_fields = fields


class VendorRegionalShippingFeeViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    """
    CRUD for per-vendor per-region shipping fee configuration.
    Vendor sees own fees, CIXCI admin sees all.
    """
    queryset = VendorRegionalShippingFee.objects.prefetch_related("product_fees").order_by("-created_at")
    serializer_class = VendorRegionalShippingFeeSerializer
    action_capability_map = {
        "list": "pricing.shipping_fee.list",
        "retrieve": "pricing.shipping_fee.read",
        "create": "pricing.shipping_fee.create",
        "update": "pricing.shipping_fee.update",
        "partial_update": "pricing.shipping_fee.update",
        "destroy": "pricing.shipping_fee.delete",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company_reference", "region_code", "status"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return VendorRegionalShippingFee.objects.none()
        if getattr(user, "is_cixci_admin", False):
            return qs
        company = getattr(user, "company", None) or (
            user.entity.company if getattr(user, "entity", None) else None
        )
        if not company:
            return VendorRegionalShippingFee.objects.none()
        if company.company_type == "vendor":
            return qs.filter(vendor_company_reference=company.id)
        return VendorRegionalShippingFee.objects.none()

    def _validate_region(self, serializer):
        """
        Hard server-side check: vendor can only create/update shipping fees
        for regions in their approved_regions list.  Admins bypass.
        """
        if getattr(self.request.user, "is_cixci_admin", False) or serializer.validated_data.get("status", getattr(serializer.instance, "status", "draft")) != "active":
            return
        region_code = serializer.validated_data.get(
            "region_code",
            getattr(serializer.instance, "region_code", None) if serializer.instance else None,
        )
        if not region_code:
            return
        vendor_id = serializer.validated_data.get(
            "vendor_company_reference",
            getattr(serializer.instance, "vendor_company_reference", None) if serializer.instance else None,
        )
        if not vendor_id:
            return
        from apps.tenant.models import Company
        vendor = Company.objects.filter(id=vendor_id).first()
        if vendor:
            approved = vendor.approved_regions or []
            if region_code not in approved:
                from rest_framework.exceptions import ValidationError
                raise ValidationError(
                    {"region_code": f"Vendor is not approved for region '{region_code}'. "
                     f"Approved regions: {approved}"}
                )

    @transaction.atomic
    def perform_create(self, serializer):
        self._validate_region(serializer)
        serializer.save(created_by=self.request.user.id)
        from apps.tenant.regional_visibility import invalidate_regional_projections
        invalidate_regional_projections()

    @transaction.atomic
    def perform_update(self, serializer):
        self._validate_region(serializer)
        serializer.save(created_by=self.request.user.id)
        from apps.tenant.regional_visibility import invalidate_regional_projections
        invalidate_regional_projections()

    def perform_destroy(self, instance):
        raise serializers.ValidationError("Retire regional fees instead of deleting commercial history.")


class ShippingFeeSnapshotViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    """
    Read-only access to shipping fee snapshots.
    Snapshots are created by the pricing service at order time.
    """
    queryset = ShippingFeeSnapshot.objects.all()
    serializer_class = ShippingFeeSnapshotSerializer
    action_capability_map = {
        "list": "pricing.shipping_fee_snapshot.list",
        "retrieve": "pricing.shipping_fee_snapshot.read",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company_reference", "order_reference", "region_code"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return ShippingFeeSnapshot.objects.none()
        if getattr(user, "is_cixci_admin", False):
            return qs
        company = getattr(user, "company", None) or (
            user.entity.company if getattr(user, "entity", None) else None
        )
        if not company:
            return ShippingFeeSnapshot.objects.none()
        if company.company_type == "vendor":
            return qs.filter(vendor_company_reference=company.id)
        if company.company_type == "buyer" and user.entity:
            from apps.routing.models import Order
            orders = Order.objects.filter(company_scope_reference=company.id, buyer_entity_reference=user.entity_id)
            return qs.filter(order_reference__in=orders.values("id"))
        return ShippingFeeSnapshot.objects.none()


# ─── URLs ─────────────────────────────────────────────────────────────────────


# ─── Standard Buyer Commission rate (CIXCI admin) ─────────────────────────────

class StandardCommissionRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = StandardCommissionRate
        fields = ["id", "percentage", "effective_from", "note", "created_by", "created_at"]
        read_only_fields = ["id", "created_by", "created_at"]

    def validate_percentage(self, value):
        if value < 0 or value >= 100:
            raise serializers.ValidationError("Enter a percentage from 0 up to, but not including, 100.")
        return value

    def validate_effective_from(self, value):
        from datetime import timedelta
        from django.utils import timezone
        # A rate cannot be made to apply in the past: prices already shown and charged stay as they were.
        if value < timezone.now() - timedelta(minutes=5):
            raise serializers.ValidationError("The start time cannot be in the past.")
        return value


class StandardCommissionRateViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """The Standard Buyer Commission rate and its history. CIXCI admins only; rows are never edited or deleted."""
    serializer_class = StandardCommissionRateSerializer
    queryset = StandardCommissionRate.objects.all()
    pagination_class = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not getattr(request.user, "is_cixci_admin", False):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Only CIXCI admins can see or change the Standard Buyer Commission rate.")

    def list(self, request, *args, **kwargs):
        from .services import STANDARD_BUYER_COMMISSION_PERCENTAGE, standard_buyer_commission_percentage, reset_standard_rate_cache
        reset_standard_rate_cache()
        return Response({
            "current_percentage": str(standard_buyer_commission_percentage()),
            "default_percentage": str(STANDARD_BUYER_COMMISSION_PERCENTAGE),
            "history": self.get_serializer(self.get_queryset(), many=True).data,
        })

    def perform_create(self, serializer):
        from django.utils import timezone
        from .services import standard_buyer_commission_percentage, reset_standard_rate_cache
        reset_standard_rate_cache()
        before = standard_buyer_commission_percentage()
        rate = serializer.save(created_by=self.request.user.id,
                               effective_from=serializer.validated_data.get("effective_from") or timezone.now())
        import uuid
        from apps.audit.models import AuditRecord
        company_id = getattr(getattr(self.request.user, "entity", None), "company_id", None)
        AuditRecord.objects.create(
            event_code="pricing.standard_commission_rate.set",
            event_description=(f"Standard Buyer Commission set to {rate.percentage}% of MSRP from {rate.effective_from.isoformat()} "
                               f"(rate in force before: {before}%). Note: {rate.note or '-'}"),
            status="success", actor_reference=self.request.user.id, company_scope_reference=company_id or uuid.UUID(int=0),
            source_module="pricing", source_record_type="StandardCommissionRate", source_record_id=rate.id)


# ─── Custom Buyer Commission agreements ───────────────────────────────────────

class BuyerCommissionAgreementSerializer(serializers.ModelSerializer):
    buyer_company_name = serializers.SerializerMethodField()
    in_force = serializers.SerializerMethodField()
    days_left = serializers.SerializerMethodField()

    class Meta:
        model = BuyerCommissionAgreement
        fields = [
            "id", "buyer_company_reference", "buyer_company_name", "commission_percentage", "start_date", "end_date",
            "status", "note", "in_force", "days_left", "approved_at", "approved_by", "created_by",
            "expiry_notice_sent_at", "created_at", "updated_at",
        ]
        # The status moves only through the approve, reject and terminate actions.
        read_only_fields = ["id", "status", "approved_at", "approved_by", "created_by", "expiry_notice_sent_at",
                            "created_at", "updated_at"]

    def _today(self):
        from .services import eastern_today
        if "today" not in self.context:
            self.context["today"] = eastern_today()
        return self.context["today"]

    def get_buyer_company_name(self, obj):
        names = self.context.setdefault("company_names", {})
        if obj.buyer_company_reference not in names:
            from apps.tenant.models import Company
            names[obj.buyer_company_reference] = (
                Company.objects.filter(pk=obj.buyer_company_reference).values_list("name", flat=True).first() or "")
        return names[obj.buyer_company_reference]

    def get_in_force(self, obj):
        return obj.status == "approved" and obj.start_date <= self._today() <= obj.end_date

    def get_days_left(self, obj):
        """Days until the end date while the agreement is approved and not over; otherwise null."""
        if obj.status != "approved" or obj.end_date < self._today():
            return None
        return (obj.end_date - self._today()).days

    def validate_commission_percentage(self, value):
        if value < 0 or value >= 100:
            raise serializers.ValidationError("Enter a percentage from 0 up to, but not including, 100.")
        return value

    def validate(self, attrs):
        from apps.tenant.models import Company
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError({"end_date": "End Date cannot be earlier than the Start Date."})
        if not Company.objects.filter(pk=attrs["buyer_company_reference"], company_type="buyer").exists():
            raise serializers.ValidationError({"buyer_company_reference": "Select an existing Buyer company."})
        return attrs


def _require_cixci_admin(request, what):
    if not getattr(request.user, "is_cixci_admin", False):
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied(f"Only CIXCI admins can {what}.")


class BuyerCommissionAgreementViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin,
                                      viewsets.GenericViewSet):
    """Custom Buyer Commission agreements. CIXCI admins manage them; a buyer reads its own company's.

    An agreement is never edited or deleted: it is approved or rejected, renewed by a
    new agreement, or ended early with terminate.
    """
    serializer_class = BuyerCommissionAgreementSerializer
    queryset = BuyerCommissionAgreement.objects.all()
    pagination_class = None
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["buyer_company_reference", "status"]

    def get_queryset(self):
        user = self.request.user
        if not user or user.is_anonymous:
            return BuyerCommissionAgreement.objects.none()
        qs = BuyerCommissionAgreement.objects.all()
        if getattr(user, "is_cixci_admin", False):
            return qs
        company = user.entity.company if getattr(user, "entity", None) else None
        if company is None or company.company_type != "buyer":
            # A vendor never sees a buyer's commission terms.
            return BuyerCommissionAgreement.objects.none()
        # The buyer sees what was agreed with it, not CIXCI's unapproved drafts.
        return qs.filter(buyer_company_reference=company.id, status__in=("approved", "terminated"))

    def create(self, request, *args, **kwargs):
        _require_cixci_admin(request, "create a buyer commission agreement")
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        from .agreements import audit_agreement
        with transaction.atomic():
            agreement = serializer.save(created_by=self.request.user.id, status="pending_approval")
            audit_agreement(agreement, "created",
                f"Buyer commission agreement created for approval: {agreement.commission_percentage}% of MSRP, "
                f"{agreement.start_date.isoformat()} to {agreement.end_date.isoformat()}. Note: {agreement.note or '-'}",
                self.request.user.id)

    @action(detail=False, methods=["get"])
    def buyers(self, request):
        """Buyer companies an agreement can be made for, with their Pricing Mode. CIXCI admins only."""
        _require_cixci_admin(request, "list buyers for an agreement")
        from apps.tenant.models import Company
        buyers = Company.objects.filter(company_type="buyer").order_by("name").values(
            "id", "name", "status", "buyer_pricing_mode", "commission_percentage")
        return Response({"buyers": [{**row, "id": str(row["id"]), "commission_percentage": str(row["commission_percentage"])
                                     if row["commission_percentage"] is not None else None} for row in buyers]})

    def _decide(self, request, new_status, allowed_from, event, description):
        _require_cixci_admin(request, "approve, reject or terminate a buyer commission agreement")
        from django.utils import timezone
        from .agreements import audit_agreement
        with transaction.atomic():
            agreement = BuyerCommissionAgreement.objects.select_for_update().filter(pk=self.kwargs["pk"]).first()
            if agreement is None:
                return Response({"detail": "Not found."}, status=404)
            if agreement.status not in allowed_from:
                return Response({"error": f"An agreement that is {agreement.get_status_display()} cannot be {description}."}, status=400)
            if new_status == "approved":
                from .services import eastern_today
                if agreement.end_date < eastern_today():
                    return Response({"error": "This agreement's end date has passed. Add a new agreement instead."}, status=400)
                overlap = BuyerCommissionAgreement.objects.filter(
                    buyer_company_reference=agreement.buyer_company_reference, status="approved",
                    start_date__lte=agreement.end_date, end_date__gte=agreement.start_date).exclude(pk=agreement.pk).first()
                if overlap is not None:
                    return Response({"error": (
                        f"Another approved agreement for this buyer covers {overlap.start_date.isoformat()} to "
                        f"{overlap.end_date.isoformat()}. Terminate it or choose dates that do not overlap.")}, status=400)
                agreement.approved_at = timezone.now()
                agreement.approved_by = request.user.id
            agreement.status = new_status
            agreement.save()
            reason = str(request.data.get("note") or "").strip()
            audit_agreement(agreement, event,
                f"Buyer commission agreement {agreement.id} {description}: {agreement.commission_percentage}% of MSRP, "
                f"{agreement.start_date.isoformat()} to {agreement.end_date.isoformat()}." + (f" Note: {reason}" if reason else ""),
                request.user.id)
        return Response(self.get_serializer(agreement).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._decide(request, "approved", ("draft", "pending_approval"), "approved", "approved")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._decide(request, "rejected", ("draft", "pending_approval"), "rejected", "rejected")

    @action(detail=True, methods=["post"])
    def terminate(self, request, pk=None):
        return self._decide(request, "terminated", ("approved",), "terminated", "terminated")


class AgreementNoticeRecipientsView(viewsets.ViewSet):
    """The CIXCI admins who receive agreement notices. GET the list, PUT {"user_ids": [...]} to replace it."""

    def _state(self):
        from apps.tenant.models import User
        chosen = set(AgreementNoticeRecipient.objects.values_list("user_id", flat=True))
        admins = User.objects.filter(is_cixci_admin=True, is_active=True).order_by("email")
        return {
            "user_ids": [str(user.pk) for user in admins if user.pk in chosen],
            "admins": [{"id": str(user.pk), "email": user.email, "name": user.full_name} for user in admins],
            "notice_days": 60,
            # Nobody chosen: every active CIXCI admin is told, so a notice is never lost.
            "sends_to_all_admins": not any(user.pk in chosen for user in admins),
        }

    def list(self, request):
        _require_cixci_admin(request, "see the agreement notice recipients")
        return Response(self._state())

    def put(self, request):
        _require_cixci_admin(request, "change the agreement notice recipients")
        import uuid
        from apps.audit.models import AuditRecord
        from apps.tenant.models import User
        raw = request.data.get("user_ids")
        if not isinstance(raw, list):
            return Response({"user_ids": "Send a list of CIXCI admin user ids."}, status=400)
        try:
            wanted = {uuid.UUID(str(value)) for value in raw}
        except ValueError:
            return Response({"user_ids": "Send a list of CIXCI admin user ids."}, status=400)
        admins = dict(User.objects.filter(pk__in=wanted, is_cixci_admin=True, is_active=True).values_list("pk", "email"))
        if set(admins) != wanted:
            return Response({"user_ids": "Every recipient must be an active CIXCI admin."}, status=400)
        with transaction.atomic():
            AgreementNoticeRecipient.objects.exclude(user_id__in=wanted).delete()
            existing = set(AgreementNoticeRecipient.objects.values_list("user_id", flat=True))
            AgreementNoticeRecipient.objects.bulk_create(
                [AgreementNoticeRecipient(user_id=user_id, added_by=request.user.id) for user_id in wanted - existing])
            company_id = getattr(getattr(request.user, "entity", None), "company_id", None)
            AuditRecord.objects.create(
                event_code="pricing.agreement_notice_recipients.set",
                event_description=("Agreement notice recipients set to: " + (", ".join(sorted(admins.values())) or "all CIXCI admins (none chosen)")),
                status="success", actor_reference=request.user.id, company_scope_reference=company_id or uuid.UUID(int=0),
                source_module="pricing", source_record_type="AgreementNoticeRecipient")
        return Response(self._state())


router = DefaultRouter()
router.register("buyer-agreements", BuyerCommissionAgreementViewSet, basename="buyer-agreement")
router.register("profiles", PricingProfileViewSet, basename="pricing-profile")
router.register("standard-commission-rates", StandardCommissionRateViewSet, basename="standard-commission-rate")
router.register("snapshots", EffectivePriceSnapshotViewSet, basename="price-snapshot")
router.register("buyer-prices", BuyerFacingPriceViewSet, basename="buyer-facing-price")
router.register("agreements", VendorCommissionAgreementViewSet, basename="vendor-agreement")
router.register("exceptions", MapExceptionViewSet, basename="map-exception")
router.register("shipping-fees", VendorRegionalShippingFeeViewSet, basename="shipping-fee")
router.register("shipping-fee-snapshots", ShippingFeeSnapshotViewSet, basename="shipping-fee-snapshot")

urlpatterns = [
    path("agreement-notice-recipients/", AgreementNoticeRecipientsView.as_view({"get": "list", "put": "put"}),
         name="agreement-notice-recipients"),
    path("", include(router.urls)),
]

