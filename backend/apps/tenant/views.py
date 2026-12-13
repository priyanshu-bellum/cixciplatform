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

        import json
        buyer_type = None
        if company.external_id:
            try:
                meta = json.loads(company.external_id)
                buyer_type = meta.get("buyer_type")
            except Exception:
                pass

        from apps.tenant.services import is_capability_allowed_for_company
        if not is_capability_allowed_for_company(capability_code, company.company_type, buyer_type):
            return Response(
                {"error": f"Capability {capability_code} is not allowed for this company type or buyer type."},
                status=status.HTTP_400_BAD_REQUEST
            )

        company.capabilities.add(capability)
        for u in User.objects.filter(entity__company=company):
            u.capabilities.add(capability)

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
        for u in User.objects.filter(entity__company=company):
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
        """Return the authenticated user's own profile."""
        serializer = UserSerializer(request.user)
        return Response(serializer.data)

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

        mem.assigned_capabilities.add(capability)
        mem.user.capabilities.add(capability)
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

        mem.assigned_capabilities.remove(capability)
        mem.user.capabilities.remove(capability)
        return Response(CompanyUserMembershipSerializer(mem).data)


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

