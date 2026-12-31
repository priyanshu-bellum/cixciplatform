"""
Pricing — Models

Architecture rules (spec.md):
- Pricing is the SOLE owner of all commercial interpretation, calculations,
  snapshots, and pricing events. No other module may recalculate or override.
- Commission has TWO separate components: vendor_side and buyer_side (never collapsed).
- PricingChannel is a first-class dimension on every result/snapshot/event (8 values).
- BuyerFacingPricingVisibilityEvidence required before any buyer-facing price display.
- PO pricing bindability is explicit: procurement-bindable, invoice-bindable, requote-required.
- Return/refund adjustment pricing is a separate evidence surface.
"""
import uuid
from django.db import models
from django.utils import timezone


class PricingChannel(models.TextChoices):
    ONLINE_DTC = "online_dtc", "Online / Direct-to-Consumer"
    BULK_PO = "bulk_po", "Bulk Purchase Order"
    OWNED_CHANNEL = "owned_channel", "Owned Channel / Kaseory"
    BUYER_STOREFRONT = "buyer_storefront", "Buyer Storefront"
    MARKETPLACE = "marketplace", "Marketplace (placeholder)"
    RETAIL_POS = "retail_pos", "Retail POS (placeholder)"
    PROMOTIONAL = "promotional", "Promotional Campaign (placeholder)"
    BUYER_CONTRACT = "buyer_contract", "Buyer-Specific Contract (placeholder)"


class PricingProfileStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    SUPERSEDED = "superseded", "Superseded"
    RETIRED = "retired", "Retired"


class SnapshotBindability(models.TextChoices):
    ORDER_BINDABLE = "order_bindable", "Order Bindable"
    PROCUREMENT_BINDABLE = "procurement_bindable", "Procurement Bindable"
    INVOICE_BINDABLE = "invoice_bindable", "Invoice Bindable"
    EXPORT_BINDABLE = "export_bindable", "Export Bindable"
    NOT_BINDABLE = "not_bindable", "Not Bindable"
    REQUOTE_REQUIRED = "requote_required", "Requote Required"
    EXPIRED = "expired", "Expired"
    SUPERSEDED = "superseded", "Superseded"


# ─── Pricing Profile ──────────────────────────────────────────────────────────

class PricingProfile(models.Model):
    """
    Rules framework for a vendor/buyer relationship on a specific channel.
    Pricing owns interpretation; other modules consume snapshots.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company_reference = models.UUIDField(db_index=True)
    buyer_company_reference = models.UUIDField(null=True, blank=True, db_index=True,
        help_text="Null = platform-default profile for this vendor")
    channel = models.CharField(max_length=30, choices=PricingChannel.choices, db_index=True)
    status = models.CharField(max_length=20, choices=PricingProfileStatus.choices, default=PricingProfileStatus.DRAFT)

    # Commission — ALWAYS two separate components (spec rule: never collapse)
    vendor_side_commission_rate = models.DecimalField(
        max_digits=6, decimal_places=4, null=True, blank=True,
        help_text="e.g. 0.0700 = 7%. Configurable default — not a hard-coded rule."
    )
    buyer_side_commission_rate = models.DecimalField(
        max_digits=6, decimal_places=4, null=True, blank=True,
        help_text="e.g. 0.0700 = 7%. Configurable default — not a hard-coded rule."
    )

    # Base rules
    markup_rate = models.DecimalField(max_digits=6, decimal_places=4, null=True, blank=True)
    currency = models.CharField(max_length=3, default="USD")
    rounding_rule = models.CharField(max_length=30, default="round_half_up")

    # Bindability config
    order_bindable = models.BooleanField(default=True)
    procurement_bindable = models.BooleanField(default=False)

    effective_from = models.DateTimeField(default=timezone.now)
    effective_to = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pricing_profile"
        indexes = [
            models.Index(fields=["vendor_company_reference", "channel", "status"]),
        ]


# ─── Effective Price Snapshot ─────────────────────────────────────────────────

class EffectivePriceSnapshot(models.Model):
    """
    Immutable snapshot of a calculated price at a point in time.
    Consuming modules (Order Routing, Invoice, Procurement) store the snapshot ID —
    they NEVER recalculate or re-interpret the price.

    Append-only: corrections produce a new snapshot (supersession), not a mutation.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pricing_profile = models.ForeignKey(PricingProfile, on_delete=models.PROTECT, related_name="snapshots")
    product_reference = models.UUIDField(db_index=True)
    channel = models.CharField(max_length=30, choices=PricingChannel.choices, db_index=True)

    # Calculated values (set at creation; never changed)
    vendor_wholesale_price = models.DecimalField(max_digits=12, decimal_places=4)
    vendor_side_commission_amount = models.DecimalField(max_digits=12, decimal_places=4)
    buyer_side_commission_amount = models.DecimalField(max_digits=12, decimal_places=4)
    buyer_facing_price = models.DecimalField(max_digits=12, decimal_places=4)
    currency = models.CharField(max_length=3, default="USD")

    # Auditing parameters
    buyer_pricing_mode = models.CharField(max_length=50, blank=True, null=True)
    buyer_commission_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=14.00)
    vendor_commission_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)

    # Bindability
    bindability_status = models.CharField(max_length=30, choices=SnapshotBindability.choices)
    procurement_bindable = models.BooleanField(default=False)
    invoice_bindable = models.BooleanField(default=False)

    # Validity
    valid_from = models.DateTimeField(default=timezone.now)
    valid_to = models.DateTimeField(null=True, blank=True)
    is_current = models.BooleanField(default=True, db_index=True)

    # Supersession chain
    superseded_by_snapshot = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="supersedes"
    )

    # Version hash for integrity
    snapshot_hash = models.CharField(max_length=512, blank=True)

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "pricing_effective_price_snapshot"
        indexes = [
            models.Index(fields=["product_reference", "channel", "is_current"]),
            models.Index(fields=["bindability_status"]),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("EffectivePriceSnapshot is immutable. Create a new snapshot for corrections.")
        super().save(*args, **kwargs)


# ─── Buyer-Facing Pricing Visibility Evidence ─────────────────────────────────

class BuyerFacingPricingVisibilityEvidence(models.Model):
    """
    Required before any buyer-facing price display or export.
    Validates tenant scope, channel eligibility, product-channel flag,
    redaction decision, and recheck-before-display flag.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    snapshot = models.ForeignKey(EffectivePriceSnapshot, on_delete=models.PROTECT)
    buyer_reference = models.UUIDField(db_index=True)
    company_scope_reference = models.UUIDField(db_index=True)
    channel = models.CharField(max_length=30, choices=PricingChannel.choices)

    # Validation state
    tenant_scope_version = models.CharField(max_length=100, blank=True)
    channel_eligibility_reference = models.UUIDField(null=True, blank=True)
    product_channel_flag_version = models.CharField(max_length=100, blank=True)
    redaction_decision = models.CharField(max_length=30, default="allowed",
        help_text="allowed | redacted | blocked")
    recheck_before_display = models.BooleanField(default=False)
    visibility_granted = models.BooleanField(default=False)

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "pricing_visibility_evidence"
        indexes = [models.Index(fields=["buyer_reference", "channel", "visibility_granted"])]


# ─── PO Pricing Bindability ───────────────────────────────────────────────────

class POPricingBindability(models.Model):
    """
    Explicit model tracking PO-level pricing bindability.
    Procurement consumes this — never recalculates.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    snapshot = models.ForeignKey(EffectivePriceSnapshot, on_delete=models.PROTECT)
    purchase_order_reference = models.UUIDField(db_index=True)
    procurement_bindable_status = models.CharField(max_length=30, choices=SnapshotBindability.choices)
    invoice_bindable_status = models.CharField(max_length=30, choices=SnapshotBindability.choices)
    requote_required = models.BooleanField(default=False)
    requote_reason = models.TextField(blank=True)
    accepted_price_variance_reference = models.UUIDField(null=True, blank=True)
    pricing_evidence_reference = models.UUIDField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "pricing_po_bindability"


# ─── Return / Refund Adjustment Pricing Evidence ──────────────────────────────

class ReturnAdjustmentPricingEvidence(models.Model):
    """
    Separate evidence surface for return/refund pricing adjustments.
    References original transaction snapshot — never re-derives it.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    return_reference = models.UUIDField(db_index=True)
    original_snapshot = models.ForeignKey(
        EffectivePriceSnapshot, on_delete=models.PROTECT, related_name="return_adjustments"
    )
    adjustment_amount = models.DecimalField(max_digits=12, decimal_places=4)
    adjustment_currency = models.CharField(max_length=3, default="USD")
    adjustment_reason = models.CharField(max_length=200)
    line_disposition = models.CharField(max_length=50, blank=True,
        help_text="e.g. full_refund, partial_refund, restocking_fee, no_refund")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "pricing_return_adjustment_evidence"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("ReturnAdjustmentPricingEvidence is append-only.")
        super().save(*args, **kwargs)


class AgreementStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_APPROVAL = "pending_approval", "Pending Approval"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    TERMINATED = "terminated", "Terminated"


class VendorCommissionAgreement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company_reference = models.UUIDField(db_index=True, help_text="Tenant Company vendor ID")
    commission_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    status = models.CharField(max_length=30, choices=AgreementStatus.choices, default=AgreementStatus.DRAFT)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.UUIDField(null=True, blank=True, help_text="User ID of the CIXCI admin who approved the agreement")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pricing_vendor_commission_agreement"

    def __str__(self):
        return f"Agreement({self.vendor_company_reference}: {self.commission_percentage}% - {self.status})"


from django.core.exceptions import ValidationError

class MapExceptionStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class MapException(models.Model):
    """
    Vendor-specific, product/SKU-specific, buyer-specific (optional) MAP exceptions.
    Approved by CIXCI Admins.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company_reference = models.UUIDField(db_index=True, help_text="Tenant Company vendor ID")
    product_reference = models.UUIDField(db_index=True, null=True, blank=True, help_text="Optional catalog product reference")
    sku = models.CharField(max_length=255, db_index=True)
    buyer_company_reference = models.UUIDField(db_index=True, null=True, blank=True, help_text="Optional buyer company reference (null = applies to all)")
    approved_minimum_price = models.DecimalField(max_digits=12, decimal_places=4)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=30, choices=MapExceptionStatus.choices, default=MapExceptionStatus.PENDING)
    approval_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pricing_map_exception"
        indexes = [
            models.Index(fields=["vendor_company_reference", "sku", "status"]),
            models.Index(fields=["buyer_company_reference", "status"]),
        ]

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValidationError({"end_date": "End Date cannot be earlier than the Start Date."})
        if self.approved_minimum_price is not None and self.approved_minimum_price <= 0:
            raise ValidationError({"approved_minimum_price": "Approved minimum price must be greater than 0."})

    def save(self, *args, **kwargs):
        self.full_clean()
        is_new = self._state.adding
        old_status = None
        old_price = None
        if not is_new:
            try:
                old_self = MapException.objects.get(pk=self.pk)
                old_status = old_self.status
                old_price = old_self.approved_minimum_price
            except MapException.DoesNotExist:
                pass

        super().save(*args, **kwargs)

        # Log to AuditRecord
        from apps.audit.models import AuditRecord, RetentionClass, RedactionClass, AccessClass
        event_code = "pricing.map_exception.created" if is_new else "pricing.map_exception.updated"
        description = f"MAP exception created for SKU={self.sku}, Vendor={self.vendor_company_reference}, Buyer={self.buyer_company_reference}, Price={self.approved_minimum_price}, Status={self.status}"
        if not is_new:
            description = f"MAP exception updated for SKU={self.sku}. Status changed from {old_status} to {self.status}. Price changed from {old_price} to {self.approved_minimum_price}."

        AuditRecord.objects.create(
            event_code=event_code,
            event_description=description,
            status="success",
            actor_reference=None,
            company_scope_reference=self.vendor_company_reference,
            source_module="pricing",
            source_record_type="MapException",
            source_record_id=self.id,
            retention_class=RetentionClass.STANDARD,
            redaction_class=RedactionClass.INTERNAL_OPS,
            access_class=AccessClass.INTERNAL_OPS,
        )

    def __str__(self):
        return f"MapException({self.sku}: {self.approved_minimum_price} - {self.status})"


# ─── Shipping Fee Type ───────────────────────────────────────────────────────

class ShippingFeeType(models.TextChoices):
    FLAT = "flat", "Flat Rate"
    PER_UNIT = "per_unit", "Per Unit"
    PERCENTAGE = "percentage", "Percentage of Order"
    # fee_amount is the fee of every product without a row of its own (BR-REG-002).
    PER_PRODUCT = "per_product", "By Product"


class ShippingFeeStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    SUPERSEDED = "superseded", "Superseded"
    RETIRED = "retired", "Retired"


# ─── Vendor Regional Shipping Fee ────────────────────────────────────────────

class VendorRegionalShippingFee(models.Model):
    """
    Per-vendor, per-region shipping fee configuration.
    Pricing owns all commercial interpretation — other modules consume snapshots.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company_reference = models.UUIDField(db_index=True)
    region_code = models.CharField(max_length=50, db_index=True)
    fee_amount = models.DecimalField(max_digits=12, decimal_places=4)
    currency = models.CharField(max_length=3, default="USD")
    fee_type = models.CharField(max_length=30, choices=ShippingFeeType.choices, default=ShippingFeeType.FLAT)
    status = models.CharField(max_length=20, choices=ShippingFeeStatus.choices, default=ShippingFeeStatus.DRAFT)
    effective_from = models.DateTimeField(default=timezone.now)
    effective_to = models.DateTimeField(null=True, blank=True)
    superseded_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="supersedes"
    )
    created_by = models.UUIDField(null=True, blank=True, help_text="Actor reference")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pricing_vendor_regional_shipping_fee"
        indexes = [
            models.Index(fields=["vendor_company_reference", "region_code", "status"]),
        ]

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        super().save(*args, **kwargs)

        from apps.audit.models import AuditRecord, RetentionClass, RedactionClass, AccessClass
        event_code = "pricing.shipping_fee.created" if is_new else "pricing.shipping_fee.updated"
        description = (
            f"Shipping fee {'created' if is_new else 'updated'} for vendor={self.vendor_company_reference}, "
            f"region={self.region_code}, amount={self.fee_amount}, type={self.fee_type}, status={self.status}"
        )
        AuditRecord.objects.create(
            event_code=event_code,
            event_description=description,
            status="success",
            actor_reference=self.created_by,
            company_scope_reference=self.vendor_company_reference,
            source_module="pricing",
            source_record_type="VendorRegionalShippingFee",
            source_record_id=self.id,
            retention_class=RetentionClass.STANDARD,
            redaction_class=RedactionClass.INTERNAL_OPS,
            access_class=AccessClass.INTERNAL_OPS,
        )

    def __str__(self):
        return f"ShippingFee({self.vendor_company_reference}: {self.region_code} {self.fee_amount} {self.currency})"


class VendorProductShippingFee(models.Model):
    """
    One product's shipping fee inside a By Product regional fee: a speaker costs more to
    ship to a region than a screen protector. Products without a row use the regional
    fee's own amount.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    regional_fee = models.ForeignKey(
        VendorRegionalShippingFee, on_delete=models.CASCADE, related_name="product_fees"
    )
    product_reference = models.UUIDField(db_index=True)
    fee_amount = models.DecimalField(max_digits=12, decimal_places=4)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "pricing_vendor_product_shipping_fee"
        constraints = [
            models.UniqueConstraint(fields=["regional_fee", "product_reference"], name="uniq_product_fee_per_regional_fee"),
        ]

    def __str__(self):
        return f"ProductShippingFee({self.product_reference}: {self.fee_amount})"


# ─── Shipping Fee Snapshot (Immutable) ───────────────────────────────────────

class ShippingFeeSnapshot(models.Model):
    """
    Immutable snapshot of a shipping fee captured at order time.
    Same immutability pattern as EffectivePriceSnapshot —
    consuming modules store the snapshot ID, never recalculate.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_fee = models.ForeignKey(
        VendorRegionalShippingFee, on_delete=models.PROTECT, related_name="snapshots"
    )
    vendor_company_reference = models.UUIDField(db_index=True)
    region_code = models.CharField(max_length=50)
    fee_amount = models.DecimalField(max_digits=12, decimal_places=4)
    fee_type = models.CharField(max_length=30, choices=ShippingFeeType.choices)
    currency = models.CharField(max_length=3, default="USD")
    order_reference = models.UUIDField(db_index=True)
    routed_suborder_reference = models.UUIDField(null=True, blank=True, db_index=True)
    applied_amount = models.DecimalField(max_digits=12, decimal_places=4,
        help_text="Final computed fee based on fee_type and order context")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "pricing_shipping_fee_snapshot"
        indexes = [
            models.Index(fields=["vendor_company_reference", "region_code"]),
            models.Index(fields=["order_reference"]),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("ShippingFeeSnapshot is immutable. Create a new snapshot for corrections.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"ShippingFeeSnapshot({self.vendor_company_reference}: {self.region_code} {self.applied_amount})"


# ─── Standard Buyer Commission rate ───────────────────────────────────────────

class StandardCommissionRate(models.Model):
    """
    The Standard Buyer Commission, in percent of MSRP, over time. Append-only: a new
    rate is a new row with the moment it starts to apply; earlier rows stay as history.
    The row with the latest ``effective_from`` not in the future is the rate in force.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    percentage = models.DecimalField(max_digits=5, decimal_places=2)
    effective_from = models.DateTimeField(default=timezone.now, db_index=True)
    note = models.TextField(blank=True)
    created_by = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "pricing_standard_commission_rate"
        ordering = ["-effective_from", "-created_at"]

    def clean(self):
        super().clean()
        if self.percentage is None or self.percentage < 0 or self.percentage >= 100:
            raise ValidationError({"percentage": "Enter a percentage from 0 up to, but not including, 100."})

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("StandardCommissionRate is append-only. Add a new rate instead.")
        self.full_clean()
        super().save(*args, **kwargs)
        from .services import reset_standard_rate_cache
        reset_standard_rate_cache()


# ─── Custom Buyer Commission agreement ────────────────────────────────────────

class BuyerCommissionAgreement(models.Model):
    """
    A Custom Buyer Commission rate agreed with one buyer for a period (client decision
    2026-12-09). A CIXCI admin approves it. While it is approved and today lies inside
    its dates, a buyer on Custom pricing is priced at its percentage; when it has
    expired and no other agreement is in force, the buyer is priced at the Standard rate.

    Once approved, the percentage and dates are fixed: a renewal is a new agreement and
    an early end is the terminate action.
    """
    FROZEN_WHEN_APPROVED = ("buyer_company_reference", "commission_percentage", "start_date", "end_date")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    buyer_company_reference = models.UUIDField(db_index=True, help_text="Tenant Company buyer ID")
    commission_percentage = models.DecimalField(max_digits=5, decimal_places=2, help_text="Percent of MSRP")
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=30, choices=AgreementStatus.choices, default=AgreementStatus.PENDING_APPROVAL)
    note = models.TextField(blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.UUIDField(null=True, blank=True)
    created_by = models.UUIDField()
    expiry_notice_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pricing_buyer_commission_agreement"
        ordering = ["-start_date", "-created_at"]
        indexes = [
            models.Index(fields=["buyer_company_reference", "status", "end_date"]),
        ]

    def clean(self):
        super().clean()
        if self.commission_percentage is None or self.commission_percentage < 0 or self.commission_percentage >= 100:
            raise ValidationError({"commission_percentage": "Enter a percentage from 0 up to, but not including, 100."})
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End Date cannot be earlier than the Start Date."})

    def save(self, *args, **kwargs):
        if not self._state.adding:
            stored = BuyerCommissionAgreement.objects.filter(pk=self.pk).first()
            if stored is not None and stored.status in (AgreementStatus.APPROVED, AgreementStatus.TERMINATED):
                changed = [name for name in self.FROZEN_WHEN_APPROVED if getattr(stored, name) != getattr(self, name)]
                if changed:
                    raise ValueError(
                        "An approved agreement's rate and dates cannot be edited. "
                        "Add a new agreement to renew it, or terminate it."
                    )
        self.full_clean()
        super().save(*args, **kwargs)
        from .services import reset_buyer_agreement_cache
        reset_buyer_agreement_cache()

    def __str__(self):
        return f"BuyerAgreement({self.buyer_company_reference}: {self.commission_percentage}% {self.start_date}..{self.end_date} - {self.status})"


class AgreementNoticeRecipient(models.Model):
    """
    A CIXCI admin user who receives agreement notices (the 60-day expiry notice).
    While no row exists, every active CIXCI admin receives them.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField("tenant.User", on_delete=models.CASCADE, related_name="agreement_notice_recipient")
    added_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "pricing_agreement_notice_recipient"
