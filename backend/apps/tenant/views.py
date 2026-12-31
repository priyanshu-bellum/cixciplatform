"""Tenant module ViewSets."""
from django.db.models.functions import Lower
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.filters import SearchFilter
from django_filters.rest_framework import DjangoFilterBackend
from django.db import transaction

from .models import (
    Company, CompanyEntity, User, CompanyRelationship, Capability,
    CompanyType, CompanyStatus, DistributionCenter, RegionChangeEvent,
)
from .serializers import (
    CompanySerializer, CompanyEntitySerializer,
    UserSerializer, UserCreateSerializer, CompanyRelationshipSerializer,
    ChildOnboardingRequestSerializer, CapabilitySerializer,
    DistributionCenterSerializer, RegionChangeEventSerializer,
)
from .mixins import TenantScopedQuerysetMixin, CheckAccessMixin
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from .services import check_access


class CompanyViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    # Alphabetical company pickers when listed without pagination.
    queryset = Company.objects.select_related("parent_company").order_by(Lower("name"))
    serializer_class = CompanySerializer
    action_capability_map = {
        "list": "tenant.company.list",
        "retrieve": "tenant.company.read",
        "create": "tenant.company.create",
        "update": "tenant.company.update",
        "partial_update": "tenant.company.update",
        "destroy": "tenant.company.delete",
        "removal_preview": "tenant.company.delete",
        "assign_capability": "tenant.company.update",
        "remove_capability": "tenant.company.update",
        "access": "tenant.company.read",
        "reset_capabilities": "tenant.company.update",
        "set_capabilities": "tenant.company.update",
        "access_history": "tenant.company.read",
        "access_summary": "tenant.company.list",
        "add_region": "tenant.company.update",
    }
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["company_type", "status", "parent_company", "is_parent", "region_code"]
    search_fields = ["name", "display_name"]

    def check_permissions(self, request):
        super().check_permissions(request)
        user = request.user
        if user and not getattr(user, "is_cixci_admin", False):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Only CIXCI System Administrators can access tenant companies endpoint.")

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return Company.objects.none()

        region_code = self.request.query_params.get("region_code")
        # A removed (archived) company leaves lists and pickers; history still resolves it by id.
        params = self.request.query_params
        if self.action in ("list", None) and "status" not in params and params.get("include_archived") != "true":
            qs = qs.exclude(status=CompanyStatus.ARCHIVED)
        if user.is_cixci_admin:
            if region_code:
                return qs.filter(region_code=region_code)
            return qs

        company = user.company
        if not company:
            return Company.objects.none()

        from django.db.models import Q
        buyer_regions = company.approved_regions or []
        if not isinstance(buyer_regions, list):
            buyer_regions = [buyer_regions]

        region_filter = Q()
        for r in buyer_regions:
            region_filter |= Q(approved_regions__icontains=f'"{r}"')

        vendor_q = Q(company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE) & ~Q(approved_regions=[]) & ~Q(approved_regions__isnull=True) & region_filter
        parent_child_q = Q(id=company.id) | Q(parent_company=company)
        if company.parent_company_id:
            parent_child_q |= Q(id=company.parent_company_id)

        res_qs = qs.filter(parent_child_q | vendor_q).distinct()
        if region_code:
            res_qs = res_qs.filter(region_code=region_code)
        return res_qs

    def perform_create(self, serializer):
        if not getattr(self.request.user, "is_cixci_admin", False):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Only CIXCI System Administrators can create companies.")

        company = serializer.save()
        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.company.created",
            description=f"Company {company.name} created",
            company_id=company.id,
            actor_id=self.request.user.id,
            source_record_type="Company",
            source_record_id=company.id
        )
        # A new vendor starts with its distribution center and that center's country as its region.
        from .region_setup import sync_primary_distribution_center
        sync_primary_distribution_center(company, self.request.user.id, grant_home_region=True)

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["get"], url_path="removal-preview")
    def removal_preview(self, request, pk=None):
        """What removing this company would do: delete, or archive when business history names it."""
        from .removal import company_removal_preview
        return Response(company_removal_preview(self.get_object(), request.user))

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def destroy(self, request, *args, **kwargs):
        """Delete the company, or archive it when orders, invoices or other history name it (BR-TEN-004)."""
        from .removal import RemovalRefused, remove_company
        company = self.get_object()
        try:
            result = remove_company(company, request.user)
        except RemovalRefused as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result, status=status.HTTP_200_OK)

    @transaction.atomic
    def perform_update(self, serializer):
        instance = self.get_object()
        old_status = instance.status
        previous_regions = list(instance.approved_regions or [])
        previous_values = {field: getattr(instance, field) for field in serializer.validated_data if hasattr(instance, field)}
        updated_instance = serializer.save()
        changed_fields = sorted(field for field, value in previous_values.items() if getattr(updated_instance, field) != value)
        if changed_fields:
            import json
            from apps.tenant.services import log_tenant_audit
            log_tenant_audit(event_code="tenant.company.profile_updated",
                description=json.dumps({"changed_fields": changed_fields}),
                company_id=updated_instance.id, actor_id=self.request.user.id,
                source_record_type="Company", source_record_id=updated_instance.id)
        if "return_address" in changed_fields:
            from .region_setup import sync_primary_distribution_center
            sync_primary_distribution_center(updated_instance, self.request.user.id)
        if previous_regions != (updated_instance.approved_regions or []):
            import json
            from apps.audit.models import AuditRecord
            from .regional_visibility import invalidate_regional_projections
            AuditRecord.objects.create(event_code="tenant.company.supported_regions_changed",
                event_description=json.dumps({"before": previous_regions, "after": updated_instance.approved_regions}),
                status="success", actor_reference=self.request.user.id, company_scope_reference=updated_instance.id,
                source_module="tenant", source_record_type="Company", source_record_id=updated_instance.id)
            invalidate_regional_projections()
        if old_status != updated_instance.status:
            from apps.tenant.services import log_tenant_audit
            log_tenant_audit(
                event_code="tenant.company.status_changed",
                description=f"Company status changed from {old_status} to {updated_instance.status}",
                company_id=updated_instance.id,
                actor_id=self.request.user.id,
                source_record_type="Company",
                source_record_id=updated_instance.id
            )

    @action(detail=True, methods=["post"])
    def assign_capability(self, request, pk=None):
        company = self.get_object()
        capability_code = request.data.get("capability_code")
        if not capability_code:
            return Response({"error": "capability_code is required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            capability = Capability.objects.get(code=capability_code)
        except Capability.DoesNotExist:
            return Response({"error": "Capability not found"}, status=status.HTTP_404_NOT_FOUND)

        # Only capabilities meant for this company's type (BR-TEN-006). A company-level grant
        # reaches every user of the company through check_access; it is not copied to users.
        from apps.tenant.capability_catalog import allowed_for, entry
        if not allowed_for(capability_code, company):
            return Response(
                {"error": f"\"{entry(capability_code)[0]}\" is not available for this company type."},
                status=status.HTTP_400_BAD_REQUEST
            )

        company.capabilities.add(capability)

        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.company.capability_assigned",
            description=f"Capability {capability_code} assigned to company {company.name}",
            company_id=company.id,
            actor_id=request.user.id,
            source_record_type="Company",
            source_record_id=company.id
        )
        return Response({"success": f"Capability {capability_code} assigned successfully."})

    @action(detail=True, methods=["post"])
    def remove_capability(self, request, pk=None):
        company = self.get_object()
        capability_code = request.data.get("capability_code")
        if not capability_code:
            return Response({"error": "capability_code is required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            capability = Capability.objects.get(code=capability_code)
        except Capability.DoesNotExist:
            return Response({"error": "Capability not found"}, status=status.HTTP_404_NOT_FOUND)

        company.capabilities.remove(capability)
        # Earlier company grants were also copied to each user; drop those copies, but keep the
        # capability for users it was given to individually.
        individually = CompanyUserMembership.objects.filter(company=company, assigned_capabilities=capability).values_list("user_id", flat=True)
        for u in User.objects.filter(entity__company=company, capabilities=capability).exclude(pk__in=individually):
            u.capabilities.remove(capability)

        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.company.capability_removed",
            description=f"Capability {capability_code} removed from company {company.name}",
            company_id=company.id,
            actor_id=request.user.id,
            source_record_type="Company",
            source_record_id=company.id
        )
        return Response({"success": f"Capability {capability_code} removed successfully."})

    @action(detail=True, methods=["get"])
    def access(self, request, pk=None):
        """Everything the Access & Permissions page needs for one company (BR-TEN-006): its granted
        and default capabilities, those it may be given, and each user's individual grants."""
        from apps.tenant.capability_catalog import allowed_for, buyer_type_of, defaults_for, ensure_catalog_capabilities
        company = self.get_object()
        ensure_catalog_capabilities()
        members = CompanyUserMembership.objects.filter(company=company).select_related("user").prefetch_related("assigned_capabilities")
        known = {member.user_id for member in members}
        users = [{"membership_id": str(member.id), "user_id": str(member.user_id), "email": member.user.email,
                  "name": f"{member.user.first_name} {member.user.last_name}".strip() or member.user.email,
                  "status": member.status, "is_active": member.user.is_active, "is_company_admin": member.is_company_admin,
                  "assigned": sorted(cap.code for cap in member.assigned_capabilities.all())} for member in members]
        # Users without a membership row still belong to the company through their entity.
        for user in User.objects.filter(entity__company=company).exclude(pk__in=known):
            users.append({"membership_id": None, "user_id": str(user.pk), "email": user.email,
                          "name": f"{user.first_name} {user.last_name}".strip() or user.email, "status": "active" if user.is_active else "inactive",
                          "is_active": user.is_active, "is_company_admin": False, "assigned": []})
        return Response({
            "company": {"id": str(company.id), "name": company.name, "company_type": company.company_type,
                        "buyer_type": buyer_type_of(company), "status": company.status},
            "granted": sorted(company.capabilities.values_list("code", flat=True)),
            "defaults": defaults_for(company),
            "allowed": sorted(code for code in Capability.objects.filter(is_active=True).values_list("code", flat=True) if allowed_for(code, company)),
            "users": sorted(users, key=lambda row: row["name"].lower()),
        })

    @action(detail=True, methods=["post"])
    def set_capabilities(self, request, pk=None):
        """Save a company's whole permission set at once (BR-TEN-006): ``codes`` is the new set.
        Only permissions meant for the company type; each change permission brings the view
        permissions it needs. One audit record lists what was switched on and off."""
        import json
        from apps.tenant.capability_catalog import allowed_for, ensure_catalog_capabilities, entry, with_requirements
        from apps.tenant.services import log_tenant_audit
        company = self.get_object()
        codes = request.data.get("codes")
        if not isinstance(codes, list) or not all(isinstance(code, str) for code in codes):
            return Response({"error": "codes must be a list of capability codes."}, status=status.HTTP_400_BAD_REQUEST)
        ensure_catalog_capabilities()
        allowed = {code for code in Capability.objects.filter(is_active=True).values_list("code", flat=True) if allowed_for(code, company)}
        refused = sorted({entry(code)[0] for code in codes if code not in allowed})
        if refused:
            return Response({"error": "Not available for this company type: " + ", ".join(refused)}, status=status.HTTP_400_BAD_REQUEST)
        wanted = with_requirements(codes, allowed)
        before = set(company.capabilities.values_list("code", flat=True))
        company.capabilities.set(Capability.objects.filter(code__in=wanted))
        # Copies an earlier company grant left on users go with it, unless given to the user individually.
        dropped = Capability.objects.filter(code__in=before - wanted)
        individually = set(CompanyUserMembership.objects.filter(company=company).values_list("user_id", "assigned_capabilities__code"))
        for user in User.objects.filter(entity__company=company, capabilities__in=dropped).distinct():
            user.capabilities.remove(*[cap for cap in dropped if (user.pk, cap.code) not in individually])
        added, removed = sorted(wanted - before), sorted(before - wanted)
        if added or removed:
            log_tenant_audit(event_code="tenant.company.capabilities_set", description=json.dumps({"added": added, "removed": removed}),
                             company_id=company.id, actor_id=request.user.id, source_record_type="Company", source_record_id=company.id)
        return Response({"granted": sorted(wanted), "added": added, "removed": removed})

    @action(detail=True, methods=["get"])
    def access_history(self, request, pk=None):
        """Who changed this company's or its users' permissions, when, and what (latest 100)."""
        import json
        from apps.audit.models import AuditRecord
        from apps.tenant.capability_catalog import entry
        company = self.get_object()
        records = AuditRecord.objects.filter(company_scope_reference=company.id, event_code__in=[
            "tenant.company.capability_assigned", "tenant.company.capability_removed", "tenant.company.capabilities_reset",
            "tenant.company.capabilities_set", "tenant.user.capability_assigned", "tenant.user.capability_removed",
            "tenant.user.capabilities_set"]).order_by("-created_at")[:100]
        people = {str(row.pk): row.email for row in User.objects.filter(pk__in={r.actor_reference for r in records} | {r.source_record_id for r in records})}
        rows = []
        for record in records:
            try:
                detail = json.loads(record.event_description)
            except (TypeError, ValueError):
                detail = {}
            code = detail.get("capability") if isinstance(detail, dict) else None
            if not code and record.event_code.startswith("tenant.company.capability_"):
                code = record.event_description.split(" ")[1] if record.event_description.startswith("Capability ") else None
            added = detail.get("added", []) if isinstance(detail, dict) else []
            removed = detail.get("removed", []) if isinstance(detail, dict) else []
            if code:
                (added if record.event_code.endswith("assigned") else removed).append(code)
            rows.append({"at": record.created_at, "by": people.get(str(record.actor_reference), "CIXCI"),
                         "kind": record.event_code.split(".")[-1], "user": people.get(str(record.source_record_id)) if record.source_record_type == "User" else None,
                         "added": [entry(item)[0] for item in added], "removed": [entry(item)[0] for item in removed]})
        return Response(rows)

    @action(detail=False, methods=["get"])
    def access_summary(self, request):
        """For every buyer and vendor company: how many permissions differ from its defaults."""
        from apps.tenant.capability_catalog import defaults_for
        rows = []
        for company in Company.objects.filter(company_type__in=["buyer", "vendor"]).exclude(status=CompanyStatus.ARCHIVED).prefetch_related("capabilities"):
            granted = {cap.code for cap in company.capabilities.all()}
            defaults = set(defaults_for(company))
            rows.append({"id": str(company.id), "added": len(granted - defaults), "removed": len(defaults - granted)})
        return Response(rows)

    @action(detail=True, methods=["post"])
    def reset_capabilities(self, request, pk=None):
        """Put a company's capabilities back to the defaults of its type (BR-TEN-006)."""
        import json
        from apps.tenant.capability_catalog import defaults_for, ensure_catalog_capabilities
        from apps.tenant.services import log_tenant_audit
        company = self.get_object()
        ensure_catalog_capabilities()
        before = set(company.capabilities.values_list("code", flat=True))
        defaults = set(defaults_for(company))
        company.capabilities.set(Capability.objects.filter(code__in=defaults))
        log_tenant_audit(event_code="tenant.company.capabilities_reset",
                         description=json.dumps({"added": sorted(defaults - before), "removed": sorted(before - defaults)}),
                         company_id=company.id, actor_id=request.user.id, source_record_type="Company", source_record_id=company.id)
        return Response({"granted": sorted(defaults)})

    @action(detail=True, methods=["post"], url_path="update-regions")
    def update_regions(self, request, pk=None):
        """
        Activate or deactivate a region for a vendor company.
        Payload: { "action": "activate"|"deactivate", "region_code": "US", "reason": "..." }
        Calls handle_vendor_region_change() service.
        """
        company = self.get_object()
        if company.company_type != CompanyType.VENDOR:
            return Response(
                {"error": "Region updates are only supported for vendor companies."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        action_value = request.data.get("action")
        region_code = request.data.get("region_code")
        reason = request.data.get("reason", "")

        if action_value not in ("activate", "deactivate"):
            return Response(
                {"error": "action must be 'activate' or 'deactivate'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not region_code:
            return Response(
                {"error": "region_code is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from apps.tenant.services import handle_vendor_region_change
        event = handle_vendor_region_change(
            vendor_company_id=company.id,
            region_code=region_code,
            action=action_value,
            actor_reference=request.user.id,
            reason=reason,
        )

        from apps.tenant.serializers import RegionChangeEventSerializer
        return Response(RegionChangeEventSerializer(event).data, status=status.HTTP_200_OK)

    @extend_schema(request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="add-region")
    def add_region(self, request, pk=None):
        """
        Add a region to a vendor together with what the region needs (BR-REG-002).
        Payload: {
          "region_code": "CA", "reason": "...",
          "distribution_center": {"id": "<existing center>"} or the fields of a new center
            (name, address, country_code, contact_name, contact_email, contact_phone),
          "shipping_fee": {"keep_existing": true} or
            {"fee_type": "flat"|"per_product", "fee_amount": "5.00", "currency": "USD",
             "product_fees": [{"product_reference": "<id>", "fee_amount": "10.00"}]}
        }
        All of it is saved, or none of it.
        """
        from .region_setup import add_vendor_region
        from apps.pricing.api import VendorRegionalShippingFeeSerializer
        event, center, fee = add_vendor_region(self.get_object(), request.data, request)
        context = self.get_serializer_context()
        return Response({
            "event": RegionChangeEventSerializer(event).data,
            "distribution_center": DistributionCenterSerializer(center, context=context).data,
            "shipping_fee": VendorRegionalShippingFeeSerializer(fee, context=context).data,
        }, status=status.HTTP_200_OK)


class CompanyEntityViewSet(TenantScopedQuerysetMixin, CheckAccessMixin, viewsets.ModelViewSet):
    queryset = CompanyEntity.objects.select_related("company", "operating_region")
    serializer_class = CompanyEntitySerializer
    company_field = "company__id"   # Override for FK traversal
    action_capability_map = {
        "list": "tenant.entity.list",
        "retrieve": "tenant.entity.read",
        "create": "tenant.entity.create",
        "update": "tenant.entity.update",
        "partial_update": "tenant.entity.update",
        "destroy": "tenant.entity.delete",
    }

    def perform_create(self, serializer):
        from django.db import transaction
        from apps.audit.models import AuditRecord
        import json
        with transaction.atomic():
            record = serializer.save()
            AuditRecord.objects.create(event_code="tenant.entity.created",
                event_description=json.dumps({"company": str(record.company_id), "operating_region": str(record.operating_region_id or "")}),
                status="success", actor_reference=self.request.user.id, company_scope_reference=record.company_id,
                source_module="tenant", source_record_type="CompanyEntity", source_record_id=record.id)

    def perform_update(self, serializer):
        from django.db import transaction
        from apps.audit.models import AuditRecord
        from .regional_visibility import invalidate_regional_projections
        import json
        with transaction.atomic():
            before = str(serializer.instance.operating_region_id or "")
            record = serializer.save()
            after = str(record.operating_region_id or "")
            if before != after:
                AuditRecord.objects.create(
                    event_code="tenant.entity.operating_region_changed", event_description=json.dumps({"before": before, "after": after}),
                    status="success", actor_reference=self.request.user.id, company_scope_reference=record.company_id,
                    source_module="tenant", source_record_type="CompanyEntity", source_record_id=record.id,
                )
                invalidate_regional_projections(company_id=record.company_id, entity_id=record.id)

    def destroy(self, request, *args, **kwargs):
        from django.db.models.deletion import ProtectedError
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {"error": "Cannot delete entity because users are still assigned to it. Reassign or delete users first."},
                status=status.HTTP_400_BAD_REQUEST
            )


class UserViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    queryset = User.objects.select_related("entity__company").prefetch_related("capabilities")
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["entity__company", "entity", "is_active", "is_cixci_admin"]
    search_fields = ["email", "first_name", "last_name"]
    action_capability_map = {
        "list": "tenant.user.list",
        "retrieve": "tenant.user.read",
        "create": "tenant.user.create",
        "update": "tenant.user.update",
        "partial_update": "tenant.user.update",
        "destroy": "tenant.user.delete",
        "me": None,  # Always allowed for authenticated user
        "confirm_email": None,
        "verify_token": None,
        "request_password_reset": None,
        "verify_reset_token": None,
        "reset_password": None,
        "unsubscribe": None,
        "resubscribe": None,
    }

    def get_serializer_class(self):
        if self.action == "create":
            return UserCreateSerializer
        return UserSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return User.objects.none()

        company_param = self.request.query_params.get("company")
        from .removal import REMOVED_EMAIL_DOMAIN
        qs = qs.exclude(email__endswith="@" + REMOVED_EMAIL_DOMAIN)   # removed users, kept only for history
        if user.is_cixci_admin:
            if company_param:
                return qs.filter(entity__company_id=company_param)
            return qs
        return qs.filter(entity__company=user.company)

    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated])
    def me(self, request):
        """Return the authenticated user's own profile, with every capability the user has: given
        individually, to the company, or through the company membership (BR-TEN-006)."""
        from .services import effective_capabilities
        data = dict(UserSerializer(request.user).data)
        data["capabilities"] = CapabilitySerializer(effective_capabilities(request.user), many=True).data
        return Response(data)

    @action(detail=False, methods=["get"], permission_classes=[AllowAny])
    def verify_token(self, request):
        """Pre-validates an onboarding or invitation token and returns recipient details."""
        token = request.query_params.get("token")
        if not token:
            return Response({"valid": False, "error": "Activation token is required."}, status=status.HTTP_400_BAD_REQUEST)

        from apps.tenant.services import verify_onboarding_token
        from apps.tenant.models import UserInvitation, InvitationStatus
        from django.utils import timezone

        # 1. Check signed onboarding token
        user_id = verify_onboarding_token(token)
        if user_id:
            try:
                user = User.objects.get(id=user_id)
                return Response({
                    "valid": True,
                    "email": user.email,
                    "first_name": user.first_name or "",
                    "type": "direct_user"
                })
            except User.DoesNotExist:
                return Response({"valid": False, "error": "User does not exist."}, status=status.HTTP_404_NOT_FOUND)

        # 2. Check UserInvitation token
        inv = UserInvitation.objects.filter(token=token).first()
        if inv:
            if inv.status == InvitationStatus.REVOKED:
                return Response({"valid": False, "error": "This invitation has been revoked."}, status=status.HTTP_400_BAD_REQUEST)
            if inv.status == InvitationStatus.ACCEPTED:
                return Response({"valid": False, "error": "This invitation has already been accepted. You can log in."}, status=status.HTTP_400_BAD_REQUEST)
            if inv.expires_at <= timezone.now() or inv.status == InvitationStatus.EXPIRED:
                return Response({"valid": False, "error": "This invitation link has expired. Please ask for a new invite."}, status=status.HTTP_400_BAD_REQUEST)

            return Response({
                "valid": True,
                "email": inv.email,
                "first_name": inv.first_name or "",
                "company_name": inv.target_company.name if inv.target_company else "",
                "type": "invitation"
            })

        return Response({"valid": False, "error": "Activation link is invalid or has expired."}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=["post"], permission_classes=[AllowAny])
    def confirm_email(self, request):
        """Confirm email and set password using either a signed onboarding token or a UserInvitation token."""
        token = request.data.get("token")
        password = request.data.get("password")

        if not token or not password:
            return Response(
                {"error": "Both token and password are required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(password) < 8:
            return Response(
                {"error": "Password must be at least 8 characters long."},
                status=status.HTTP_400_BAD_REQUEST
            )

        from apps.tenant.services import verify_onboarding_token, accept_user_invitation, send_welcome_email
        from apps.tenant.models import UserInvitation

        # 1. Try signed onboarding token (direct user creation)
        user_id = verify_onboarding_token(token)
        if user_id:
            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                return Response(
                    {"error": "User does not exist."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            user.set_password(password)
            user.is_active = True
            user.save()
            try:
                send_welcome_email(user)
            except Exception as e:
                logger.error(f"Error sending welcome email to {user.email}: {e}")

            return Response({
                "success": True,
                "email": user.email,
                "message": "Account activated successfully. You can now log in."
            })

        # 2. Try UserInvitation token
        inv = UserInvitation.objects.filter(token=token).first()
        if inv:
            try:
                user = accept_user_invitation(token, password)
                if user:
                    try:
                        send_welcome_email(user)
                    except Exception as e:
                        logger.error(f"Error sending welcome email to {user.email}: {e}")

                return Response({
                    "success": True,
                    "email": user.email if user else inv.email,
                    "message": "Account activated successfully. You can now log in."
                })
            except Exception as e:
                return Response(
                    {"error": str(e)},
                    status=status.HTTP_400_BAD_REQUEST
                )

        return Response(
            {"error": "Activation link is invalid or has expired."},
            status=status.HTTP_400_BAD_REQUEST
        )

    @action(detail=False, methods=["post"], permission_classes=[AllowAny])
    def request_password_reset(self, request):
        """Initiate password reset flow: generates 60-min signed link and sends email."""
        email = (request.data.get("email") or "").strip().lower()
        if not email:
            return Response({"error": "Email is required."}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(email__iexact=email).first()
        if user and user.is_active:
            from apps.tenant.services import send_password_reset_email
            try:
                send_password_reset_email(user)
            except Exception as e:
                logger.error(f"Error sending password reset email to {email}: {e}")

        # Always return 200 to prevent user enumeration
        return Response({
            "detail": "If an active account exists for that email, a password reset link has been sent."
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=["get", "post"], permission_classes=[AllowAny])
    def verify_reset_token(self, request):
        """Verify that a password reset token is valid and unexpired (60-minute lifetime)."""
        token = request.query_params.get("token") or request.data.get("token")
        if not token:
            return Response({"valid": False, "error": "Token is required."}, status=status.HTTP_400_BAD_REQUEST)

        from apps.tenant.services import verify_password_reset_token
        user_id = verify_password_reset_token(token, max_age=3600)
        if not user_id:
            return Response(
                {"valid": False, "error": "Password reset link is invalid or has expired (links expire after 60 minutes)."},
                status=status.HTTP_400_BAD_REQUEST
            )

        user = User.objects.filter(id=user_id).first()
        if not user or not user.is_active:
            return Response(
                {"valid": False, "error": "Account is inactive or no longer exists."},
                status=status.HTTP_400_BAD_REQUEST
            )

        return Response({
            "valid": True,
            "email": user.email,
            "first_name": user.first_name or "",
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], permission_classes=[AllowAny])
    def reset_password(self, request):
        """Reset password using 60-minute signed token."""
        token = request.data.get("token")
        password = request.data.get("password")

        if not token or not password:
            return Response({"error": "Token and password are required."}, status=status.HTTP_400_BAD_REQUEST)

        from apps.tenant.services import reset_user_password
        try:
            user = reset_user_password(token, password)
            return Response({
                "success": True,
                "email": user.email,
                "message": "Password has been successfully reset. You can now log in."
            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=["post"], permission_classes=[AllowAny])
    def unsubscribe(self, request):
        """Send unsubscribe confirmation email matching CIXCI design."""
        email = (request.data.get("email") or "").strip().lower()
        if not email:
            return Response({"error": "Email is required."}, status=status.HTTP_400_BAD_REQUEST)

        from apps.tenant.services import send_unsubscribed_email
        user = User.objects.filter(email__iexact=email).first()
        first_name = user.first_name if user else (request.data.get("first_name") or "there")
        try:
            send_unsubscribed_email(email=email, first_name=first_name, user=user)
        except Exception as e:
            logger.error(f"Error sending unsubscribed email to {email}: {e}")

        return Response({
            "success": True,
            "message": f"Successfully unsubscribed {email}. Confirmation email sent."
        }, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], permission_classes=[AllowAny])
    def resubscribe(self, request):
        """Send welcome back email upon resubscribing matching CIXCI design."""
        email = (request.data.get("email") or "").strip().lower()
        if not email:
            return Response({"error": "Email is required."}, status=status.HTTP_400_BAD_REQUEST)

        from apps.tenant.services import send_welcome_back_email
        user = User.objects.filter(email__iexact=email).first()
        first_name = user.first_name if user else (request.data.get("first_name") or "there")
        try:
            send_welcome_back_email(email=email, first_name=first_name, user=user)
        except Exception as e:
            logger.error(f"Error sending welcome back email to {email}: {e}")

        return Response({
            "success": True,
            "message": f"Successfully resubscribed {email}. Welcome back email sent."
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def check_access(self, request, pk=None):
        """Perform a check_access call for a user (admin tool)."""
        capability = request.data.get("capability_code")
        if not capability:
            return Response({"error": "capability_code required"}, status=status.HTTP_400_BAD_REQUEST)

        target_user = self.get_object()
        result = check_access(target_user, capability)
        return Response({
            "granted": result.granted,
            "reason": result.reason,
            "capability_code": result.capability_code,
        })

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def destroy(self, request, *args, **kwargs):
        """Remove the user: deleted, or kept for history without access (result 'deleted' or 'deactivated')."""
        instance = self.get_object()
        self.perform_destroy(instance)
        return Response({"result": self._removal_result}, status=status.HTTP_200_OK)

    def perform_destroy(self, instance):
        """Delete the user, or keep the row for history with access and email released (BR-TEN-004).

        The last active company admin is protected unless a CIXCI admin removes them."""
        from rest_framework.exceptions import ValidationError
        from .removal import RemovalRefused, remove_user
        if instance.is_cixci_admin and not self.request.user.is_cixci_admin:
            raise ValidationError("Only a CIXCI admin can remove a CIXCI admin.")
        if not instance.is_cixci_admin and instance.company and not self.request.user.is_cixci_admin:
            if instance.capabilities.filter(code="tenant.company.update", is_active=True).exists():
                other_active_admins = User.objects.filter(
                    entity__company=instance.company,
                    is_active=True,
                    capabilities__code="tenant.company.update"
                ).exclude(id=instance.id)
                if not other_active_admins.exists():
                    raise ValidationError("Cannot deactivate or remove the last active administrator for the company.")
        try:
            self._removal_result = remove_user(instance, self.request.user)
        except RemovalRefused as error:
            raise ValidationError(str(error))


class CompanyRelationshipViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    queryset = CompanyRelationship.objects.select_related("buyer_company", "vendor_company")
    serializer_class = CompanyRelationshipSerializer
    action_capability_map = {
        "list": "tenant.relationship.list",
        "retrieve": "tenant.relationship.read",
        "create": "tenant.relationship.create",
        "update": "tenant.relationship.update",
        "partial_update": "tenant.relationship.update",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status", "buyer_company", "vendor_company"]

    def get_queryset(self):
        from django.db.models import Q
        rows = super().get_queryset()
        actor = self.request.user
        if check_access(actor, "tenant.relationship.read").reason == "cixci_admin":
            return rows
        company = getattr(actor, "company", None)
        return rows.filter(Q(buyer_company=company) | Q(vendor_company=company)) if company else rows.none()

    def _save_relationship(self, serializer):
        import json
        from django.db import transaction
        from apps.audit.models import AuditRecord
        from .regional_visibility import invalidate_regional_projections
        with transaction.atomic():
            before = CompanyRelationshipSerializer(serializer.instance, context={"request": self.request}).data if serializer.instance else None
            record = serializer.save()
            AuditRecord.objects.create(event_code="tenant.relationship.configured", event_description=json.dumps({"before": before, "after": serializer.data}, default=str),
                status="success", actor_reference=self.request.user.id, company_scope_reference=record.buyer_company_id,
                source_module="tenant", source_record_type="CompanyRelationship", source_record_id=record.id)
            invalidate_regional_projections(company_id=record.buyer_company_id)

    def perform_create(self, serializer):
        self._save_relationship(serializer)

    def perform_update(self, serializer):
        self._save_relationship(serializer)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """Approve a pending relationship."""
        result = check_access(request.user, "tenant.relationship.approve")
        if not result.granted:
            return Response({"error": result.reason}, status=status.HTTP_403_FORBIDDEN)

        rel = self.get_object()
        from django.utils import timezone
        rel.status = "active"
        rel.approved_at = timezone.now()
        rel.approved_by = request.user
        from django.db import transaction
        from apps.audit.models import AuditRecord
        from .regional_visibility import invalidate_regional_projections
        with transaction.atomic():
            rel.save()
            AuditRecord.objects.create(event_code="tenant.relationship.approved", event_description="Buyer/Vendor relationship approved",
                status="success", actor_reference=request.user.id, company_scope_reference=rel.buyer_company_id,
                source_module="tenant", source_record_type="CompanyRelationship", source_record_id=rel.id)
            invalidate_regional_projections(company_id=rel.buyer_company_id)
        return Response(CompanyRelationshipSerializer(rel, context={"request": request}).data)


from .models import ChildOnboardingRequest

class ChildOnboardingRequestViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    queryset = ChildOnboardingRequest.objects.select_related("parent_company", "requester")
    serializer_class = ChildOnboardingRequestSerializer
    action_capability_map = {
        "list": "tenant.child_onboarding.list",
        "retrieve": "tenant.child_onboarding.read",
        "create": "tenant.child_onboarding.create",
        "approve": "tenant.child_onboarding.approve",
        "reject": "tenant.child_onboarding.reject",
        "withdraw": "tenant.child_onboarding.withdraw",
    }

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return ChildOnboardingRequest.objects.none()
        if user.is_cixci_admin:
            return qs
        return qs.filter(parent_company=user.company)

    def perform_create(self, serializer):
        result = check_access(self.request.user, "tenant.child_onboarding.create")
        if not result.granted:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You do not have permission to submit a child onboarding request.")
            
        parent_company = self.request.user.company
        if not parent_company and serializer.validated_data.get("parent_company"):
            parent_company = serializer.validated_data.get("parent_company")
        if not parent_company:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"parent_company": "Parent company is required."})

        req = serializer.save(
            parent_company=parent_company,
            requester=self.request.user,
            status="submitted"
        )
        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.child_onboarding_request.submitted",
            description=f"Child onboarding request submitted for {req.company_name}",
            company_id=req.parent_company_id,
            actor_id=self.request.user.id,
            source_record_type="ChildOnboardingRequest",
            source_record_id=req.id
        )

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        result = check_access(request.user, "tenant.child_onboarding.approve")
        if not result.granted:
            return Response({"error": result.reason}, status=status.HTTP_403_FORBIDDEN)

        req = self.get_object()
        if req.status != "submitted":
            return Response({"error": "Only submitted requests can be approved."}, status=status.HTTP_400_BAD_REQUEST)

        from django.utils import timezone
        req.status = "approved"
        req.decision_by = request.user
        req.decision_timestamp = timezone.now()
        req.save()

        # Create child company in pending_setup
        from apps.tenant.models import BuyerPricingMode
        from apps.pricing.services import standard_buyer_commission_percentage
        pricing_mode = (BuyerPricingMode.CUSTOM if req.commission_percentage != standard_buyer_commission_percentage()
            else BuyerPricingMode.STANDARD)
        child_company = Company.objects.create(
            name=req.company_name,
            company_type=CompanyType.BUYER if req.parent_company.company_type == CompanyType.BUYER else CompanyType.VENDOR,
            status=CompanyStatus.PENDING_SETUP,
            parent_company=req.parent_company,
            website=req.website,
            business_email_domain=req.business_email_domain,
            primary_contact_name=req.primary_contact,
            slug=f"child-{req.company_name.lower().replace(' ', '-')}",
            commission_percentage=req.commission_percentage,
            buyer_pricing_mode=pricing_mode,
        )

        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.child_onboarding_request.approved",
            description=f"Child onboarding request approved for {req.company_name}",
            company_id=req.parent_company_id,
            actor_id=request.user.id,
            source_record_type="ChildOnboardingRequest",
            source_record_id=req.id
        )
        log_tenant_audit(
            event_code="tenant.company.created",
            description=f"Child company {child_company.name} created via approved request",
            company_id=child_company.id,
            actor_id=request.user.id,
            source_record_type="Company",
            source_record_id=child_company.id
        )

        return Response(ChildOnboardingRequestSerializer(req).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        result = check_access(request.user, "tenant.child_onboarding.reject")
        if not result.granted:
            return Response({"error": result.reason}, status=status.HTTP_403_FORBIDDEN)

        req = self.get_object()
        if req.status != "submitted":
            return Response({"error": "Only submitted requests can be rejected."}, status=status.HTTP_400_BAD_REQUEST)

        reason = request.data.get("rejection_reason", "")
        from django.utils import timezone
        req.status = "rejected"
        req.rejection_reason = reason
        req.decision_by = request.user
        req.decision_timestamp = timezone.now()
        req.save()

        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.child_onboarding_request.rejected",
            description=f"Child onboarding request rejected for {req.company_name}. Reason: {reason}",
            company_id=req.parent_company_id,
            actor_id=request.user.id,
            source_record_type="ChildOnboardingRequest",
            source_record_id=req.id
        )
        return Response(ChildOnboardingRequestSerializer(req).data)

    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        result = check_access(request.user, "tenant.child_onboarding.withdraw")
        if not result.granted:
            return Response({"error": result.reason}, status=status.HTTP_403_FORBIDDEN)

        req = self.get_object()
        if req.status != "submitted":
            return Response({"error": "Only submitted requests can be withdrawn."}, status=status.HTTP_400_BAD_REQUEST)

        req.status = "withdrawn"
        req.save()

        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.child_onboarding_request.withdrawn",
            description=f"Child onboarding request withdrawn for {req.company_name}",
            company_id=req.parent_company_id,
            actor_id=request.user.id,
            source_record_type="ChildOnboardingRequest",
            source_record_id=req.id
        )
        return Response(ChildOnboardingRequestSerializer(req).data)


class CapabilityViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Capability.objects.filter(is_active=True).order_by('code')
    serializer_class = CapabilitySerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    @action(detail=False, methods=["get"])
    def catalog(self, request):
        """Every capability with a readable name, description, whom it is for, its group and the
        company types it is a default for, plus the group order (BR-TEN-006)."""
        from .capability_catalog import GROUP_ORDER, describe, ensure_catalog_capabilities
        ensure_catalog_capabilities()
        return Response({"groups": GROUP_ORDER,
                         "capabilities": [describe(cap) for cap in Capability.objects.filter(is_active=True).order_by("code")]})


from rest_framework.permissions import AllowAny
from .models import UserInvitation, CompanyUserMembership
from .serializers import UserInvitationSerializer, CompanyUserMembershipSerializer
from .services import (
    create_user_invitation, resend_user_invitation, revoke_user_invitation,
    accept_user_invitation, update_user_lifecycle, grant_company_admin,
    revoke_company_admin, system_admin_hierarchy_transfer
)

class UserInvitationViewSet(viewsets.ModelViewSet):
    queryset = UserInvitation.objects.all().order_by("-created_at")
    serializer_class = UserInvitationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if getattr(user, "is_cixci_admin", False):
            return UserInvitation.objects.all().order_by("-created_at")
        if user.company:
            return UserInvitation.objects.filter(target_company=user.company).order_by("-created_at")
        return UserInvitation.objects.none()

    def perform_create(self, serializer):
        target_company = serializer.validated_data.get("target_company")
        if not target_company and self.request.user.company:
            target_company = self.request.user.company
        if not target_company:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"target_company": "target_company is required"})

        email = serializer.validated_data.get("email")
        first_name = serializer.validated_data.get("first_name", "")
        last_name = serializer.validated_data.get("last_name", "")
        role_bundle = serializer.validated_data.get("role_bundle", "standard_user")
        job_title = serializer.validated_data.get("job_title", "")
        phone_number = serializer.validated_data.get("phone_number", "")
        entity = serializer.validated_data.get("target_entity")

        inv = create_user_invitation(
            actor=self.request.user,
            target_company=target_company,
            email=email,
            first_name=first_name,
            last_name=last_name,
            role_bundle=role_bundle,
            job_title=job_title,
            phone_number=phone_number,
            entity_id=entity.id if entity else None
        )
        serializer.instance = inv

    @action(detail=False, methods=["post"])
    def invite(self, request):
        target_company_id = request.data.get("target_company") or (request.user.company.id if request.user.company else None)
        if not target_company_id:
            return Response({"error": "target_company is required"}, status=status.HTTP_400_BAD_REQUEST)

        company = Company.objects.get(id=target_company_id)
        email = request.data.get("email")
        first_name = request.data.get("first_name", "")
        last_name = request.data.get("last_name", "")
        role_bundle = request.data.get("role_bundle", "standard_user")
        job_title = request.data.get("job_title", "")
        phone_number = request.data.get("phone_number", "")
        assigned_caps = request.data.get("assigned_capabilities", [])

        try:
            inv = create_user_invitation(
                actor=request.user,
                target_company=company,
                email=email,
                first_name=first_name,
                last_name=last_name,
                role_bundle=role_bundle,
                assigned_capability_codes=assigned_caps,
                job_title=job_title,
                phone_number=phone_number
            )
            return Response(UserInvitationSerializer(inv).data, status=status.HTTP_201_CREATED)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=["post"])
    def resend(self, request, pk=None):
        try:
            inv = resend_user_invitation(request.user, pk)
            return Response(UserInvitationSerializer(inv).data)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        try:
            inv = revoke_user_invitation(request.user, pk)
            return Response(UserInvitationSerializer(inv).data)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=["post"], permission_classes=[AllowAny])
    def accept(self, request):
        token = request.data.get("token")
        password = request.data.get("password")
        if not token or not password:
            return Response({"error": "token and password are required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = accept_user_invitation(token, password)
            return Response({"detail": "Invitation accepted successfully.", "email": user.email}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class CompanyUserMembershipViewSet(viewsets.ModelViewSet):
    queryset = CompanyUserMembership.objects.all().order_by("-created_at")
    serializer_class = CompanyUserMembershipSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if getattr(user, "is_cixci_admin", False):
            return CompanyUserMembership.objects.all().order_by("-created_at")
        if user.company:
            return CompanyUserMembership.objects.filter(company=user.company).order_by("-created_at")
        return CompanyUserMembership.objects.none()

    @action(detail=True, methods=["post"])
    def lifecycle(self, request, pk=None):
        new_status = request.data.get("status")
        if new_status not in ("active", "suspended", "deactivated"):
            return Response({"error": "Invalid status value"}, status=status.HTTP_400_BAD_REQUEST)

        mem = self.get_object()
        try:
            updated = update_user_lifecycle(request.user, mem.user.id, new_status)
            return Response(CompanyUserMembershipSerializer(updated).data)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=["post"], url_path="grant-admin")
    def grant_admin(self, request, pk=None):
        mem = self.get_object()
        try:
            updated = grant_company_admin(request.user, mem.user.id)
            return Response(CompanyUserMembershipSerializer(updated).data)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=["post"], url_path="revoke-admin")
    def revoke_admin(self, request, pk=None):
        mem = self.get_object()
        try:
            updated = revoke_company_admin(request.user, mem.user.id)
            return Response(CompanyUserMembershipSerializer(updated).data)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=["post"], url_path="system-admin-transfer")
    def system_admin_transfer(self, request):
        target_user_id = request.data.get("user_id")
        new_company_id = request.data.get("new_company_id")
        reason = request.data.get("reason", "System Admin Hierarchy Transfer")

        try:
            mem = system_admin_hierarchy_transfer(request.user, target_user_id, new_company_id, reason)
            return Response(CompanyUserMembershipSerializer(mem).data)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=["post"], url_path="assign-capability")
    def assign_capability(self, request, pk=None):
        mem = self.get_object()
        capability_code = request.data.get("capability_code")
        if not capability_code:
            return Response({"error": "capability_code is required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            capability = Capability.objects.get(code=capability_code)
        except Capability.DoesNotExist:
            return Response({"error": "Capability not found"}, status=status.HTTP_404_NOT_FOUND)

        denied = _membership_access_denied(request, mem, capability_code)
        if denied:
            return denied
        mem.assigned_capabilities.add(capability)
        mem.user.capabilities.add(capability)
        _audit_member_capability(request, mem, capability_code, "assigned")
        return Response(CompanyUserMembershipSerializer(mem).data)

    @action(detail=True, methods=["post"], url_path="set-capabilities")
    def set_capabilities(self, request, pk=None):
        """Save a user's individual permissions at once (BR-TEN-006): ``codes`` is the new set. Same
        audience rule as company access; each change permission brings the view permissions it needs
        unless the company already has them."""
        import json
        from .capability_catalog import allowed_for, entry, with_requirements
        from .services import log_tenant_audit
        mem = self.get_object()
        codes = request.data.get("codes")
        if not isinstance(codes, list) or not all(isinstance(code, str) for code in codes):
            return Response({"error": "codes must be a list of capability codes."}, status=status.HTTP_400_BAD_REQUEST)
        if not request.user.is_cixci_admin and not check_access(request.user, "company_user_management.manage_user_access",
                                                                  company_id=mem.company_id).granted:
            return Response({"error": "You cannot change team members' access."}, status=status.HTTP_403_FORBIDDEN)
        refused = sorted({entry(code)[0] for code in codes if not allowed_for(code, mem.company)})
        if refused:
            return Response({"error": "Not available for this company type: " + ", ".join(refused)}, status=status.HTTP_400_BAD_REQUEST)
        company_codes = set(mem.company.capabilities.values_list("code", flat=True))
        allowed = {code for code in Capability.objects.filter(is_active=True).values_list("code", flat=True) if allowed_for(code, mem.company)}
        wanted = with_requirements(codes, allowed) - company_codes | (set(codes) & company_codes)
        before = set(mem.assigned_capabilities.values_list("code", flat=True))
        caps = Capability.objects.filter(code__in=wanted)
        mem.assigned_capabilities.set(caps)
        dropped = Capability.objects.filter(code__in=before - wanted)
        mem.user.capabilities.remove(*dropped)
        mem.user.capabilities.add(*caps)
        added, removed = sorted(wanted - before), sorted(before - wanted)
        if added or removed:
            log_tenant_audit(event_code="tenant.user.capabilities_set",
                             description=json.dumps({"user_id": str(mem.user_id), "added": added, "removed": removed}),
                             company_id=mem.company_id, actor_id=request.user.id, source_record_type="User", source_record_id=mem.user_id)
        return Response(CompanyUserMembershipSerializer(mem).data)

    @action(detail=True, methods=["post"], url_path="remove-capability")
    def remove_capability(self, request, pk=None):
        mem = self.get_object()
        capability_code = request.data.get("capability_code")
        if not capability_code:
            return Response({"error": "capability_code is required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            capability = Capability.objects.get(code=capability_code)
        except Capability.DoesNotExist:
            return Response({"error": "Capability not found"}, status=status.HTTP_404_NOT_FOUND)

        if not request.user.is_cixci_admin and not check_access(request.user, "company_user_management.manage_user_access",
                                                                  company_id=mem.company_id).granted:
            return Response({"error": "You cannot change team members' access."}, status=status.HTTP_403_FORBIDDEN)
        mem.assigned_capabilities.remove(capability)
        mem.user.capabilities.remove(capability)
        _audit_member_capability(request, mem, capability_code, "removed")
        return Response(CompanyUserMembershipSerializer(mem).data)


def _membership_access_denied(request, mem, capability_code):
    """A user's individual grant must be meant for the company type (BR-TEN-006), and only a CIXCI
    admin or someone who may manage the team's access can give it."""
    from .capability_catalog import allowed_for, entry
    if not request.user.is_cixci_admin and not check_access(request.user, "company_user_management.manage_user_access",
                                                              company_id=mem.company_id).granted:
        return Response({"error": "You cannot change team members' access."}, status=status.HTTP_403_FORBIDDEN)
    if not allowed_for(capability_code, mem.company):
        return Response({"error": f"\"{entry(capability_code)[0]}\" is not available for this company type."},
                        status=status.HTTP_400_BAD_REQUEST)
    return None


def _audit_member_capability(request, mem, capability_code, change):
    import json
    from .services import log_tenant_audit
    log_tenant_audit(event_code=f"tenant.user.capability_{change}",
                     description=json.dumps({"user_id": str(mem.user_id), "capability": capability_code}),
                     company_id=mem.company_id, actor_id=request.user.id, source_record_type="User", source_record_id=mem.user_id)


class DistributionCenterViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    """
    CRUD for vendor distribution centers.
    DC creation does NOT automatically expand vendor regions.
    """
    queryset = DistributionCenter.objects.select_related("vendor_company")
    serializer_class = DistributionCenterSerializer
    action_capability_map = {
        "list": "tenant.distribution_center.list",
        "retrieve": "tenant.distribution_center.read",
        "create": "tenant.distribution_center.create",
        "update": "tenant.distribution_center.update",
        "partial_update": "tenant.distribution_center.update",
        "destroy": "tenant.distribution_center.delete",
        "review_region_config": "tenant.distribution_center.update",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company", "status", "region_code"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return DistributionCenter.objects.none()
        if getattr(user, "is_cixci_admin", False):
            return qs
        company = getattr(user, "company", None) or (
            user.entity.company if getattr(user, "entity", None) else None
        )
        if not company:
            return DistributionCenter.objects.none()
        if company.company_type == "vendor":
            return qs.filter(vendor_company=company)
        return DistributionCenter.objects.none()

    def perform_create(self, serializer):
        dc = serializer.save()
        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.distribution_center.created",
            description=f"Distribution center '{dc.name}' created for {dc.vendor_company.name}",
            company_id=dc.vendor_company_id,
            actor_id=self.request.user.id,
            source_record_type="DistributionCenter",
            source_record_id=dc.id,
        )

    def perform_update(self, serializer):
        import json
        previous = {field: getattr(serializer.instance, field) for field in serializer.validated_data}
        dc = serializer.save()
        changed = sorted(field for field, value in previous.items() if getattr(dc, field) != value)
        if changed:
            from apps.tenant.services import log_tenant_audit
            log_tenant_audit(
                event_code="tenant.distribution_center.updated",
                description=json.dumps({"changed_fields": changed}),
                company_id=dc.vendor_company_id,
                actor_id=self.request.user.id,
                source_record_type="DistributionCenter",
                source_record_id=dc.id,
            )

    def perform_destroy(self, instance):
        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.distribution_center.deleted",
            description=f"Distribution center '{instance.name}' deleted for {instance.vendor_company.name}",
            company_id=instance.vendor_company_id,
            actor_id=self.request.user.id,
            source_record_type="DistributionCenter",
            source_record_id=instance.id,
        )
        instance.delete()

    @action(detail=True, methods=["post"], url_path="review-region-config")
    def review_region_config(self, request, pk=None):
        """Admin-only action to clear the region_configuration_required flag."""
        if not getattr(request.user, "is_cixci_admin", False):
            return Response(
                {"error": "Only CIXCI system admins can review region configurations."},
                status=status.HTTP_403_FORBIDDEN,
            )
        dc = self.get_object()
        from django.utils import timezone as tz
        dc.region_configuration_required = False
        dc.region_configuration_reviewed_at = tz.now()
        dc.region_configuration_reviewed_by = request.user.id
        dc.save()

        from apps.tenant.services import log_tenant_audit
        log_tenant_audit(
            event_code="tenant.distribution_center.region_config_reviewed",
            description=f"Region config reviewed for DC '{dc.name}'",
            company_id=dc.vendor_company_id,
            actor_id=request.user.id,
            source_record_type="DistributionCenter",
            source_record_id=dc.id,
        )
        return Response(DistributionCenterSerializer(dc).data)


class RegionChangeEventViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    """Read-only access to the region change event log."""
    queryset = RegionChangeEvent.objects.select_related("vendor_company")
    serializer_class = RegionChangeEventSerializer
    action_capability_map = {
        "list": "tenant.region_event.list",
        "retrieve": "tenant.region_event.read",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company", "region_code", "action"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if not user or user.is_anonymous:
            return RegionChangeEvent.objects.none()
        if getattr(user, "is_cixci_admin", False):
            return qs
        company = getattr(user, "company", None) or (
            user.entity.company if getattr(user, "entity", None) else None
        )
        if not company:
            return RegionChangeEvent.objects.none()
        if company.company_type == "vendor":
            return qs.filter(vendor_company=company)
        return RegionChangeEvent.objects.none()

