"""Who may use the Marketing Studio (BR-MKT-001).

Three gates, all checked on the server for every call: the platform switch, the buyer company's
entitlement (both set by a CIXCI admin) and the user's capability. A capability alone is not the
switch because a Company Admin passes every capability meant for its company type.
"""
import json
import uuid

from rest_framework.exceptions import PermissionDenied

from .models import StudioEntitlement, StudioSettings

VIEW = "marketing.studio.view"
CREATE = "marketing.studio.create"
APPROVE = "marketing.studio.approve"
PUBLISH = "marketing.studio.publish"
CONNECT = "marketing.studio.connect"
BRAND = "marketing.studio.brand"
CAPABILITIES = (VIEW, CREATE, APPROVE, PUBLISH, CONNECT, BRAND)


def platform_enabled():
    return StudioSettings.objects.filter(pk=1, is_enabled=True).exists()


def company_entitled(company_id):
    return StudioEntitlement.objects.filter(company_reference=company_id, is_enabled=True).exists()


def buyer_entity(user):
    """The user's entity when the user belongs to a buyer company, else None."""
    entity = getattr(user, "entity", None)
    if not entity or getattr(user, "is_cixci_admin", False) or entity.company.company_type != "buyer":
        return None
    return entity


def closed_reason(entity):
    """Why the studio is closed for this entity; empty when it is open."""
    if not platform_enabled():
        return "Marketing Studio is switched off."
    if entity.company.status != "active" or entity.status != "active":
        return "This company is not active."
    if not company_entitled(entity.company_id):
        return "Marketing Studio is not switched on for this company."
    return ""


def granted(user, capability):
    from apps.tenant.services import check_access
    entity = user.entity
    return check_access(user, capability, company_id=entity.company_id).granted


def studio_entity(request, capability=VIEW):
    """The caller's buyer entity, or PermissionDenied with the reason."""
    entity = buyer_entity(request.user)
    if entity is None:
        raise PermissionDenied("Marketing Studio is for buyer accounts.")
    reason = closed_reason(entity)
    if reason:
        raise PermissionDenied(reason)
    if not granted(request.user, capability):
        raise PermissionDenied("You do not have permission for this in Marketing Studio.")
    return entity


def audit(event, entity, actor_id, record_type, record_id=None, status="success", **details):
    from apps.audit.models import AuditRecord
    AuditRecord.objects.create(
        event_code="marketing." + event, actor_reference=actor_id,
        company_scope_reference=entity.company_id if entity is not None else uuid.UUID(int=0),
        source_module="marketing", source_record_type=record_type, source_record_id=record_id, status=status,
        event_description=json.dumps({"entity": str(entity.id) if entity is not None else None, **details}, default=str))
