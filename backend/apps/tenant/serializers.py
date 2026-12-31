"""Tenant app serializers."""
from rest_framework import serializers
from django.db import IntegrityError, transaction
from .models import Company, CompanyEntity, User, CompanyRelationship, Capability


from decimal import Decimal
import re
from django.utils.text import slugify

def sanitize_html(text):
    if isinstance(text, str):
        return re.sub(r'<[^>]*>', '', text).strip()
    return text


class CapabilitySerializer(serializers.ModelSerializer):
    """With the capability catalog's readable name, plain description, audience and group (BR-TEN-006)."""
    name = serializers.SerializerMethodField()
    audience = serializers.SerializerMethodField()
    group = serializers.SerializerMethodField()

    class Meta:
        model = Capability
        fields = ["id", "code", "name", "description", "module", "audience", "group", "is_active"]

    def get_name(self, obj):
        from .capability_catalog import entry
        return entry(obj.code)[0]

    def get_audience(self, obj):
        from .capability_catalog import entry
        return entry(obj.code)[2]

    def get_group(self, obj):
        from .capability_catalog import entry
        return entry(obj.code)[3]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        from .capability_catalog import entry
        data["description"] = entry(obj.code)[1] or obj.description
        return data


class CompanySerializer(serializers.ModelSerializer):
    capabilities = CapabilitySerializer(many=True, read_only=True)
    commission_percentage = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal('0.00'), max_value=Decimal('100.00'), required=False
    )

    class Meta:
        model = Company
        fields = [
            "id", "name", "display_name", "company_type", "status", "parent_company",
            "slug", "country_code", "region_code", "allowed_channels",
            "external_id", "website", "business_email_domain",
            "primary_contact_name", "primary_contact_email", "phone_number", "address_line1", "address_line2",
            "is_parent", "approved_regions", "capabilities", "created_at", "updated_at",
            "allow_personal_email_exception", "buyer_pricing_mode", "commission_percentage",
            "map_pricing_enforced", "return_address", "order_digest_emails",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    allow_personal_email_exception = serializers.BooleanField(default=False, write_only=True, required=False)

    def validate_country_code(self, value):
        from .country_regions import normalize_country_code
        from django.core.exceptions import ValidationError
        try:
            return normalize_country_code(value, strict=True) or ""
        except ValidationError as error:
            raise serializers.ValidationError(error.message_dict["country_code"]) from error

    def validate_approved_regions(self, value):
        from .models import OperatingRegion
        from .regional_visibility import effective_regional_fees
        if not isinstance(value, list) or any(not isinstance(code, str) for code in value) or len(value) != len(set(value)):
            raise serializers.ValidationError("Use a list of unique canonical region codes.")
        previous = set(self.instance.approved_regions or []) if self.instance else set()
        added = set(value) - previous
        active_codes = set(OperatingRegion.objects.filter(code__in=added, is_active=True).values_list("code", flat=True))
        if added != active_codes:
            raise serializers.ValidationError("New coverage must use active canonical Operating Regions.")
        if added:
            if not self.instance or self.instance.company_type != "vendor":
                raise serializers.ValidationError("Set up the Vendor first, then configure its regional fees and activate coverage.")
            if any(effective_regional_fees([self.instance.id], code).count() != 1 for code in added):
                raise serializers.ValidationError("Configuration Required: configure an effective regional fee before activating coverage.")
        return value

    def to_internal_value(self, data):
        if hasattr(data, "copy"):
            data = data.copy()
        elif isinstance(data, dict):
            data = dict(data)
        if isinstance(data, dict):
            if "buyer_pricing_mode" in data and data.get("buyer_pricing_mode") in ("default", "", None):
                data["buyer_pricing_mode"] = "standard"
            if "company_type" in data and isinstance(data["company_type"], str):
                data["company_type"] = data["company_type"].lower()
        return super().to_internal_value(data)

    def validate_website(self, value):
        if value:
            if not (value.startswith("http://") or value.startswith("https://")):
                raise serializers.ValidationError("Enter a valid website URL starting with http:// or https://")
        return value

    def validate_business_email_domain(self, value):
        if value:
            personal_domains = ["gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com"]
            domain = value.strip().lower().replace("@", "")
            if domain in personal_domains:
                request = self.context.get("request")
                if request and request.data.get("allow_personal_email_exception") is True:
                    return domain
                raise serializers.ValidationError("Personal email domains are not allowed without explicit administrator approval.")
            return domain
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        is_admin = getattr(user, "is_cixci_admin", False) if user else False

        # BUG-001: Sanitize HTML tags from string input fields
        for field in ["name", "display_name", "primary_contact_name", "address_line1", "address_line2", "return_address"]:
            if field in attrs and attrs[field]:
                attrs[field] = sanitize_html(attrs[field])

        # BUG-006: Block updates on archived companies
        if self.instance and self.instance.status == "archived":
            raise serializers.ValidationError("Archived company cannot be modified.")

        # BUG-015: Block parent_company reassignment
        if self.instance and "parent_company" in attrs:
            if attrs["parent_company"] != self.instance.parent_company:
                raise serializers.ValidationError({"parent_company": "Child company parent cannot be reassigned."})

        # BUG-002: Unique display_name check
        display_name = attrs.get("display_name")
        if display_name:
            qs = Company.objects.filter(display_name__iexact=display_name.strip())
            if self.instance:
                qs = qs.exclude(id=self.instance.id)
            if qs.exists():
                raise serializers.ValidationError({"display_name": "A company with this display name already exists."})

        # BUG-013: Auto-generate slug if omitted
        if not attrs.get("slug") and attrs.get("display_name"):
            attrs["slug"] = slugify(attrs["display_name"])

        # BUG-020: Commercial fields admin-only on update
        if self.instance and not is_admin:
            for cfield in ["commission_percentage", "buyer_pricing_mode", "map_pricing_enforced"]:
                if cfield in attrs and attrs[cfield] != getattr(self.instance, cfield):
                    raise serializers.ValidationError({cfield: f"Only platform administrators can modify {cfield}."})

        # BUG-025: Vendor-only return address
        if "return_address" in attrs and attrs["return_address"]:
            comp_type = attrs.get("company_type") or (self.instance.company_type if self.instance else None)
            if comp_type != "vendor" and not is_admin:
                raise serializers.ValidationError({"return_address": "Return address can only be set for vendor companies."})

        status = attrs.get("status") or (self.instance.status if self.instance else None)
        if status == "active":
            fields_to_check = [
                "display_name", "website", "primary_contact_name", 
                "primary_contact_email", "address_line1"
            ]
            for f in fields_to_check:
                val = attrs.get(f) or (getattr(self.instance, f) if self.instance else None)
                if not val:
                    raise serializers.ValidationError(
                        f"Company cannot be activated without a valid {f}."
                    )
            
            if self.instance:
                has_capabilities = self.instance.capabilities.exists()
            else:
                has_capabilities = False
            
            if not has_capabilities:
                raise serializers.ValidationError(
                    "Company cannot be activated without assigned capabilities."
                )

            if self.instance:
                active_user_exists = (
                    User.objects.filter(entity__company=self.instance, is_active=True).exists()
                    or self.instance.memberships.filter(user__is_active=True, status="active").exists()
                )
                if not active_user_exists:
                    raise serializers.ValidationError(
                        "Company cannot be activated without an active, onboarded administrator."
                    )
            else:
                raise serializers.ValidationError(
                    "Company cannot be activated without an active, onboarded administrator."
                )
        return attrs

    def create(self, validated_data):
        validated_data.pop("allow_personal_email_exception", None)
        return self._save_company(super().create, validated_data)

    def update(self, instance, validated_data):
        validated_data.pop("allow_personal_email_exception", None)
        return self._save_company(super().update, instance, validated_data)

    def _save_company(self, operation, *args):
        try:
            with transaction.atomic():
                return operation(*args)
        except IntegrityError as error:
            constraint = getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)
            if constraint == "tenant_company_slug_key" or "UNIQUE constraint failed: tenant_company.slug" in str(error):
                raise serializers.ValidationError({"slug": "This company slug is already in use. Choose another slug or display name and retry."}) from error
            raise


class CompanyEntitySerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)
    operating_region_detail = serializers.SerializerMethodField()

    def validate_country_code(self, value):
        return CompanySerializer().validate_country_code(value)

    def get_operating_region_detail(self, obj):
        region = obj.operating_region
        return {"id": str(region.id), "code": region.code, "name": region.name, "is_active": region.is_active} if region else None

    def validate(self, attrs):
        from .services import check_access
        actor = self.context["request"].user
        admin = check_access(actor, "tenant.entity.update").reason == "cixci_admin"
        if not admin and "company" in attrs and attrs["company"].pk != getattr(getattr(actor, "company", None), "pk", None):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("An Entity must belong to your authorized company.")
        if self.instance and "company" in attrs and attrs["company"].pk != self.instance.company_id:
            raise serializers.ValidationError({"company": "Entity ownership cannot be reassigned."})
        if "operating_region" in self.initial_data:
            raise serializers.ValidationError({"operating_region": "Operating Region is derived from the entity's country. Update country_code through onboarding/company settings instead of assigning a separate region."})
        return attrs

    class Meta:
        model = CompanyEntity
        fields = [
            "id", "company", "company_name", "name", "status",
            "allowed_channels_override", "country_code", "region_code", "operating_region", "operating_region_detail",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "operating_region"]


class UserSerializer(serializers.ModelSerializer):
    company_id = serializers.UUIDField(source="entity.company_id", read_only=True)
    company_name = serializers.CharField(source="entity.company.name", read_only=True)
    company_type = serializers.CharField(source="entity.company.company_type", read_only=True)
    company_map_pricing_enforced = serializers.BooleanField(source="entity.company.map_pricing_enforced", read_only=True)
    entity_name = serializers.CharField(source="entity.name", read_only=True)
    capabilities = CapabilitySerializer(many=True, read_only=True)

    class Meta:
        model = User
        fields = [
            "id", "email", "first_name", "last_name", "full_name",
            "entity", "entity_name", "company_id", "company_name", "company_type",
            "company_map_pricing_enforced",
            "is_active", "is_cixci_admin", "capabilities",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "full_name"]

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        is_admin = getattr(user, "is_cixci_admin", False) if user else False

        # BUG-001: Sanitize HTML tags from user names
        for field in ["first_name", "last_name"]:
            if field in attrs and attrs[field]:
                attrs[field] = sanitize_html(attrs[field])

        # BUG-023 & BUG-024: Privilege escalation & entity protection
        if user and not is_admin:
            if "is_cixci_admin" in attrs and attrs["is_cixci_admin"] != getattr(self.instance, "is_cixci_admin", False):
                raise serializers.ValidationError({"is_cixci_admin": "Only system administrators can modify administrative privileges."})
            if "entity" in attrs and self.instance and attrs["entity"] != self.instance.entity:
                raise serializers.ValidationError({"entity": "Only system administrators can change user entity assignment."})

        is_active = attrs.get("is_active")
        if is_active is False and self.instance and self.instance.is_active:
            if not self.instance.is_cixci_admin and self.instance.company:
                if self.instance.capabilities.filter(code="tenant.company.update", is_active=True).exists():
                    other_active_admins = User.objects.filter(
                        entity__company=self.instance.company,
                        is_active=True,
                        capabilities__code="tenant.company.update"
                    ).exclude(id=self.instance.id)
                    if not other_active_admins.exists():
                        raise serializers.ValidationError("Cannot deactivate or remove the last active administrator for the company.")
        return attrs

    def update(self, instance, validated_data):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user and not getattr(user, "is_cixci_admin", False):
            validated_data.pop("is_cixci_admin", None)
            validated_data.pop("entity", None)
        return super().update(instance, validated_data)


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False, default=False)

    class Meta:
        model = User
        fields = ["email", "password", "first_name", "last_name", "entity", "is_active"]

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        is_active = validated_data.pop("is_active", False)
        explicit_password = bool(password)

        # If password is provided and is_active was not explicitly specified in input, activate user
        if password and "is_active" not in self.initial_data:
            is_active = True

        if not password:
            import secrets
            password = secrets.token_urlsafe(16)
        user = User.objects.create_user(password=password, **validated_data)
        user.is_active = is_active
        user.save()

        # Send onboarding invite when user isn't active OR when no explicit
        # password was provided (user needs a way to set their own password).
        if not is_active or not explicit_password:
            from apps.tenant.services import send_onboarding_invite
            send_onboarding_invite(user)

        return user


class CompanyRelationshipSerializer(serializers.ModelSerializer):
    buyer_company_name = serializers.CharField(source="buyer_company.name", read_only=True)
    vendor_company_name = serializers.CharField(source="vendor_company.name", read_only=True)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        request = self.context.get("request")
        from apps.routing.buyer_view import hides_vendor_identity
        if request is None or hides_vendor_identity(request.user):
            ret.pop("vendor_company_name", None)  # buyers never see vendor names (TASK-052)
        return ret

    def validate(self, attrs):
        from .services import check_access
        actor = self.context["request"].user
        admin = check_access(actor, "tenant.relationship.approve").reason == "cixci_admin"
        buyer = attrs.get("buyer_company", self.instance.buyer_company if self.instance else None)
        vendor = attrs.get("vendor_company", self.instance.vendor_company if self.instance else None)
        if not buyer or buyer.company_type != "buyer" or not vendor or vendor.company_type != "vendor":
            raise serializers.ValidationError("Select a Buyer company and a Vendor company.")
        if self.instance and ((buyer.id != self.instance.buyer_company_id) or (vendor.id != self.instance.vendor_company_id)):
            raise serializers.ValidationError("Relationship ownership is immutable.")
        if not admin:
            company = getattr(actor, "company", None)
            if not company or company.id != buyer.id or self.instance:
                raise serializers.ValidationError("Only your Buyer company can request its own relationship; CIXCI Admin reviews eligibility.")
            if attrs.get("status", "pending") != "pending":
                raise serializers.ValidationError({"status": "A Buyer request must await relationship approval."})
            attrs["status"] = "pending"
        for field in ("eligible_product_types", "eligible_regions"):
            if field in attrs and (not isinstance(attrs[field], list) or any(not isinstance(value, str) for value in attrs[field])):
                raise serializers.ValidationError({field: "Use a list of controlled values."})
        if "eligible_regions" in attrs:
            from .models import OperatingRegion
            codes = set(attrs["eligible_regions"])
            if codes != set(OperatingRegion.objects.filter(code__in=codes, is_active=True).values_list("code", flat=True)):
                raise serializers.ValidationError({"eligible_regions": "Select active canonical Operating Regions."})
        return attrs

    class Meta:
        model = CompanyRelationship
        fields = [
            "id", "buyer_company", "buyer_company_name",
            "vendor_company", "vendor_company_name",
            "status", "eligible_product_types", "eligible_regions",
            "created_at", "updated_at", "approved_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "approved_at"]


from .models import ChildOnboardingRequest, OnboardingRequestStatus

class ChildOnboardingRequestSerializer(serializers.ModelSerializer):
    parent_company_name = serializers.CharField(source="parent_company.name", read_only=True)
    requester_name = serializers.CharField(source="requester.full_name", read_only=True)

    class Meta:
        model = ChildOnboardingRequest
        fields = [
            "id", "parent_company", "parent_company_name", "requester", "requester_name",
            "company_name", "brand_name", "website", "region", "primary_contact",
            "business_email_domain", "commission_percentage", "status", "rejection_reason",
            "created_at", "updated_at", "decision_by", "decision_timestamp"
        ]
        read_only_fields = [
            "id", "parent_company", "requester", "status", "created_at", "updated_at",
            "decision_by", "decision_timestamp"
        ]

    def validate_website(self, value):
        if value:
            if not (value.startswith("http://") or value.startswith("https://")):
                raise serializers.ValidationError("Enter a valid URL starting with http:// or https://")
        return value

    def validate_business_email_domain(self, value):
        if value:
            personal_domains = ["gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com"]
            domain = value.strip().lower().replace("@", "")
            if domain in personal_domains:
                request = self.context.get("request")
                if request and request.data.get("allow_personal_email_exception") is True:
                    return domain
                raise serializers.ValidationError("Personal email domains are not allowed without explicit administrator approval.")
            return domain
        return value


from .models import UserInvitation, CompanyUserMembership, DistributionCenter, RegionChangeEvent


class DistributionCenterSerializer(serializers.ModelSerializer):
    vendor_company_name = serializers.CharField(source="vendor_company.name", read_only=True)

    class Meta:
        model = DistributionCenter
        fields = [
            "id", "vendor_company", "vendor_company_name", "name", "status",
            "address_line1", "address_line2", "city", "state", "zip_code",
            "country_code", "region_code", "served_regions", "is_primary",
            "contact_name", "contact_email", "contact_phone",
            "region_configuration_required",
            "region_configuration_reviewed_at", "region_configuration_reviewed_by",
            "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "created_at", "updated_at", "is_primary",
            "region_configuration_reviewed_at", "region_configuration_reviewed_by",
        ]

    def validate_served_regions(self, value):
        from .models import OperatingRegion
        if not isinstance(value, list) or any(not isinstance(code, str) for code in value) or len(value) != len(set(value)):
            raise serializers.ValidationError("Use a list of unique canonical region codes.")
        if set(value) != set(OperatingRegion.objects.filter(code__in=value).values_list("code", flat=True)):
            raise serializers.ValidationError("Select canonical Operating Regions.")
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        for field in ("name", "address_line1", "address_line2", "city", "contact_name"):
            if attrs.get(field):
                attrs[field] = sanitize_html(attrs[field])
        if self.instance and "vendor_company" in attrs and attrs["vendor_company"] != self.instance.vendor_company:
            raise serializers.ValidationError({"vendor_company": "A distribution center stays with its vendor."})
        vendor = attrs.get("vendor_company") or (self.instance.vendor_company if self.instance else None)
        if vendor and vendor.company_type != "vendor":
            raise serializers.ValidationError({"vendor_company": "Select a Vendor company."})
        # The center's region is the country it stands in (BR-REG-002).
        from .country_regions import normalize_country_code
        country = normalize_country_code(attrs.get("country_code"))
        if country:
            attrs["country_code"] = country
            if not attrs.get("region_code"):
                attrs["region_code"] = country
        # Admins bypass region check
        if user and getattr(user, "is_cixci_admin", False):
            return attrs
        own_company = getattr(user, "company", None) if user else None
        if vendor and (own_company is None or vendor.id != own_company.id):
            raise serializers.ValidationError({"vendor_company": "A Vendor can only manage its own distribution centers."})

        region_code = attrs.get("region_code") or (
            self.instance.region_code if self.instance else None
        )
        if not region_code:
            return attrs

        vendor_company = attrs.get("vendor_company") or (
            self.instance.vendor_company if self.instance else None
        )
        if not vendor_company:
            return attrs

        approved = vendor_company.approved_regions or []
        if region_code not in approved:
            raise serializers.ValidationError(
                {"region_code": f"Vendor is not approved for region '{region_code}'. "
                 f"Approved regions: {approved}"}
            )
        return attrs


class RegionChangeEventSerializer(serializers.ModelSerializer):
    vendor_company_name = serializers.CharField(source="vendor_company.name", read_only=True)

    class Meta:
        model = RegionChangeEvent
        fields = [
            "id", "vendor_company", "vendor_company_name",
            "region_code", "action",
            "regions_before", "regions_after",
            "visibility_recalculation_triggered", "affected_buyer_count",
            "actor_reference", "reason", "created_at",
        ]
        read_only_fields = fields


class UserInvitationSerializer(serializers.ModelSerializer):
    target_company_name = serializers.CharField(source="target_company.name", read_only=True)
    invited_by_email = serializers.CharField(source="invited_by.email", read_only=True)
    assigned_capabilities = CapabilitySerializer(many=True, read_only=True)

    class Meta:
        model = UserInvitation
        fields = [
            "id", "target_company", "target_company_name", "target_entity",
            "email", "first_name", "last_name", "job_title", "phone_number",
            "role_bundle", "assigned_capabilities", "status", "expires_at",
            "invited_by", "invited_by_email", "created_at", "updated_at"
        ]
        read_only_fields = ["id", "status", "expires_at", "invited_by", "created_at", "updated_at"]


class CompanyUserMembershipSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_first_name = serializers.CharField(source="user.first_name", read_only=True)
    user_last_name = serializers.CharField(source="user.last_name", read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)
    company_type = serializers.CharField(source="company.company_type", read_only=True)
    assigned_capabilities = CapabilitySerializer(many=True, read_only=True)
    delegated_capabilities = CapabilitySerializer(many=True, read_only=True)

    class Meta:
        model = CompanyUserMembership
        fields = [
            "id", "user", "user_email", "user_first_name", "user_last_name",
            "company", "company_name", "company_type", "entity", "status", "role_bundle",
            "is_company_admin", "assigned_capabilities", "delegated_capabilities",
            "created_at", "updated_at"
        ]
        read_only_fields = ["id", "user", "company", "created_at", "updated_at"]

