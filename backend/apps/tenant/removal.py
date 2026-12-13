"""CIXCI admin removal of a company (buyer, vendor or any other type) and of a single user (BR-TEN-004).

Company
- Named on business history (orders, purchase orders, shipments, invoices, vendor finance):
  archived. The company leaves every company list and picker, its users are removed (below),
  entities are retired, invitations revoked, API keys turned off, relationships terminated and,
  for a vendor, its products are archived (not for sale) and its catalog sync is turned off.
  The history keeps the company id and name.
- No history: deleted. Its products with their images, catalog feed rows, relationships,
  entities, memberships, invitations and the rows scoped to it in the other modules, then the
  company row. Audit records are kept.
- A delete that still hits a protected link is rolled back and the company is archived instead.
- Refused: the CIXCI internal company and a parent that still has child companies.

User
- Named in the audit log as an actor, or on a protected link: removed but kept for history.
  Inactive, email released (so the address can be invited again), password unusable,
  capabilities and memberships removed. The name stays on the history it made.
- Otherwise deleted.
- CIXCI admins are never removed as part of a company; nobody can remove themselves.
"""
from django.apps import apps
from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError, RestrictedError

REMOVED_EMAIL_DOMAIN = "removed.cixci.invalid"

# Business history: these records keep naming the company after it is gone.
HISTORY_APPS = {"routing", "procurement", "invoicing", "fulfillment"}
HISTORY_MODELS = {"integration.SupplierOrderDispatch", "integration.VendorFinanceRecord",
                  "integration.VendorReturnRecord", "integration.VendorFinanceRecordVersion"}
COMPANY_FIELDS = {"company_scope_reference", "buyer_reference", "buyer_company_reference", "vendor_company_reference",
                  "company_reference", "vendor_company", "buyer_company", "actor_company"}
# Never swept by a company delete: the audit log, media (images go with their products) and the
# tenant records removed explicitly below.
KEEP_APPS = {"audit", "media", "tenant", "admin", "auth", "contenttypes", "sessions", "django_celery_beat",
             "token_blacklist"}


class RemovalRefused(Exception):
    pass


class HistoryTouched(Exception):
    pass


def _history_totals():
    return {model._meta.label: model.objects.count() for model in apps.get_models()
            if model._meta.app_label in HISTORY_APPS or model._meta.label in HISTORY_MODELS}


def _company_columns(model):
    return [field.attname for field in model._meta.concrete_fields if field.name in COMPANY_FIELDS]


def _matching(company_id, history):
    """[(model, queryset)] of rows that name the company, in history apps or in the other apps."""
    rows = []
    for model in apps.get_models():
        label, app = model._meta.label, model._meta.app_label
        is_history = app in HISTORY_APPS or label in HISTORY_MODELS
        if is_history != history or (not history and (app in KEEP_APPS or label == "catalog.Product")):
            continue
        if model._meta.proxy or not model._meta.managed:
            continue
        columns = _company_columns(model)
        if columns:
            query = Q()
            for column in columns:
                query |= Q(**{column: company_id})
            rows.append((model, model.objects.filter(query)))
    return rows


def company_history(company):
    """{model label: rows} of business history that names the company."""
    counts = {}
    for model, queryset in _matching(company.id, history=True):
        count = queryset.count()
        if count:
            counts[model._meta.verbose_name_plural.capitalize()] = count
    return counts


def _company_products(company):
    from apps.catalog.models import Product
    return Product.objects.filter(Q(vendor_company_reference=company.id) | Q(company_scope_reference=company.id))


def _company_users(company):
    from .models import User
    return User.objects.filter(Q(entity__company=company) | Q(company_memberships__company=company)).distinct()


def _refusal(company, actor):
    from .models import CompanyType
    if company.company_type == CompanyType.CIXCI_INTERNAL:
        return "The CIXCI internal company cannot be removed."
    if company.child_companies.exists():
        return "Remove this company's child companies first."
    if actor and _company_users(company).filter(pk=actor.pk).exists() and not actor.is_cixci_admin:
        return "You cannot remove your own company."
    return None


def company_removal_preview(company, actor=None):
    """What removing the company would do, without changing anything."""
    from .models import CompanyEntity
    history = company_history(company)
    users = _company_users(company).filter(is_cixci_admin=False)
    return {
        "company": {"id": str(company.id), "name": company.name, "company_type": company.company_type},
        "mode": "archive" if history else "delete",
        "refused": _refusal(company, actor),
        "history": history,
        "users": users.count(),
        "entities": CompanyEntity.objects.filter(company=company).count(),
        "products": _company_products(company).count(),
    }


def remove_company(company, actor):
    """Archive or delete the company (see module docstring). Returns {'mode': ..., 'counts': {...}}."""
    refused = _refusal(company, actor)
    if refused:
        raise RemovalRefused(refused)
    if company_history(company):
        return {"mode": "archive", "counts": _archive_company(company, actor)}
    files = []
    try:
        with transaction.atomic():
            before = _history_totals()
            counts, files = _delete_company(company, actor)
            if _history_totals() != before:
                raise HistoryTouched()
    except (ProtectedError, RestrictedError, HistoryTouched) as error:
        if isinstance(error, HistoryTouched):
            reason = "the delete would have removed business history"
        else:
            objects = error.protected_objects if isinstance(error, ProtectedError) else error.restricted_objects
            reason = "still linked: " + ", ".join(sorted({str(obj._meta.verbose_name_plural) for obj in objects}))
        return {"mode": "archive", "counts": _archive_company(company, actor, reason=reason)}
    if files:
        from apps.catalog.management.commands.purge_vendor_products import Command as PurgeProducts
        transaction.on_commit(lambda: PurgeProducts._remove_files(files))
    return {"mode": "delete", "counts": counts}


def _remove_company_users(company, actor, delete_entities):
    removed, kept = 0, 0
    for user in _company_users(company).filter(is_cixci_admin=False):
        if actor and user.pk == actor.pk:
            continue
        # A user who still works for another company only loses this one.
        from .models import CompanyUserMembership
        other = CompanyUserMembership.objects.filter(user=user, status="active").exclude(company=company).exists()
        if other:
            CompanyUserMembership.objects.filter(user=user, company=company).delete()
            if user.entity_id and user.entity.company_id == company.id:
                type(user).objects.filter(pk=user.pk).update(entity=None)
            continue
        result = remove_user(user, actor, clear_entity=delete_entities, audit=False)
        removed += result == "deleted"
        kept += result == "deactivated"
    return {"users deleted": removed, "users removed (kept for history)": kept}


@transaction.atomic
def _archive_company(company, actor, reason="named on business history"):
    from apps.catalog.models import ProductStatus, SellingStatus
    from apps.integration.models import CompanyAPIKey, VendorCatalogConnection
    from .models import (Company, CompanyEntity, CompanyRelationship, CompanyStatus, EntityStatus, InvitationStatus,
                         RelationshipStatus, UserInvitation)
    from .services import log_tenant_audit
    counts = _remove_company_users(company, actor, delete_entities=False)
    counts["entities retired"] = CompanyEntity.objects.filter(company=company).update(status=EntityStatus.RETIRED)
    counts["invitations revoked"] = UserInvitation.objects.filter(
        target_company=company, status=InvitationStatus.PENDING).update(status=InvitationStatus.REVOKED)
    counts["API keys turned off"] = CompanyAPIKey.objects.filter(company_scope_reference=company.id, is_active=True).update(is_active=False)
    counts["relationships terminated"] = CompanyRelationship.objects.filter(
        Q(buyer_company=company) | Q(vendor_company=company)).exclude(status=RelationshipStatus.TERMINATED).update(
        status=RelationshipStatus.TERMINATED)
    counts["products archived"] = _company_products(company).exclude(status=ProductStatus.ARCHIVED).update(
        status=ProductStatus.ARCHIVED, selling_status=SellingStatus.NOT_FOR_SALE)
    counts["catalog syncs turned off"] = VendorCatalogConnection.objects.filter(
        vendor_company=company, schedule_enabled=True).update(schedule_enabled=False)
    Company.objects.filter(pk=company.pk).update(status=CompanyStatus.ARCHIVED)
    log_tenant_audit("tenant.company.archived", f"Company {company.name} archived by a CIXCI admin ({reason}).",
                     company.id, actor)
    return counts


def _delete_company(company, actor):
    from apps.catalog.management.commands.purge_vendor_products import Command as PurgeProducts
    from apps.integration.models import VendorCatalogBudget, VendorCatalogConnection, VendorCatalogItem, VendorCatalogSyncRun
    from .models import (CapabilityDelegationEvidence, ChildOnboardingRequest, Company, CompanyEntity, CompanyRelationship,
                         CompanyUserMembership, DistributionCenter, RegionChangeEvent, User, UserInvitation)
    from .services import log_tenant_audit
    log_tenant_audit("tenant.company.deleted", f"Company {company.name} ({company.company_type}) deleted by a CIXCI admin.",
                     company.id, actor)
    counts, files = {}, []
    product_ids = list(_company_products(company).values_list("id", flat=True))
    if product_ids:
        product_counts, files = PurgeProducts()._delete(company, product_ids, {"apply": False, "keep_sync": True})
        counts["products"] = len(product_ids)
        counts["product images"] = product_counts.get("images", 0)
    connections = VendorCatalogConnection.objects.filter(vendor_company=company)
    VendorCatalogItem.objects.filter(connection__in=connections).delete()
    VendorCatalogSyncRun.objects.filter(connection__in=connections).delete()
    counts["catalog connections"] = connections.delete()[0]
    VendorCatalogBudget.objects.filter(vendor_company=company).delete()
    counts["relationships"] = CompanyRelationship.objects.filter(Q(buyer_company=company) | Q(vendor_company=company)).delete()[0]
    counts.update(_remove_company_users(company, actor, delete_entities=True))
    CompanyUserMembership.objects.filter(company=company).delete()
    UserInvitation.objects.filter(target_company=company).delete()
    CapabilityDelegationEvidence.objects.filter(company=company).delete()
    ChildOnboardingRequest.objects.filter(parent_company=company).delete()
    counts["distribution centers"] = DistributionCenter.objects.filter(vendor_company=company).delete()[0]
    RegionChangeEvent.objects.filter(vendor_company=company).delete()
    counts["other rows scoped to the company"] = _delete_scoped_rows(company.id)
    entities = CompanyEntity.objects.filter(company=company)
    User.objects.filter(entity__in=entities).update(entity=None)
    counts["entities"] = entities.delete()[0]
    Company.objects.filter(pk=company.pk).delete()
    return counts, files


def _delete_scoped_rows(company_id):
    """Delete the company's rows in the other modules; a table protected by another one is retried after it."""
    pending, deleted = [queryset for _model, queryset in _matching(company_id, history=False)], 0
    while pending:
        blocked, last_error = [], None
        for queryset in pending:
            try:
                with transaction.atomic():
                    deleted += queryset.delete()[0]
            except (ProtectedError, RestrictedError) as error:
                blocked.append(queryset)
                last_error = error
        if len(blocked) == len(pending):
            raise last_error
        pending = blocked
    return deleted


def released_email(user):
    return f"user-{user.pk.hex[:12]}@{REMOVED_EMAIL_DOMAIN}"


def user_has_history(user):
    from apps.audit.models import AuditRecord
    return AuditRecord.objects.filter(actor_reference=user.pk).exists()


def remove_user(user, actor, clear_entity=False, audit=True):
    """Delete the user, or keep the row for history with access and email released. Returns 'deleted' or 'deactivated'."""
    from .services import log_tenant_audit
    if actor and user.pk == actor.pk:
        raise RemovalRefused("You cannot remove your own account.")
    company_id = user.entity.company_id if user.entity_id else None
    email, user_id = user.email, user.pk   # delete() clears the pk
    if not user_has_history(user):
        try:
            with transaction.atomic():
                user.delete()
            if audit:
                log_tenant_audit("tenant.user.deleted", f"User {email} deleted.", company_id, actor,
                                 source_record_type="User", source_record_id=user_id)
            return "deleted"
        except (ProtectedError, RestrictedError):
            user.pk = user_id
    _release_user(user, clear_entity)
    if audit:
        log_tenant_audit("tenant.user.removed", f"User {email} removed; kept for history with access revoked.",
                         company_id, actor, source_record_type="User", source_record_id=user.pk)
    return "deactivated"


def _release_user(user, clear_entity):
    from .models import CompanyUserMembership, InvitationStatus, UserInvitation
    old_email = user.email
    UserInvitation.objects.filter(email__iexact=old_email, status=InvitationStatus.PENDING).update(status=InvitationStatus.REVOKED)
    CompanyUserMembership.objects.filter(user=user).delete()
    user.capabilities.clear()
    user.email = released_email(user)
    user.is_active = False
    user.is_staff = False
    user.set_unusable_password()
    fields = ["email", "is_active", "is_staff", "password"]
    if clear_entity:
        user.entity = None
        fields.append("entity")
    user.save(update_fields=fields)
