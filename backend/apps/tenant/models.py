"""
Tenant & Company Model — Core Models

Architecture rules enforced here:
- check_access() is the ONLY authority gate across the platform
- Role bundles are composites for documentation only; never used as auth source of truth
- Buyer-scope triad (buyer_reference, company_scope_reference, buyer_entity_reference)
  is defined here and mixed into every buyer-scoped entity downstream
- act-on-behalf uses actor_reference vs service_trigger_reference (never collapsed)
"""
import uuid
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models, transaction
from django.utils import timezone
from django.core.exceptions import ValidationError


# ──────────────────────────────────────────────────────────────────────────────
# Enumerations
# ──────────────────────────────────────────────────────────────────────────────

class CompanyType(models.TextChoices):
    CIXCI_INTERNAL = "cixci_internal", "CIXCI Internal"
    BUYER = "buyer", "Buyer"
    VENDOR = "vendor", "Vendor (Accessory)"
    MANUFACTURER = "manufacturer", "Device Manufacturer"
    PARTNER = "partner", "Partner"
    DEVICE_DISTRIBUTOR = "device_distributor", "Device Distributor"


class CompanyStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_SETUP = "pending_setup", "Pending Setup"
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"
    ARCHIVED = "archived", "Archived"
    RETIRED = "retired", "Retired"


class EntityStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"
    RETIRED = "retired", "Retired"


class ChannelType(models.TextChoices):
    ONLINE_DTC = "online_dtc", "Online / Direct-to-Consumer"
    BULK_PO = "bulk_po", "Bulk Purchase Order"
    OWNED_CHANNEL = "owned_channel", "Owned Channel / Kaseory"
    BUYER_STOREFRONT = "buyer_storefront", "Buyer Storefront"
    MARKETPLACE = "marketplace", "Marketplace (placeholder)"
    RETAIL_POS = "retail_pos", "Retail POS (placeholder)"
    PROMOTIONAL = "promotional", "Promotional Campaign (placeholder)"
    BUYER_CONTRACT = "buyer_contract", "Buyer-Specific Contract (placeholder)"


class BuyerPricingMode(models.TextChoices):
    STANDARD = "standard", "Standard Buyer Commission"
    NO_COMMISSION = "no_commission", "No Buyer Commission"
    CUSTOM = "custom", "Custom Buyer Commission"


# ──────────────────────────────────────────────────────────────────────────────
# Company (Tenant Root)
# ──────────────────────────────────────────────────────────────────────────────

class Company(models.Model):
    """
    The tenant root. Everything in the platform is scoped to a Company.
    Parent companies own child entities (CompanyEntity).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    company_type = models.CharField(max_length=30, choices=CompanyType.choices)
    status = models.CharField(max_length=20, choices=CompanyStatus.choices, default=CompanyStatus.DRAFT)

    # Parent/child hierarchy support
    parent_company = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT,
        related_name="child_companies"
    )

    # Commission settings
    buyer_pricing_mode = models.CharField(
        max_length=30,
        choices=BuyerPricingMode.choices,
        default=BuyerPricingMode.STANDARD,
        help_text="Determines how buyer-side commission is calculated"
    )
    commission_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=14.00,
        help_text="Custom or standard commission rate in percent"
    )

    # Identity
    external_id = models.CharField(max_length=255, blank=True, help_text="External system ID reference")
    slug = models.SlugField(max_length=255, unique=True)
    display_name = models.CharField(max_length=255, blank=True)
    website = models.URLField(max_length=255, blank=True)
    business_email_domain = models.CharField(max_length=255, blank=True)
    primary_contact_name = models.CharField(max_length=255, blank=True)
    primary_contact_email = models.EmailField(max_length=255, blank=True)
    phone_number = models.CharField(max_length=50, blank=True)
    address_line1 = models.CharField(max_length=255, blank=True)
    address_line2 = models.CharField(max_length=255, blank=True)
    is_parent = models.BooleanField(default=False)

    # Geography / region
    country_code = models.CharField(max_length=3, blank=True)
    region_code = models.CharField(max_length=50, blank=True)
    approved_regions = models.JSONField(default=list, blank=True)

    # Channel eligibility (Tenant Company owns this)
    allowed_channels = models.JSONField(default=list, blank=True, help_text="List of ChannelType values this company can access")

    # Capabilities assigned to the Company
    capabilities = models.ManyToManyField("Capability", blank=True, related_name="companies")

    # MAP Pricing
    map_pricing_enforced = models.BooleanField(default=False)

    # Return Address
    return_address = models.TextField(blank=True, help_text="Return Address for items (legacy single field)")

    # Structured Return Address (per Buyer Data Integration Spec)
    return_address_line1 = models.CharField(max_length=255, blank=True, help_text="Primary return address line")
    return_address_line2 = models.CharField(max_length=255, blank=True, help_text="Secondary return address line")
    return_city = models.CharField(max_length=100, blank=True, help_text="Return address city")
    return_state = models.CharField(max_length=50, blank=True, help_text="Return address state")
    return_zip_code = models.CharField(max_length=20, blank=True, help_text="Return address zip/postal code")

    # Order Digest Emails
    order_digest_emails = models.JSONField(default=list, blank=True, help_text="List of email addresses for automated order digests")

    # Audit
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.UUIDField(null=True, blank=True, help_text="Actor reference")

    class Meta:
        db_table = "tenant_company"
        verbose_name = "Company"
        verbose_name_plural = "Companies"
        indexes = [
            models.Index(fields=["company_type", "status"]),
            models.Index(fields=["parent_company"]),
        ]

    def clean(self):
        super().clean()
        if self.map_pricing_enforced and self.company_type != CompanyType.VENDOR:
            raise ValidationError({"map_pricing_enforced": "MAP Pricing Enforced can only be enabled for Vendor companies."})
        if self.parent_company:
            if self.parent_company.parent_company:
                raise ValidationError("Hierarchy cannot exceed 2 levels (parent and child only).")
            if self.is_parent:
                raise ValidationError("A child company cannot be marked as a parent company.")
        if self.is_parent and self.parent_company:
            raise ValidationError("A company cannot be both a parent and a child.")

    def save(self, *args, **kwargs):
        self.full_clean()
        is_new = self._state.adding
        from apps.tenant.capability_catalog import CARRIER_BUYER_TYPES, CARRIER_DEFAULTS, buyer_type_of
        previous_buyer_type = None if is_new else buyer_type_of(type(self).objects.filter(pk=self.pk).only("external_id").first() or self)
        was_carrier = previous_buyer_type in CARRIER_BUYER_TYPES
        super().save(*args, **kwargs)
        if is_new:
            CompanyEntity.objects.create(
                company=self,
                name="HQ Entity",
                status=EntityStatus.ACTIVE,
                country_code=self.country_code or '',
                region_code=self.region_code or '',
            )
        # Defaults are given once (BR-TEN-006); a CIXCI admin may switch them off afterwards, and a
        # later save must not switch them back on.
        from apps.tenant.services import assign_default_capabilities_for_company
        if is_new:
            assign_default_capabilities_for_company(self)
        elif not was_carrier and buyer_type_of(self) in CARRIER_BUYER_TYPES:
            assign_default_capabilities_for_company(self, codes=CARRIER_DEFAULTS)
        if not is_new and previous_buyer_type != buyer_type_of(self):
            # The buyer type decides which carrier-specific devices the buyer may use (BR-DEV-010).
            from apps.catalog.models import BuyerScopedCompatibilityProjection
            BuyerScopedCompatibilityProjection.objects.filter(company_scope_reference=self.pk).update(
                status="review_required", review_required_reason="buyer_type_changed")

    def __str__(self):
        return f"{self.name} ({self.company_type})"


# ──────────────────────────────────────────────────────────────────────────────
# CompanyEntity (Child Unit / Buyer Entity / Vendor Brand)
# ──────────────────────────────────────────────────────────────────────────────

class OperatingRegion(models.Model):
    """Governed commercial region identity; independent of address geography."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "code"]

    def __str__(self):
        return self.name


class CompanyEntity(models.Model):
    """
    A child unit of a Company. Buyers may have multiple entities (stores/regions).
    Vendors may have multiple brand child entities.

    The buyer-scope triad references this as buyer_entity_reference.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="entities")
    operating_region = models.ForeignKey(
        OperatingRegion, null=True, blank=True, on_delete=models.PROTECT,
        related_name="buyer_entities",
        help_text="Derived from this entity's onboarding country; never from state, delivery address or parent visibility.",
    )
    name = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=EntityStatus.choices, default=EntityStatus.DRAFT)

    # Entity-level channel eligibility override (inherits from Company by default)
    allowed_channels_override = models.JSONField(
        null=True, blank=True,
        help_text="If set, overrides company-level channel eligibility for this entity"
    )

    # Geography
    country_code = models.CharField(max_length=3, blank=True)
    region_code = models.CharField(max_length=50, blank=True)

    # Audit
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tenant_company_entity"
        verbose_name = "Company Entity"
        verbose_name_plural = "Company Entities"
        indexes = [
            models.Index(fields=["company", "status"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.company.name})"

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self.company_id and self.company.company_type == CompanyType.BUYER:
            import json
            from .country_regions import country_region, normalize_country_code
            previous = type(self).objects.filter(pk=self.pk).values("operating_region_id", "country_code").first() if not self._state.adding else None
            normalized = normalize_country_code(self.country_code)
            self.country_code = normalized or self.country_code
            self.operating_region = country_region(self.country_code, company_id=self.company_id)
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"country_code", "operating_region"}
            super().save(*args, **kwargs)
            before = str(previous["operating_region_id"] or "") if previous else ""
            after = str(self.operating_region_id or "")
            if before != after or (previous and previous["country_code"] != self.country_code):
                from apps.audit.models import AuditRecord
                AuditRecord.objects.create(event_code="tenant.entity.region_from_country", status="success",
                    event_description=json.dumps({"before_region": before, "after_region": after, "country_code": self.country_code}),
                    service_trigger_reference="Entity country saved", company_scope_reference=self.company_id,
                    source_module="tenant", source_record_type="CompanyEntity", source_record_id=self.id)
                from .regional_visibility import invalidate_regional_projections
                invalidate_regional_projections(company_id=self.company_id, entity_id=self.id)
            return
        return super().save(*args, **kwargs)


# ──────────────────────────────────────────────────────────────────────────────
# Capability (Granular permission atom)
# ──────────────────────────────────────────────────────────────────────────────

class Capability(models.Model):
    """
    Granular permission atom. check_access() resolves to capabilities.
    Role bundles are composites of capabilities for documentation only.

    Naming convention: <module>.<resource>.<action>
    Example: catalog.product.import, devices.feature.assign, pricing.snapshot.read
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=150, unique=True)
    description = models.TextField(blank=True)
    module = models.CharField(max_length=50, help_text="Owning module (e.g. catalog, devices, pricing)")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "tenant_capability"
        verbose_name = "Capability"
        verbose_name_plural = "Capabilities"
        ordering = ["module", "code"]

    def __str__(self):
        return self.code


# ──────────────────────────────────────────────────────────────────────────────
# User Manager
# ──────────────────────────────────────────────────────────────────────────────

class UserManager(BaseUserManager):
    def create_user(self, email, entity, password=None, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address")
        email = self.normalize_email(email)
        user = self.model(email=email, entity=entity, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """Create a CIXCI System Admin (not scoped to a specific company entity)."""
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_cixci_admin", True)
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user


# ──────────────────────────────────────────────────────────────────────────────
# User
# ──────────────────────────────────────────────────────────────────────────────

class User(AbstractBaseUser, PermissionsMixin):
    """
    Platform user. Belongs to a CompanyEntity.
    Authorization is resolved via check_access() — never via role field directly.

    is_cixci_admin = True: CIXCI System Admin (platform-wide access).
    All other users are scoped to their entity/company.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)

    # Company scope (null only for CIXCI System Admins)
    entity = models.ForeignKey(
        CompanyEntity, null=True, blank=True,
        on_delete=models.PROTECT, related_name="users"
    )

    # Identity
    first_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)

    # Capabilities (source of truth for authorization)
    capabilities = models.ManyToManyField(Capability, blank=True, related_name="users")

    # Flags
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)       # Django admin access
    is_cixci_admin = models.BooleanField(default=False) # CIXCI System Admin

    # Audit
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        db_table = "tenant_user"
        verbose_name = "User"
        verbose_name_plural = "Users"
        indexes = [
            models.Index(fields=["entity", "is_active"]),
            models.Index(fields=["is_cixci_admin"]),
        ]

    def __str__(self):
        return self.email

    @property
    def company(self):
        """Convenience accessor — resolves to the user's parent company."""
        return self.entity.company if self.entity else None

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.email


# ──────────────────────────────────────────────────────────────────────────────
# CompanyRelationship (Buyer ↔ Vendor relationship eligibility)
# ──────────────────────────────────────────────────────────────────────────────

class RelationshipStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"
    TERMINATED = "terminated", "Terminated"


class CompanyRelationship(models.Model):
    """
    Explicit buyer ↔ vendor (or buyer ↔ manufacturer) relationship.
    Tenant Company owns relationship eligibility. Other modules consume this — never re-derive it.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    buyer_company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name="buyer_relationships"
    )
    vendor_company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name="vendor_relationships"
    )
    status = models.CharField(max_length=20, choices=RelationshipStatus.choices, default=RelationshipStatus.PENDING)

    # Product-type eligibility scope
    eligible_product_types = models.JSONField(default=list)

    # Geography
    eligible_regions = models.JSONField(default=list)

    # Audit
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="approved_relationships"
    )

    class Meta:
        db_table = "tenant_company_relationship"
        unique_together = [("buyer_company", "vendor_company")]
        indexes = [
            models.Index(fields=["buyer_company", "status"]),
            models.Index(fields=["vendor_company", "status"]),
        ]

    def __str__(self):
        return f"{self.buyer_company} ↔ {self.vendor_company} ({self.status})"


# ──────────────────────────────────────────────────────────────────────────────
# Child Onboarding Request
# ──────────────────────────────────────────────────────────────────────────────

class OnboardingRequestStatus(models.TextChoices):
    SUBMITTED = "submitted", "Submitted"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    WITHDRAWN = "withdrawn", "Withdrawn"
    EXPIRED = "expired", "Expired"


class ChildOnboardingRequest(models.Model):
    """
    CIXCI-owned lifecycle/state spine for parent-requested child onboarding.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    parent_company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name="child_onboarding_requests"
    )
    requester = models.ForeignKey(
        "User", on_delete=models.PROTECT, related_name="submitted_onboarding_requests"
    )
    company_name = models.CharField(max_length=255)
    brand_name = models.CharField(max_length=255)
    website = models.URLField(max_length=255, blank=True)
    region = models.CharField(max_length=50)
    primary_contact = models.CharField(max_length=255)
    business_email_domain = models.CharField(max_length=255)
    commission_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=14.00,
        help_text="Requested/assigned buyer-side commission rate in percent"
    )
    status = models.CharField(
        max_length=20,
        choices=OnboardingRequestStatus.choices,
        default=OnboardingRequestStatus.SUBMITTED
    )
    rejection_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    decision_by = models.ForeignKey(
        "User", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="decided_onboarding_requests"
    )
    decision_timestamp = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tenant_child_onboarding_request"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Request for {self.company_name} ({self.status})"


# ──────────────────────────────────────────────────────────────────────────────
# Company User Management (Phase 1 V2)
# ──────────────────────────────────────────────────────────────────────────────

class InvitationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTED = "accepted", "Accepted"
    EXPIRED = "expired", "Expired"
    REVOKED = "revoked", "Revoked"


class MembershipStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"
    DEACTIVATED = "deactivated", "Deactivated"


class UserInvitation(models.Model):
    """
    Tenant Company User Invitation record.
    Expiration default: 7 calendar days.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    target_company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="user_invitations")
    target_entity = models.ForeignKey(CompanyEntity, null=True, blank=True, on_delete=models.CASCADE, related_name="user_invitations")
    email = models.EmailField(db_index=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    job_title = models.CharField(max_length=100, blank=True)
    phone_number = models.CharField(max_length=50, blank=True)
    role_bundle = models.CharField(max_length=100, default="standard_user")
    assigned_capabilities = models.ManyToManyField(Capability, blank=True, related_name="invitations")
    status = models.CharField(max_length=20, choices=InvitationStatus.choices, default=InvitationStatus.PENDING)
    token = models.CharField(max_length=255, unique=True)
    expires_at = models.DateTimeField()
    invited_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="sent_invitations")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tenant_user_invitation"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["target_company", "status"]),
            models.Index(fields=["email", "status"]),
        ]

    def is_valid(self):
        return self.status == InvitationStatus.PENDING and self.expires_at > timezone.now()

    def __str__(self):
        return f"Invite for {self.email} to {self.target_company.name} ({self.status})"


class CompanyUserMembership(models.Model):
    """
    Canonical Company User Membership record connecting a User identity to a Company scope.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="company_memberships")
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="memberships")
    entity = models.ForeignKey(CompanyEntity, null=True, blank=True, on_delete=models.CASCADE, related_name="memberships")
    status = models.CharField(max_length=20, choices=MembershipStatus.choices, default=MembershipStatus.ACTIVE)
    role_bundle = models.CharField(max_length=100, default="standard_user")
    is_company_admin = models.BooleanField(default=False)
    assigned_capabilities = models.ManyToManyField(Capability, blank=True, related_name="membership_assignments")
    delegated_capabilities = models.ManyToManyField(Capability, blank=True, related_name="membership_delegations")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tenant_company_user_membership"
        unique_together = [("user", "company")]
        indexes = [
            models.Index(fields=["company", "status"]),
            models.Index(fields=["user", "status"]),
        ]

    def __str__(self):
        return f"{self.user.email} @ {self.company.name} ({self.status})"


class CapabilityDelegationEvidence(models.Model):
    """
    Audit evidence for capability delegation authority.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(User, on_delete=models.PROTECT, related_name="delegation_actions")
    target_user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="received_delegations")
    company = models.ForeignKey(Company, on_delete=models.PROTECT)
    capability = models.ForeignKey(Capability, on_delete=models.PROTECT)
    action = models.CharField(max_length=20, help_text="grant | revoke")
    passed_7point_rule = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "tenant_capability_delegation_evidence"
        ordering = ["-created_at"]


class EffectiveCompanyAdminEvidence(models.Model):
    """
    Snapshot evidence tracking active local Company Admin continuity for a company.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="admin_continuity_evidence")
    active_admin_count = models.PositiveIntegerField()
    verified_at = models.DateTimeField(default=timezone.now)
    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        db_table = "tenant_effective_admin_evidence"
        ordering = ["-verified_at"]


# ──────────────────────────────────────────────────────────────────────────────
# Distribution Center (Vendor Physical Location)
# ──────────────────────────────────────────────────────────────────────────────

class DistributionCenterStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"
    RETIRED = "retired", "Retired"


class DistributionCenter(models.Model):
    """
    Vendor physical distribution location: products ship from it and returns come back to it.
    region_configuration_required flag indicates the DC needs region config review.
    DC creation does NOT automatically expand vendor regions.

    region_code is the region the center stands in (its country); served_regions lists the
    vendor regions it ships to (BR-REG-002). The primary center mirrors the address given
    at vendor onboarding.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name="distribution_centers"
    )
    name = models.CharField(max_length=255)
    status = models.CharField(
        max_length=20, choices=DistributionCenterStatus.choices,
        default=DistributionCenterStatus.DRAFT
    )
    address_line1 = models.CharField(max_length=255, blank=True)
    address_line2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=50, blank=True)
    zip_code = models.CharField(max_length=20, blank=True)
    country_code = models.CharField(max_length=3, blank=True)
    region_code = models.CharField(max_length=50, blank=True)
    served_regions = models.JSONField(default=list, blank=True,
        help_text="Operating region codes this center ships to")
    is_primary = models.BooleanField(default=False,
        help_text="The center kept in step with the vendor's onboarding address")
    contact_name = models.CharField(max_length=255, blank=True)
    contact_email = models.EmailField(max_length=255, blank=True)
    contact_phone = models.CharField(max_length=50, blank=True)
    region_configuration_required = models.BooleanField(default=True)
    region_configuration_reviewed_at = models.DateTimeField(null=True, blank=True)
    region_configuration_reviewed_by = models.UUIDField(null=True, blank=True,
        help_text="Actor reference of the admin who reviewed the region config")
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tenant_distribution_center"
        indexes = [
            models.Index(fields=["vendor_company", "status"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.vendor_company.name})"


# ──────────────────────────────────────────────────────────────────────────────
# Region Change Event (Append-Only)
# ──────────────────────────────────────────────────────────────────────────────

class RegionChangeAction(models.TextChoices):
    REGION_ACTIVATED = "region_activated", "Region Activated"
    REGION_DEACTIVATED = "region_deactivated", "Region Deactivated"


class RegionChangeEvent(models.Model):
    """
    Append-only event log for vendor region activation/deactivation.
    Used for audit trail and triggering buyer visibility recalculation.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor_company = models.ForeignKey(
        Company, on_delete=models.PROTECT, related_name="region_change_events"
    )
    region_code = models.CharField(max_length=50)
    action = models.CharField(max_length=30, choices=RegionChangeAction.choices)
    regions_before = models.JSONField(default=list,
        help_text="Snapshot of approved_regions before the change")
    regions_after = models.JSONField(default=list,
        help_text="Snapshot of approved_regions after the change")
    visibility_recalculation_triggered = models.BooleanField(default=False)
    affected_buyer_count = models.PositiveIntegerField(default=0)
    actor_reference = models.UUIDField(null=True, blank=True, help_text="User ID of the actor")
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "tenant_region_change_event"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["vendor_company", "region_code"]),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("RegionChangeEvent is append-only. Cannot modify existing events.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"RegionChange({self.vendor_company_id}: {self.action} {self.region_code})"


from .maintenance_models import PlatformMaintenance  # noqa: E402,F401
from .login_models import EmailLoginCode, Passkey  # noqa: E402,F401
