"""
Product Catalog — Models

Architecture rules (spec.md):
- Product Catalog owns product records, lifecycle, compatibility assertions, and
  buyer-scoped compatibility projections
- Device Catalog owns device feature truth (DeviceCapabilityEvidence) — Product Catalog
  reads it; NEVER creates or mutates Device Catalog records
- Locked default: Removing a device from My Devices does NOT auto-set
  Selling Status to 'Stop Selling'. Product Catalog does not auto-transition
  commercial state on portfolio changes.
- Buyer-scoped Compatibility Projection is Product Catalog's own entity —
  derived from Device Catalog's BuyerDevicePortfolioSnapshot (read-only reference)
"""
import uuid
from django.db import models, transaction
from django.utils import timezone


def products_tied_to_activity(product_ids):
    """Of these product ids, those named on a purchase order line, an export selection or an
    invoice line: one query per table, whatever the number of products (list pages use it)."""
    from django.db import connection
    from apps.procurement.models import PurchaseOrderLine
    from apps.invoicing.models import InvoiceLine
    ids = list(dict.fromkeys(product_ids))
    if not ids:
        return set()
    tied = set(PurchaseOrderLine.objects.filter(product_reference__in=ids).values_list("product_reference", flat=True))
    tied |= set(InvoiceLine.objects.filter(source_product_reference__in=ids).values_list("source_product_reference", flat=True))
    by_text = {str(value): value for value in ids if value not in tied}
    if by_text:
        snapshots = BuyerProductExportSelectionSnapshot.objects.all()
        if connection.vendor == "postgresql":
            # jsonb ?| : the selection list holds any of these ids.
            snapshots = snapshots.filter(product_ids__has_any_keys=list(by_text))
        for selection in snapshots.values_list("product_ids", flat=True).iterator():
            for value in selection or []:
                if str(value) in by_text:
                    tied.add(by_text[str(value)])
    return tied


class ProductStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_REVIEW = "pending_review", "Pending Review"
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"
    ARCHIVED = "archived", "Archived"
    EOL = "eol", "EOL"
    OUT_OF_STOCK = "out_of_stock", "Out of Stock"



class SellingStatus(models.TextChoices):
    NOT_FOR_SALE = "not_for_sale", "Not For Sale"
    FOR_SALE = "for_sale", "For Sale"
    STOP_SELLING = "stop_selling", "Stop Selling"
    # NOTE: STOP_SELLING is only set by explicit Product Catalog workflow actions.
    # Removing a device from My Devices does NOT auto-trigger this.


class CategoryValidationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    MAPPING_REQUIRED = "mapping_required", "Category Mapping Required"
    RESOLVED = "resolved", "Resolved via Mapping"
    OVERRIDE_APPLIED = "override_applied", "Override Applied by Admin"


class ProductType(models.TextChoices):
    ACCESSORY = "accessory", "Accessory"
    BRANDED_MERCHANDISE = "branded_merchandise", "Branded Merchandise"
    DEVICE = "device", "Device (reference only)"


class ProductCategory(models.TextChoices):
    CASES = "Cases", "Cases"
    SCREEN_PROTECTION = "Screen Protection", "Screen Protection"
    HEADPHONES = "Headphones", "Headphones"
    SPEAKERS = "Speakers", "Speakers"
    CHARGERS_AND_CABLES = "Chargers and Cables", "Chargers and Cables"
    MEMORY = "Memory", "Memory"
    WEARABLE_TECH = "Wearable Tech", "Wearable Tech"
    PHONE_ATTACHMENTS = "Phone Attachments", "Phone Attachments"



class ProjectionStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    STALE = "stale", "Stale"
    RECALCULATING = "recalculating", "Recalculating"
    REVIEW_REQUIRED = "review_required", "Review Required"
    EMPTY_PORTFOLIO = "empty_portfolio", "Empty Portfolio"


class ExportJobStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    RUNNING = "running", "Running"
    PROCESSING = "processing", "Processing"
    COMPLETED = "completed", "Completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors", "Completed with Errors"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"
    CANCELED = "canceled", "Canceled"



# ─── Product ──────────────────────────────────────────────────────────────────

class Brand(models.Model):
    """Reusable brand identity; it does not create or imply a supplier account."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    canonical_key = models.CharField(max_length=200, unique=True, editable=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "catalog_brand"

    def save(self, *args, **kwargs):
        self.name = " ".join(self.name.split())
        if not self.name:
            from django.core.exceptions import ValidationError
            raise ValidationError({"name": "Brand name is required."})
        if not self.canonical_key:
            self.canonical_key = self.name.casefold()
        super().save(*args, **kwargs)


class VendorBrandRelationship(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company = models.ForeignKey("tenant.Company", on_delete=models.PROTECT, related_name="brand_relationships")
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, related_name="vendor_relationships")
    relationship_type = models.CharField(max_length=30, choices=[("owned", "Owned"), ("authorized_distributor", "Authorized Distributor")])
    is_active = models.BooleanField(default=True)
    approved_by = models.ForeignKey("tenant.User", null=True, on_delete=models.PROTECT)
    approved_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "catalog_vendor_brand_relationship"
        constraints = [models.UniqueConstraint(fields=["vendor_company", "brand"], name="catalog_one_vendor_brand_relation")]


class Product(models.Model):
    """
    Canonical product record. Owned by Product Catalog.
    Vendor wholesale price inputs are stored here; Pricing does the calculation.

    Category Governance:
    - vendor_category: Source data from vendor (their category name)
    - product_category: Canonical CIXCI category (mapped from vendor_category)
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product_type = models.CharField(max_length=30, choices=ProductType.choices)

    # Category Governance: Canonical CIXCI category
    product_category = models.CharField(max_length=100, blank=True, null=True, db_index=True,
                                       help_text="Canonical CIXCI category (mapped from vendor_category)")
    # Category Governance: Source vendor category (trimmed for matching)
    vendor_category = models.CharField(max_length=100, blank=True, null=True,
                                      help_text="Vendor category name (trimmed, used for mapping lookup)")
    # Category Governance: Raw vendor category (exact input, for audit/provenance)
    vendor_category_raw = models.CharField(max_length=100, blank=True, null=True,
                                          help_text="Exact vendor category input (unmodified, for audit)")
    # Category Governance: Admin override for canonical category
    product_category_override = models.CharField(max_length=100, blank=True, null=True,
                                                help_text="Admin override for CIXCI category (takes priority over mapping)")
    product_category_override_by = models.UUIDField(null=True, blank=True,
                                                   help_text="Admin who set the category override")
    product_category_override_at = models.DateTimeField(null=True, blank=True,
                                                       help_text="When the category override was set")
    # Admin-corrected name; vendor syncs keep it instead of the feed's name
    name_override = models.CharField(max_length=300, blank=True, null=True,
                                     help_text="Admin-corrected product name (takes priority over the vendor feed)")
    name_override_by = models.UUIDField(null=True, blank=True, help_text="Admin who set the name override")
    name_override_at = models.DateTimeField(null=True, blank=True, help_text="When the name override was set")
    # Admin corrections used instead of the vendor feed's values on every sync
    # (launch_date, msrp, vendor_wholesale_price_amount, map_price as strings).
    field_overrides = models.JSONField(default=dict, blank=True,
                                       help_text="Admin-corrected values that vendor syncs keep, e.g. a wholesale price the feed sends wrongly")
    # Category Governance: Validation status (separate from product lifecycle status)
    category_validation_status = models.CharField(
        max_length=30, choices=CategoryValidationStatus.choices,
        default=CategoryValidationStatus.PENDING, db_index=True,
        help_text="Category governance validation status (separate from product lifecycle status)")

    vendor_company_reference = models.UUIDField(db_index=True, help_text="Tenant Company vendor ID")
    company_scope_reference = models.UUIDField(db_index=True)

    # Identity
    name = models.CharField(max_length=300)
    series = models.CharField(max_length=255, blank=True, default="")
    sku = models.CharField(max_length=200, db_index=True)
    brand = models.CharField(max_length=200, blank=True)
    brand_reference = models.ForeignKey(Brand, null=True, blank=True, on_delete=models.PROTECT, related_name="offers")
    description = models.TextField(blank=True)

    # Lifecycle
    status = models.CharField(max_length=20, choices=ProductStatus.choices, default=ProductStatus.DRAFT)
    selling_status = models.CharField(max_length=20, choices=SellingStatus.choices, default=SellingStatus.NOT_FOR_SALE)

    # Vendor wholesale price inputs (Pricing does the calculation from these)
    vendor_wholesale_price_amount = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    vendor_wholesale_price_currency = models.CharField(max_length=3, default="USD")

    # Media references (Media module owns actual assets)
    primary_image_reference = models.UUIDField(null=True, blank=True, db_index=True)
    media_references = models.JSONField(default=list)

    # Extended attributes from XLSX templates
    upc = models.CharField(max_length=100, blank=True, null=True)
    launch_date = models.DateField(null=True, blank=True)
    release_date = models.DateField(null=True, blank=True)
    eol_date = models.DateField(null=True, blank=True)
    color = models.CharField(max_length=100, blank=True, null=True)
    system_color = models.CharField(max_length=100, blank=True, null=True)
    system_colors = models.JSONField(default=list, blank=True, help_text="All resolved system colors for multi-color products")
    msrp = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    map_price = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    sale_price = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    recommended_accessory = models.BooleanField(default=False)
    inventory_level = models.IntegerField(null=True, blank=True)
    inventory_threshold = models.IntegerField(null=True, blank=True, default=0)
    length = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    width = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    height = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    weight = models.DecimalField(max_digits=8, decimal_places=3, null=True, blank=True)
    weight_unit = models.CharField(max_length=10, default="oz", blank=True,
                                   help_text="Weight unit: oz, lb, g, kg")
    warranty = models.CharField(max_length=200, blank=True, null=True)
    short_description = models.TextField(blank=True, null=True)
    promo_information = models.TextField(blank=True, null=True)
    meta_title = models.CharField(max_length=500, blank=True, null=True)
    meta_description = models.TextField(blank=True, null=True)
    deactivation_reason = models.CharField(max_length=200, blank=True, null=True)

    # Clearance
    is_clearance = models.BooleanField(default=False, help_text="Whether this product is on clearance")
    clearance_type = models.CharField(max_length=30, blank=True, default="",
                                      choices=[("", "None"), ("end_date", "End Date Based"),
                                               ("inventory", "Inventory Based")],
                                      help_text="How clearance status is determined")
    clearance_end_date = models.DateField(null=True, blank=True,
                                          help_text="End date for clearance pricing (if end_date type)")

    # Buyer sync tracking (§15)
    needs_buyer_sync = models.BooleanField(default=False,
        help_text="Set when normalization changes buyer-facing fields; cleared after sync")

    # Source preservation (§4) — raw vendor data before normalization
    vendor_original_data = models.JSONField(default=dict, blank=True,
        help_text="Original vendor-supplied field values captured at import time, before normalization")

    # Category-specific compatibility fields
    headphone_jack_compatibility = models.CharField(max_length=50, default="", blank=True)
    bluetooth_compatibility = models.CharField(max_length=50, default="", blank=True)
    compatible_charging_interface = models.CharField(max_length=50, default="", blank=True)
    wireless_charging_compatibility = models.CharField(max_length=100, default="", blank=True)
    storage_expansion_compatibility = models.CharField(max_length=50, default="", blank=True)
    memory_capacity = models.CharField(max_length=50, default="", blank=True)
    compatible_watch_case_size = models.CharField(max_length=50, default="", blank=True)
    compatibility_status = models.CharField(max_length=30, default="incomplete")

    # Compatibility mode: determines whether compatibility is set per-device or by universal device type
    COMPATIBILITY_MODE_CHOICES = [
        ("direct_device", "Direct Device"),
        ("universal_device_type", "Universal Device Type"),
    ]
    compatibility_mode = models.CharField(
        max_length=25,
        choices=COMPATIBILITY_MODE_CHOICES,
        default="direct_device",
        help_text="How compatibility is determined: per-device assertions or universal device type mapping.",
    )

    # Universal device-type compatibility (e.g. ['phone', 'tablet', 'smartwatch'])
    # Products listed here are auto-mapped to ALL active devices of those types,
    # including future devices added to the catalog.
    compatible_device_types = models.JSONField(
        default=list, blank=True,
        help_text=(
            "Device-type codes this product universally supports (e.g. ['phone', 'tablet']). "
            "Auto-mapped to every current and future device of those types."
        )
    )

    # Audit
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "catalog_product"
        constraints = [models.UniqueConstraint(fields=["vendor_company_reference", "sku"], name="catalog_vendor_offer_sku")]
        indexes = [
            models.Index(fields=["product_type", "status", "selling_status"]),
            models.Index(fields=["vendor_company_reference", "status"]),
            models.Index(fields=["vendor_company_reference", "sku"], name="catalog_vendor_sku_idx"),
            models.Index(fields=["sku"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.sku})"

    @property
    def is_tied_to_activity(self):
        """
        Check if the product is already referenced in:
        1. PurchaseOrderLine
        2. BuyerProductExportSelectionSnapshot
        3. InvoiceLine
        """
        return self.pk in products_tied_to_activity([self.pk])

    @property
    def buyer_wholesale_price(self):
        """Buyer Wholesale at the Standard Buyer Commission (a buyer's own price: price_for_buyer)."""
        return self.price_for_buyer(None)

    def price_for_buyer(self, buyer_company):
        """Buyer Wholesale Price for a buyer company, from the Pricing service."""
        from apps.pricing.services import buyer_wholesale_price
        return buyer_wholesale_price(self.vendor_wholesale_price_amount, self.msrp, buyer_company)

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        from datetime import datetime, date
        import pytz
        
        # Convert string dates to date objects if needed
        def parse_date_str(val):
            for fmt in ("%Y-%m-%d", "%m-%d-%Y", "%m/%d/%Y"):
                try:
                    return datetime.strptime(val, fmt).date()
                except ValueError:
                    continue
            raise ValueError("Invalid date format")

        # Convert string dates to date objects if needed
        if isinstance(self.launch_date, str) and self.launch_date.strip():
            try:
                self.launch_date = parse_date_str(self.launch_date.strip())
            except ValueError:
                pass
        if isinstance(self.release_date, str) and self.release_date.strip():
            try:
                self.release_date = parse_date_str(self.release_date.strip())
            except ValueError:
                pass
        if isinstance(self.eol_date, str) and self.eol_date.strip():
            try:
                self.eol_date = parse_date_str(self.eol_date.strip())
            except ValueError:
                pass

        # Dates should be stored consistently in the system and displayed/compared in Eastern Time
        est = pytz.timezone("US/Eastern")
        today_est = timezone.now().astimezone(est).date()
        
        if not self.launch_date:
            raise ValidationError({"launch_date": "Launch Date is required for all products."})
            
        # If Launch Date is in the future, Release Date is required
        if self.launch_date > today_est:
            # Check for placeholder/infinite launch date 12/31/9999
            if self.launch_date.year != 9999 and not self.release_date:
                raise ValidationError({"release_date": "Release Date is required when the Launch Date is in the future."})
                
            # If Launch Date is in the future, Product Status must be Inactive
            if self.status in [ProductStatus.ACTIVE, ProductStatus.EOL, ProductStatus.OUT_OF_STOCK]:
                raise ValidationError({"status": "Products with a future Launch Date must remain Inactive unless an approved exception exists."})
                
        if self.status == "Select Product Status":
            raise ValidationError({"status": "Select Product Status is a placeholder only and cannot be saved or imported."})

        if self.status == ProductStatus.EOL:
            if not self.eol_date:
                raise ValidationError({"eol_date": "If EOL is selected, the EOL Date field is required."})
                
        if self.eol_date:
            if self.eol_date < self.launch_date:
                raise ValidationError({"eol_date": "EOL Date cannot be earlier than the Launch Date."})
                
            # If EOL Date is in the future, the product should remain Active
            if self.eol_date > today_est and self.status == ProductStatus.EOL:
                raise ValidationError({"status": "If EOL Date is in the future, the product should remain Active."})

        # EOL Date cannot conflict with open orders
        if self.id and (self.status == ProductStatus.EOL or self.eol_date):
            from apps.procurement.models import PurchaseOrderLine, POStatus
            open_pos = PurchaseOrderLine.objects.filter(
                product_reference=self.id,
                purchase_order__status__in=[
                    POStatus.DRAFT,
                    POStatus.PENDING_APPROVAL,
                    POStatus.APPROVED,
                    POStatus.SUBMITTED,
                    POStatus.ACKNOWLEDGED,
                    POStatus.PARTIALLY_FULFILLED,
                    POStatus.DISPUTE
                ]
            )
            if open_pos.exists():
                raise ValidationError({"eol_date": "EOL Date cannot conflict with open orders. Product has active open orders."})


        from .compatibility_contract import validate_product_scope
        from .compatibility_values import validate_compatibility_values
        validate_product_scope(self, original=getattr(self, "_original", None))
        if self.product_category:
            config = DynamicDropdownConfig.objects.filter(field_name="product_category", value=self.product_category).first()
            if config is None or config.status != "active":
                raise ValidationError({"product_category": "Select an active configured product category."})
            values = validate_compatibility_values({}, instance=self, rules=config.compatibility_rules, assigned_fields=config.accessory_fields,
                require_answers=self.status != ProductStatus.DRAFT)
            for field, value in values.items():
                setattr(self, field, value)

        # Resolve vendor
        from apps.tenant.models import Company
        vendor = Company.objects.filter(id=self.vendor_company_reference).first()
        is_map_enforced = vendor.map_pricing_enforced if vendor else False

        if is_map_enforced:
            is_active = (self.status == ProductStatus.ACTIVE or getattr(self, "selling_status", None) == "for_sale")
            if is_active and self.map_price is None:
                raise ValidationError({"map_price": "MAP Price is required when MAP pricing is enforced and the product is active."})

        # Pricing validation rules
        if self.vendor_wholesale_price_amount is not None:
            if self.vendor_wholesale_price_amount <= 0:
                raise ValidationError({"vendor_wholesale_price_amount": "Vendor Wholesale Price must be greater than zero."})

        if self.msrp is not None:
            if self.msrp <= 0:
                raise ValidationError({"msrp": "MSRP must be greater than zero."})

        if self.vendor_wholesale_price_amount is not None and self.msrp is not None:
            if self.vendor_wholesale_price_amount >= self.msrp:
                raise ValidationError({"vendor_wholesale_price_amount": "Vendor Wholesale Price must be lower than MSRP."})

        if self.map_price is not None:
            if self.map_price <= 0:
                raise ValidationError({"map_price": "MAP Price must be greater than zero if provided."})
            if self.msrp is not None and self.map_price > self.msrp:
                raise ValidationError({"map_price": "MAP Price must not be greater than MSRP."})
            if self.vendor_wholesale_price_amount is not None and self.map_price < self.vendor_wholesale_price_amount:
                raise ValidationError({"map_price": "MAP Price must be greater than or equal to Vendor Wholesale Price."})

            # Buyer Wholesale Price must be lower than MAP Price unless an approved pricing exception exists.
            # MAP is enforced only for a vendor whose MAP Pricing Enforced switch is on (user decision 2026-12-09).
            if is_map_enforced and self.vendor_wholesale_price_amount is not None and self.msrp is not None:
                from decimal import Decimal
                wholesale = Decimal(str(self.vendor_wholesale_price_amount))
                msrp_val = Decimal(str(self.msrp))
                from apps.pricing.services import buyer_commission_amount
                buyer_wholesale_price = wholesale + buyer_commission_amount(msrp_val)
                from apps.pricing.services import check_pricing_exception_exists
                has_exception = check_pricing_exception_exists(self.vendor_company_reference, self.sku)
                if buyer_wholesale_price >= self.map_price and not has_exception:
                    raise ValidationError({"map_price": "Buyer Wholesale Price must be lower than MAP Price unless an approved pricing exception exists."})

        if self.sale_price is not None:
            if self.sale_price <= 0:
                raise ValidationError({"sale_price": "Sale Price must be greater than zero if provided."})
            if self.msrp is not None and self.sale_price >= self.msrp:
                raise ValidationError({"sale_price": "Sale Price must be less than MSRP."})
            buyer_wholes = self.buyer_wholesale_price
            if buyer_wholes is not None and self.sale_price < buyer_wholes:
                raise ValidationError({"sale_price": "Sale Price must not be lower than buyer Wholesale Price."})
            
            # Sale Price must not be lower than MAP Price unless an approved MAP exception exists.
            from apps.pricing.services import get_effective_map_price
            eff_map = get_effective_map_price(self.vendor_company_reference, self.sku, self.map_price)
            if is_map_enforced and eff_map is not None and self.sale_price < eff_map:
                raise ValidationError({"sale_price": "Sale Price must not be lower than MAP Price."})

        # Margin validations for Buyer Wholesale Price
        if self.vendor_wholesale_price_amount is not None and self.msrp is not None:
            from decimal import Decimal
            wholesale = Decimal(str(self.vendor_wholesale_price_amount))
            msrp_val = Decimal(str(self.msrp))
            from apps.pricing.services import buyer_commission_amount
            buyer_wholesale_price = wholesale + buyer_commission_amount(msrp_val)
            
            from apps.pricing.services import check_pricing_exception_exists
            has_exception = check_pricing_exception_exists(self.vendor_company_reference, self.sku)
            
            if buyer_wholesale_price <= wholesale and not has_exception:
                raise ValidationError({"vendor_wholesale_price_amount": "Calculated Buyer Wholesale Price must be greater than Vendor Wholesale Price unless an approved exception exists."})
            if buyer_wholesale_price >= msrp_val and not has_exception:
                raise ValidationError({"msrp": "Calculated Buyer Wholesale Price must be lower than MSRP unless an approved exception exists."})

        # State-based validation constraints for existing products
        if self.pk:
            actor_id = getattr(self, "_actor_id", None)
            is_admin = False
            is_owner = False
            if actor_id:
                from django.contrib.auth import get_user_model
                User = get_user_model()
                try:
                    user = User.objects.get(id=actor_id)
                    is_admin = getattr(user, "is_cixci_admin", False)
                    if getattr(user, "entity", None) and getattr(user.entity, "company", None):
                        is_owner = (str(self.vendor_company_reference) == str(user.entity.company_id))
                except User.DoesNotExist:
                    pass
            else:
                # Default to admin to avoid blocking non-api actions (migrations, admin commands, tests without actor_id)
                is_admin = True

            is_owner_or_admin = is_admin or is_owner

            orig = getattr(self, "_original", None)
            if orig is None:
                try:
                    orig = Product.objects.get(pk=self.pk)
                except Product.DoesNotExist:
                    orig = None

            if orig:
                if orig.status == ProductStatus.ACTIVE and self.status == ProductStatus.INACTIVE:
                    if not is_owner_or_admin:
                        raise ValidationError({"status": "Deactivating an active product requires CIXCI Admin approval."})
                    if not self.deactivation_reason:
                        self.deactivation_reason = "Content correction needed"
                    valid_reasons = [
                        "Vendor discontinued temporarily",
                        "Inventory issue",
                        "Content correction needed",
                        "Pricing correction needed",
                        "Compliance issue",
                        "CIXCI administrative hold",
                        "Other"
                    ]
                    if self.deactivation_reason not in valid_reasons:
                        raise ValidationError({"deactivation_reason": f"Invalid deactivation reason. Must be one of: {', '.join(valid_reasons)}"})

            if not is_owner_or_admin:
                if orig:
                    # 1. Identity & Brand cannot be edited by vendors in any state
                    if self.sku != orig.sku:
                        raise ValidationError({"sku": "SKU cannot be updated by vendors."})
                    if self.brand != orig.brand:
                        raise ValidationError({"brand": "Brand cannot be updated by vendors."})

                    # 2. Active & Tied/Sold state restrictions
                    if orig.status == ProductStatus.ACTIVE and orig.is_tied_to_activity:
                        restricted = {
                            "product_category": "Product Category",
                            "upc": "UPC",
                            "name": "Product Name",
                            "vendor_wholesale_price_amount": "Vendor Wholesale Price",
                            "msrp": "MSRP",
                            "map_price": "MAP Price",
                            "sale_price": "Sale Price",
                            "length": "Length",
                            "width": "Width",
                            "height": "Height",
                            "weight": "Weight",
                            "launch_date": "Launch Date",
                        }
                        for field, label in restricted.items():
                            if getattr(self, field) != getattr(orig, field):
                                raise ValidationError({field: f"Field '{label}' cannot be updated for active, sold products without CIXCI Admin approval."})

                        if self.status != orig.status and self.status in [ProductStatus.INACTIVE, ProductStatus.EOL]:
                            raise ValidationError({"status": "Status cannot be changed from Active to Inactive or EOL for sold products without CIXCI Admin approval."})

                        if self.release_date != orig.release_date:
                            if self.release_date and self.release_date > today_est:
                                raise ValidationError({"release_date": "Release Date cannot be changed to a future date for active, sold products without CIXCI Admin approval."})

                    # 3. Active & Not Yet Sold state restrictions
                    elif orig.status == ProductStatus.ACTIVE and not orig.is_tied_to_activity:
                        restricted = {
                            "product_category": "Product Category",
                            "upc": "UPC",
                            "name": "Product Name",
                            "vendor_wholesale_price_amount": "Vendor Wholesale Price",
                            "msrp": "MSRP",
                            "map_price": "MAP Price",
                            "sale_price": "Sale Price",
                        }
                        for field, label in restricted.items():
                            if getattr(self, field) != getattr(orig, field):
                                raise ValidationError({field: f"Field '{label}' cannot be updated for active products without CIXCI Admin approval."})

    @transaction.atomic
    def save(self, *args, actor_id=None, **kwargs):
        from django.utils import timezone
        import re as _re
        is_new = self._state.adding
        self._actor_id = actor_id

        _original = None
        if not is_new:
            try:
                _original = Product.objects.get(pk=self.pk)
            except Product.DoesNotExist:
                pass
        self._original = _original

        from .compatibility_contract import validate_product_scope
        universal_types = validate_product_scope(self, original=_original)
        normalized_type_codes = [device_type.code for device_type in universal_types]
        if self.compatible_device_types != normalized_type_codes:
            self.compatible_device_types = normalized_type_codes
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"compatible_device_types"}

        from .compatibility_contract import COMPATIBILITY_FIELDS
        fields_changed = is_new or (_original and _original.product_category != self.product_category) or any(_original and getattr(_original, field) != getattr(self, field) for field in COMPATIBILITY_FIELDS)
        if fields_changed and any(getattr(self, field) not in (None, "") for field in COMPATIBILITY_FIELDS):
            from .compatibility_values import validate_compatibility_values
            config = DynamicDropdownConfig.objects.filter(field_name="product_category", value=self.product_category).first()
            values = validate_compatibility_values({}, instance=self, rules=config.compatibility_rules if config else {}, assigned_fields=config.accessory_fields if config else list(COMPATIBILITY_FIELDS),
                require_answers=self.status != ProductStatus.DRAFT)
            for field, value in values.items():
                if getattr(self, field) != value:
                    setattr(self, field, value)
                    if kwargs.get("update_fields") is not None:
                        kwargs["update_fields"] = set(kwargs["update_fields"]) | {field}

        colors_pattern = _re.compile(
            r"\b(?:red|orange|yellow|green|blue|purple|pink|brown|black|white|silver|multi-color)\b",
            _re.IGNORECASE,
        )

        def _strip_colors(text):
            if not text:
                return text
            return " ".join(colors_pattern.sub("", text).split())

        from apps.catalog.normalization import normalize_product, normalize_short_description, clean_text

        should_normalize = is_new
        if not is_new and _original:
            content_fields = ["name", "description", "short_description", "meta_title", "meta_description", "promo_information"]
            should_normalize = any(getattr(self, f) != getattr(_original, f) for f in content_fields)

        if should_normalize and self.name:
            result = normalize_product(
                name=self.name,
                brand=self.brand or "",
                category=self.product_category or "",
                color=self.color or "",
                short_description=self.short_description,
                description=self.description,
                meta_title=self.meta_title,
                meta_description=self.meta_description,
            )
            self.name = result.changes.get("name") or self.name
            self.description = result.changes.get("description") or self.description
            norm_short, _ = normalize_short_description(self.short_description)
            self.short_description = norm_short
            if not self.meta_title:
                self.meta_title = result.changes.get("meta_title", "")
            if not self.meta_description:
                self.meta_description = result.changes.get("meta_description", "")


        self.clean()

        old_launch = None
        old_release = None
        old_status = None
        old_eol = None

        if not is_new and _original:
            old_launch = _original.launch_date
            old_release = _original.release_date
            old_status = _original.status
            old_eol = _original.eol_date

        # Automated status transitions based on inventory
        import pytz
        est = pytz.timezone("US/Eastern")
        today_est = timezone.now().astimezone(est).date()
        
        is_auto_reactivation = False
        is_auto_stockout = False
        
        # A Draft is not sellable yet; stock changes must not move it out of Draft.
        if self.status not in (ProductStatus.EOL, ProductStatus.DRAFT):
            if self.inventory_level is not None and self.inventory_level == 0:
                if self.status != ProductStatus.OUT_OF_STOCK:
                    self.status = ProductStatus.OUT_OF_STOCK
                    is_auto_stockout = True
            elif self.inventory_level is not None and self.inventory_level > 0:
                if self.status == ProductStatus.OUT_OF_STOCK:
                    # Required checks before auto-reactivation:
                    has_price = self.vendor_wholesale_price_amount is not None and self.vendor_wholesale_price_amount >= 0
                    has_image = bool(self.primary_image_reference or (isinstance(self.media_references, list) and len(self.media_references) > 0))
                    
                    has_compat = True
                    if self.pk:
                        has_compat = self.compatibility_assertions.filter(is_compatible=True).exists()
                    
                    if self.launch_date and self.launch_date <= today_est and has_price and has_image and has_compat:
                        self.status = ProductStatus.ACTIVE
                        is_auto_reactivation = True

        from django.core.exceptions import ValidationError
        if not is_new and old_status:
            # EOL products cannot be changed to Out of Stock without CIXCI Admin approval
            if old_status == ProductStatus.EOL and self.status == ProductStatus.OUT_OF_STOCK:
                is_admin = False
                if actor_id:
                    from django.contrib.auth import get_user_model
                    User = get_user_model()
                    try:
                        user = User.objects.get(id=actor_id)
                        if user.is_cixci_admin:
                            is_admin = True
                    except Exception:
                        pass
                if not is_admin:
                    raise ValidationError({"status": "EOL products cannot be changed to Out of Stock without CIXCI Admin approval."})

        super().save(*args, **kwargs)

        from .compatibility_contract import sync_product_scope
        sync_product_scope(self, universal_types, actor_id=actor_id)
        from .compatibility_engine import run_compatibility_automapping
        run_compatibility_automapping(self, actor_id=actor_id, change_source=getattr(self, '_update_source', 'Auto-Mapping'))
        
        # Log changes
        changes = []
        if is_new:
            changes.append(f"Product created with Status={self.status}, Launch Date={self.launch_date}, Release Date={self.release_date}, EOL Date={self.eol_date}")
        else:
            if old_launch != self.launch_date:
                changes.append(f"Launch Date changed from {old_launch} to {self.launch_date}")
            if old_release != self.release_date:
                changes.append(f"Release Date changed from {old_release} to {self.release_date}")
            if old_status != self.status:
                if is_auto_stockout:
                    changes.append(f"Product Status changed from {old_status} to {self.status} due to Inventory Level reaching zero (System Automation)")
                elif is_auto_reactivation:
                    changes.append(f"Product Status changed from {old_status} to {self.status} due to inventory replenishment (System Automation)")
                else:
                    changes.append(f"Product Status changed from {old_status} to {self.status}")
            if old_eol != self.eol_date:
                changes.append(f"EOL Date changed from {old_eol} to {self.eol_date}")
            # A price change is audited on every path (manual edit, CSV import, vendor sync).
            if _original:
                for label, field in (("Vendor Wholesale Price", "vendor_wholesale_price_amount"), ("MSRP", "msrp"),
                                     ("MAP Price", "map_price"), ("Sale Price", "sale_price")):
                    if getattr(_original, field) != getattr(self, field):
                        changes.append(f"{label} changed from {getattr(_original, field)} to {getattr(self, field)}")
                
        if changes or is_new:
            import json
            from django.utils import timezone
            
            detailed_changes = []
            if is_new:
                detailed_changes.append({
                    "field": "all",
                    "old_value": None,
                    "new_value": "Product created"
                })
            else:
                for field in self._meta.fields:
                    f_name = field.name
                    if f_name in ["created_at", "updated_at"]:
                        continue
                    old_val = getattr(_original, f_name)
                    new_val = getattr(self, f_name)
                    if old_val != new_val:
                        detailed_changes.append({
                            "field": f_name,
                            "old_value": str(old_val) if old_val is not None else None,
                            "new_value": str(new_val) if new_val is not None else None
                        })

            # Determine actor is admin
            is_admin = False
            if actor_id:
                from django.contrib.auth import get_user_model
                User = get_user_model()
                try:
                    actor = User.objects.get(id=actor_id)
                    is_admin = getattr(actor, "is_cixci_admin", False)
                except Exception:
                    pass

            source = getattr(self, "_update_source", None)
            if not source:
                if actor_id:
                    source = "CIXCI Admin Update" if is_admin else "Vendor Manual Update"
                else:
                    source = "System Automation"

            reason = self.deactivation_reason or None

            affected_buyers = []
            try:
                from apps.catalog.models import BuyerScopedCompatibilityProjection
                affected_buyers = [
                    str(x) for x in BuyerScopedCompatibilityProjection.objects
                    .filter(compatible_product_ids__contains=str(self.id))
                    .values_list("buyer_reference", flat=True).distinct()
                ]
            except Exception:
                pass

            affected_devices = []
            try:
                from apps.catalog.models import ProductCompatibilityAssertion
                affected_devices = [str(x) for x in ProductCompatibilityAssertion.objects.filter(product=self.id).values_list("device_reference", flat=True).distinct()]
            except Exception:
                pass

            audit_payload = {
                "product_id": str(self.id),
                "vendor": str(self.vendor_company_reference),
                "sku": self.sku,
                "changed_by": str(actor_id) if actor_id else "System",
                "changed_datetime": timezone.now().isoformat(),
                "update_source": source,
                "approval_status": "Approved" if (source == "CIXCI Admin Update" or is_new) else "Pending Review",
                "reason": reason,
                "changes": detailed_changes,
                "affected_buyers": affected_buyers,
                "affected_devices": affected_devices,
                "legacy_description": " | ".join(changes)
            }
            
            from apps.catalog.services import log_catalog_audit
            log_catalog_audit(
                event_code="catalog.product.updated" if not is_new else "catalog.product.created",
                description=json.dumps(audit_payload),
                product_id=self.id,
                actor_id=actor_id
            )
            
            # Recalculate projections if status changed
            status_changed = any("Product Status changed" in c for c in changes) or is_new
            if status_changed:
                try:
                    from apps.catalog.services import trigger_catalog_recalculation_for_product
                    trigger_catalog_recalculation_for_product(self.id)
                except Exception as e:
                    pass

            # Clearance notification: notify eligible buyers when product enters clearance
            if not is_new and _original and not _original.is_clearance and self.is_clearance:
                try:
                    from apps.catalog.services import emit_clearance_notification_intent
                    emit_clearance_notification_intent(
                        product_id=self.id,
                        vendor_ref=self.vendor_company_reference,
                        clearance_type=self.clearance_type or "manual",
                        actor_id=actor_id,
                    )
                except Exception:
                    pass




# ─── Product Compatibility Assertion ──────────────────────────────────────────

class ProductUniversalDeviceTypeScope(models.Model):
    """Canonical Universal declaration; removed scopes are retired, not deleted."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="universal_type_scopes")
    device_type = models.ForeignKey("devices.DeviceType", on_delete=models.PROTECT, related_name="universal_product_scopes")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.UUIDField(null=True, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "catalog_product_universal_type_scope"
        unique_together = [("product", "device_type")]


class ProductCompatibilityAssertion(models.Model):
    """
    Product Catalog owns compatibility assertions.
    These reference Device Catalog feature evidence (read-only) but are Product Catalog entities.

    Cross-module boundary: Device Catalog owns feature TRUTH;
    Product Catalog owns compatibility ASSERTION derived from that truth.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="compatibility_assertions")
    # Device Catalog read-only reference
    device_reference = models.UUIDField(db_index=True, help_text="Device ID from Device Catalog")
    capability_evidence_snapshot_reference = models.UUIDField(
        null=True, blank=True,
        help_text="DeviceCapabilityEvidence ID at time of assertion — snapshot reference only"
    )
    is_compatible = models.BooleanField()
    compatibility_basis = models.CharField(
        max_length=30,
        help_text="feature_evidence | manual_assertion | imported | review_required"
    )
    notes = models.TextField(blank=True)
    asserted_at = models.DateTimeField(default=timezone.now)
    asserted_by_reference = models.UUIDField(null=True, blank=True)

    # Tracker/Exclusion/Lock fields
    is_excluded = models.BooleanField(default=False)
    exclusion_type = models.CharField(max_length=30, blank=True, null=True) # "vendor" | "admin"
    is_locked = models.BooleanField(default=False)

    # Recommended Accessory Device Compatibility fields
    vendor_company_reference = models.UUIDField(null=True, blank=True)
    sku = models.CharField(max_length=100, blank=True)
    device_status_at_mapping = models.CharField(max_length=50, blank=True, null=True)
    device_launch_date_at_mapping = models.DateField(null=True, blank=True)
    match_source = models.CharField(max_length=50, default="Auto-Mapped")
    match_reason = models.TextField(blank=True)
    match_evidence = models.JSONField(default=dict, blank=True, help_text="Independent explicit, feature and Universal source evidence; history is audited.")
    match_status = models.CharField(max_length=50, default="Active")
    exclusion_source = models.CharField(max_length=50, blank=True, null=True)
    exclusion_reason = models.TextField(blank=True, null=True)
    created_by = models.UUIDField(null=True, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)
    reviewed_by = models.UUIDField(null=True, blank=True)
    reviewed_date = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if self.compatibility_basis not in ("feature_evidence", "universal_device_type", "review_required", "exclusion_only"):
            from copy import deepcopy
            evidence = deepcopy(self.match_evidence or {})
            evidence["explicit"] = {
                "active": bool(self.is_compatible or self.is_excluded or self.is_locked),
                "basis": self.compatibility_basis,
                "reason": self.match_reason or self.notes,
            }
            self.match_evidence = evidence
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"match_evidence"}
        super().save(*args, **kwargs)
        self.update_product_compatibility_status()

    def delete(self, *args, **kwargs):
        product_id = self.product_id
        super().delete(*args, **kwargs)
        try:
            product = Product.objects.get(id=product_id)
            self.update_product_status(product)
        except Product.DoesNotExist:
            pass

    @classmethod
    def update_product_status(cls, product, *, notify=True):
        from .compatibility_contract import eligible_devices
        active_device_ids = eligible_devices().values_list('id', flat=True)
        
        cnt = cls.objects.filter(
            product=product,
            is_compatible=True,
            is_excluded=False,
            device_reference__in=active_device_ids
        ).count()
        new_status = "complete" if cnt >= 1 else "incomplete"
        if product.compatibility_status != new_status:
            product.compatibility_status = new_status
            Product.objects.filter(id=product.id).update(compatibility_status=new_status)
            if notify:
                from apps.catalog.services import trigger_catalog_recalculation_for_product
                trigger_catalog_recalculation_for_product(product.id)
            return True
        return False

    def update_product_compatibility_status(self):
        self.update_product_status(self.product)

    class Meta:
        db_table = "catalog_product_compatibility"
        unique_together = [("product", "device_reference")]
        indexes = [
            models.Index(fields=["device_reference", "is_compatible", "is_excluded", "product"], name="compat_device_lookup_idx"),
        ]



# ─── Buyer-Scoped Compatibility Projection (PR #104 surface) ─────────────────

class BuyerScopedCompatibilityProjection(models.Model):
    """
    Buyer-specific view of which products are compatible with their My Devices portfolio.

    Product Catalog owns this projection.
    Device Catalog owns the source portfolio data (BuyerDevicePortfolioSnapshot).

    Boundary (verbatim from spec.md):
      "Device Catalog owns the buyer's My Devices portfolio source records and portfolio
       change history; Product Catalog owns the buyer-scoped compatibility projection
       derived from that portfolio and the resulting accessory visibility, eligibility,
       and impact decisions."

    Workflow 4: recalculated on device-catalog.my-devices.portfolio-changed event.
    Workflow 11: empty portfolio is valid — produces projection with empty compatible set.
    Workflow 14: notification intent on projection change.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Buyer-scope triad (required)
    buyer_reference = models.UUIDField(db_index=True)
    company_scope_reference = models.UUIDField(db_index=True)
    buyer_entity_reference = models.UUIDField(db_index=True)

    # Source reference (Device Catalog snapshot — read-only)
    portfolio_snapshot_reference = models.UUIDField(
        help_text="BuyerDevicePortfolioSnapshot ID from Device Catalog (read-only reference)"
    )

    # Projection content
    status = models.CharField(max_length=20, choices=ProjectionStatus.choices, default=ProjectionStatus.RECALCULATING)
    compatible_product_ids = models.JSONField(default=list)
    compatible_product_count = models.PositiveIntegerField(default=0)
    incompatible_product_ids = models.JSONField(default=list)

    # Recalculation metadata
    last_recalculated_at = models.DateTimeField(null=True, blank=True)
    recalculation_trigger = models.CharField(
        max_length=100, blank=True,
        help_text="e.g. portfolio_changed, manual_refresh, initial_creation"
    )
    recalculation_duration_ms = models.PositiveIntegerField(null=True, blank=True)

    # Review state
    review_required_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "catalog_buyer_compatibility_projection"
        unique_together = [("buyer_reference", "company_scope_reference", "buyer_entity_reference")]
        indexes = [
            models.Index(fields=["buyer_reference", "status"]),
        ]

    def __str__(self):
        return f"Projection(buyer={self.buyer_reference}, status={self.status}, count={self.compatible_product_count})"


# ─── Buyer Product Export Job (PR #104) ───────────────────────────────────────

class BuyerProductExportJob(models.Model):
    """
    PR #104: Buyer-scoped export session.
    References a BuyerDevicePortfolioSnapshot from Device Catalog.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Buyer-scope triad
    buyer_reference = models.UUIDField(db_index=True)
    company_scope_reference = models.UUIDField(db_index=True)
    buyer_entity_reference = models.UUIDField(db_index=True)
    storefront = models.ForeignKey('integration.BuyerStorefront', null=True, blank=True, on_delete=models.PROTECT)

    status = models.CharField(max_length=30, choices=ExportJobStatus.choices, default=ExportJobStatus.PENDING)
    # Device Catalog snapshot reference (read-only)
    portfolio_snapshot_reference = models.UUIDField(
        null=True, blank=True,
        help_text="BuyerDevicePortfolioSnapshot ID used as basis for this export"
    )
    # Projection reference
    compatibility_projection_reference = models.UUIDField(null=True, blank=True)

    # Per-device tracking: which device the buyer was viewing when they added products
    device_reference = models.UUIDField(
        null=True, blank=True, db_index=True,
        help_text="Device ID the buyer was filtering by when creating this export"
    )
    # Every device the products are added for (BR-EXP-002); empty means every portfolio device.
    device_references = models.JSONField(default=list, blank=True)

    # Job configuration
    include_incompatible = models.BooleanField(default=False)
    include_media_missing = models.BooleanField(
        default=False,
        help_text=(
            "Rule §25: when False (default) the export includes only products "
            "with a valid transparent PNG primary image. Set True only when the "
            "buyer's export rules explicitly allow media-missing records."
        ),
    )
    format = models.CharField(max_length=20, default="API", help_text="API | csv | json | xlsx")

    # Output
    output_file_reference = models.UUIDField(null=True, blank=True)
    product_count = models.PositiveIntegerField(null=True, blank=True)

    # Audit
    requested_by = models.UUIDField()
    trigger_type = models.CharField(max_length=10, choices=[("USER", "User"), ("SYSTEM", "System")], default="USER")
    triggered_by_id = models.UUIDField(null=True, blank=True)
    triggered_by_name = models.CharField(max_length=255, null=True, blank=True)
    triggered_by_role = models.CharField(max_length=100, null=True, blank=True)
    failure_details = models.TextField(null=True, blank=True)

    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "catalog_buyer_export_job"
        indexes = [
            models.Index(fields=["buyer_reference", "status", "created_at"]),
        ]


class BuyerProductExportSelectionSnapshot(models.Model):
    """
    Frozen snapshot of the product selection for an export job.
    Immutable after creation.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    export_job = models.OneToOneField(
        BuyerProductExportJob, on_delete=models.PROTECT, related_name="selection_snapshot"
    )
    product_ids = models.JSONField(help_text="Frozen list of Product IDs at export time")
    exported_products_snapshot = models.JSONField(
        null=True, blank=True,
        help_text="Immutable JSON snapshot of products: [{product_id, vendor_name, primary_image_url, product_name, sku, upc}]"
    )
    portfolio_snapshot_reference = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "catalog_export_selection_snapshot"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("BuyerProductExportSelectionSnapshot is immutable after creation.")
        super().save(*args, **kwargs)


class BuyerProductExportDate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Buyer-scope triad
    buyer_reference = models.UUIDField(db_index=True)
    company_scope_reference = models.UUIDField(db_index=True)
    buyer_entity_reference = models.UUIDField(db_index=True)

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="exported_dates")
    device_reference = models.UUIDField(
        null=True, blank=True, db_index=True,
        help_text="Device ID this product was added for (per-device tracking)"
    )
    exported_at = models.DateTimeField()

    class Meta:
        db_table = "catalog_buyer_product_exported_date"
        constraints = [
            models.UniqueConstraint(
                fields=["company_scope_reference", "buyer_entity_reference", "product", "device_reference"],
                name="unique_buyer_product_device_export",
            ),
        ]
        indexes = [
            models.Index(fields=["company_scope_reference", "product"]),
            models.Index(fields=["company_scope_reference", "device_reference"]),
        ]

    def __str__(self):
        return f"BuyerProductExportDate(buyer={self.buyer_reference}, product={self.product.sku}, device={self.device_reference}, date={self.exported_at})"


class BuyerSelectionItem(models.Model):
    """A product a buyer team has chosen to add, before adding it (user decision, 2026-12-22): one list per buyer
    company entity, shared by its users on every device. Adding goes through the unchanged add job; this only
    holds the choice."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_scope_reference = models.UUIDField(db_index=True)
    buyer_entity_reference = models.UUIDField(db_index=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="buyer_selections")
    # The device in view when it was chosen (used when the product fits it), and the devices ticked for it;
    # null until someone ticks devices.
    device_reference = models.UUIDField(null=True, blank=True)
    chosen_devices = models.JSONField(null=True, blank=True)
    # The buyer's price when it was chosen, so the drawer can say the price changed since.
    price_at_add = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    added_by = models.UUIDField()
    updated_by = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "catalog_buyer_selection_item"
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["buyer_entity_reference", "product"], name="unique_buyer_selection_product")]


class DynamicDropdownConfig(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    field_name = models.CharField(
        max_length=100, db_index=True,
        help_text="e.g. 'color', 'product_type', 'product_category', 'company_status', 'company_type'"
    )
    value = models.CharField(max_length=255)
    display_name = models.CharField(max_length=255)
    created_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=20, default="setup_required")
    compatibility_mode = models.CharField(max_length=20, default="feature_based")
    eligible_device_types = models.JSONField(default=list, blank=True)
    match_logic = models.CharField(max_length=50, default="OR")
    accessory_fields = models.JSONField(default=list, blank=True)
    compatibility_rules = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "catalog_dynamic_dropdown_config"
        unique_together = [("field_name", "value")]

    def __str__(self):
        return f"Dropdown({self.field_name}: {self.display_name})"


class VendorCategoryMappingStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"
    REVIEW_REQUIRED = "review_required", "Review Required"


class VendorCategoryMapping(models.Model):
    """
    Maps vendor-specific category names to canonical CIXCI categories.

    Category Governance Rule:
    Vendor category names are source data only. Every vendor category must map
    to an approved CIXCI Category before products can enter the governed catalog.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Vendor identification
    vendor_company_reference = models.UUIDField(db_index=True, help_text="Vendor company ID")
    vendor_category = models.CharField(max_length=100, help_text="Original vendor category name")

    # Canonical mapping (denormalized name + reference ID for integrity)
    cixci_category = models.CharField(max_length=100, help_text="Canonical CIXCI category name (denormalized)")
    cixci_category_reference = models.UUIDField(
        null=True, blank=True, db_index=True,
        help_text="Reference to DynamicDropdownConfig.id for canonical CIXCI category"
    )

    # Mapping metadata
    status = models.CharField(max_length=20, choices=VendorCategoryMappingStatus.choices,
                            default=VendorCategoryMappingStatus.ACTIVE)
    mapping_source = models.CharField(max_length=100, blank=True,
                                     help_text="e.g. 'CIXCI Admin', 'Onboarding', 'Auto-detected'")
    effective_date = models.DateField(null=True, blank=True)

    # Audit
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.UUIDField(null=True, blank=True, help_text="User ID who created mapping")
    updated_by = models.UUIDField(null=True, blank=True, help_text="User ID who last updated mapping")

    company_scope_reference = models.UUIDField(db_index=True, help_text="CIXCI company scope")

    class Meta:
        db_table = "catalog_vendor_category_mapping"
        unique_together = [("vendor_company_reference", "vendor_category")]
        indexes = [
            models.Index(fields=["vendor_company_reference", "vendor_category", "status"]),
            models.Index(fields=["cixci_category"]),
        ]

    def __str__(self):
        return f"VendorCategoryMapping({self.vendor_category} → {self.cixci_category})"


class VendorColorMappingStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"
    REVIEW_REQUIRED = "review_required", "Review Required"


class VendorColorMapping(models.Model):
    """
    Maps vendor-specific color names to canonical CIXCI system colors.
    e.g. vendor "Mint" → system "Green", vendor "Plum" → system "Purple".
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company_reference = models.UUIDField(db_index=True, help_text="Vendor company ID")
    vendor_color = models.CharField(max_length=100, help_text="Original vendor color name")
    system_color = models.CharField(max_length=100, help_text="Canonical CIXCI system color")
    system_colors = models.JSONField(default=list, blank=True,
                                     help_text="All system colors one vendor color stands for, primary first (Gunmetal → Gray, Black)")
    status = models.CharField(max_length=20, choices=VendorColorMappingStatus.choices,
                              default=VendorColorMappingStatus.ACTIVE)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.UUIDField(null=True, blank=True)

    def colors(self):
        """The mapped system colors, primary first; older rows hold only system_color."""
        values = [str(value).strip() for value in (self.system_colors or []) if str(value).strip()]
        return list(dict.fromkeys(values)) or ([self.system_color] if self.system_color else [])

    class Meta:
        db_table = "catalog_vendor_color_mapping"
        unique_together = [("vendor_company_reference", "vendor_color")]
        indexes = [
            models.Index(fields=["vendor_company_reference", "vendor_color", "status"]),
        ]

    def __str__(self):
        return f"VendorColorMapping({self.vendor_color} → {self.system_color})"


class VendorSizeMapping(models.Model):
    """
    Maps the watch case size text a vendor writes in a product name
    ("38/40/41/42mm") to approved watch case sizes. Found texts wait in
    review_required with suggested sizes until an admin approves them.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company_reference = models.UUIDField(db_index=True, help_text="Vendor company ID")
    size_text = models.CharField(max_length=100, help_text="Size text as found in vendor product names, normalized")
    sizes = models.JSONField(default=list, blank=True, help_text="Approved watch case sizes this text stands for")
    suggested_sizes = models.JSONField(default=list, blank=True, help_text="Sizes read from the text, for the admin to confirm")
    status = models.CharField(max_length=20, choices=VendorColorMappingStatus.choices,
                              default=VendorColorMappingStatus.REVIEW_REQUIRED)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    approved_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "catalog_vendor_size_mapping"
        unique_together = [("vendor_company_reference", "size_text")]

    def __str__(self):
        return f"VendorSizeMapping({self.size_text} → {'+'.join(self.sizes)})"


class VendorDeviceMapping(models.Model):
    """
    A device name exactly as a vendor writes it, and what CIXCI decided it means.

    missing   – not in the Device Catalog; shown to admins in Missing Devices.
    mapped    – an admin added or linked a canonical device; the vendor sync
                reads this as an alias on every later run.
    dismissed – the text is not a device; the sync ignores it.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company_reference = models.UUIDField(db_index=True, help_text="Vendor company ID")
    vendor_device_name = models.CharField(max_length=255, help_text="Name as first seen in the vendor feed")
    name_key = models.CharField(max_length=255, help_text="Normalized name used for matching")
    status = models.CharField(max_length=20, default="missing", db_index=True)
    device = models.ForeignKey("devices.Device", null=True, blank=True, on_delete=models.PROTECT, related_name="vendor_names")
    # An admin may link one vendor name to several devices (e.g. a case that fits two models).
    additional_device_ids = models.JSONField(default=list, blank=True,
        help_text="Further devices the vendor name stands for, besides device")
    product_ids = models.JSONField(default=list, blank=True, help_text="Products whose vendor source declared this name")
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    resolved_by = models.UUIDField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "catalog_vendor_device_mapping"
        constraints = [models.UniqueConstraint(fields=["vendor_company_reference", "name_key"], name="vendor_device_name_once")]
        indexes = [models.Index(fields=["status", "last_seen_at"], name="vendor_device_status_idx")]

    def __str__(self):
        return f"VendorDeviceMapping({self.vendor_device_name} → {self.device_id or self.status})"


from .offer_models import BuyerExportMapping  # noqa: E402,F401

