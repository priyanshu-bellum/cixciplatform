"""Custom Buyer Commission agreements: audit records and the 60-day expiry notice.

Client decision 2026-12-09: 60 days before an approved agreement ends, the buyer and
CIXCI are told. On the CIXCI side the notice goes to the admins chosen in
Settings -> Commission; while nobody is chosen, to every active CIXCI admin, so a
notice is never lost. When the agreement ends without a renewal the buyer is priced at
the Standard rate (see ``services.buyer_commission_terms``).
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import AgreementNoticeRecipient, AgreementStatus, BuyerCommissionAgreement

logger = logging.getLogger(__name__)

EXPIRY_NOTICE_DAYS = 60
EXPIRY_EVENT = "pricing.buyer_agreement.expiring"


def audit_agreement(agreement, event, description, actor_id):
    from apps.audit.models import AuditRecord
    AuditRecord.objects.create(
        event_code=f"pricing.buyer_agreement.{event}", event_description=description, status="success",
        actor_reference=actor_id, company_scope_reference=agreement.buyer_company_reference,
        source_module="pricing", source_record_type="BuyerCommissionAgreement", source_record_id=agreement.id)


def cixci_notice_recipient_ids():
    """CIXCI admins who receive agreement notices: the chosen ones, or all while none is chosen."""
    from apps.tenant.models import User
    chosen = list(User.objects.filter(agreement_notice_recipient__isnull=False, is_active=True, is_cixci_admin=True)
                  .values_list("pk", flat=True))
    return chosen or list(User.objects.filter(is_active=True, is_cixci_admin=True).values_list("pk", flat=True))


def buyer_notice_recipient_ids(buyer_company_id):
    """The buyer company's admin users; every active user of the company when it has no admin marked."""
    from apps.tenant.models import CompanyUserMembership, User
    users = User.objects.filter(entity__company_id=buyer_company_id, is_active=True, is_cixci_admin=False)
    admins = list(users.filter(pk__in=CompanyUserMembership.objects.filter(
        company_id=buyer_company_id, is_company_admin=True, status="active").values("user_id")).values_list("pk", flat=True))
    return admins or list(users.values_list("pk", flat=True))


def _in_app(user_ids, *, company_id, title, body, link, agreement):
    from apps.notification.broadcast import broadcast_notification
    from apps.notification.models import InAppNotification
    for user_id in user_ids:
        row = InAppNotification.objects.create(
            recipient_id=user_id, company_scope_reference=company_id, event_type=EXPIRY_EVENT,
            classification="REQUIRED_OPERATIONAL", title=title, body=body, source_module="pricing",
            source_record_id=agreement.pk, link=link, audit_reference={"agreement_id": str(agreement.pk)})
        payload = {"id": str(row.pk), "title": row.title, "body": row.body, "event_type": row.event_type,
                   "link": row.link, "is_read": False, "created_at": row.created_at.isoformat()}
        transaction.on_commit(lambda user=user_id, data=payload: broadcast_notification(user, data))


def has_approved_renewal(agreement):
    """True when an approved agreement of the same buyer starts no later than the day after this one ends.

    A renewal that leaves a gap does not count: the buyer is at the Standard rate in the gap.
    """
    return BuyerCommissionAgreement.objects.filter(
        buyer_company_reference=agreement.buyer_company_reference, status=AgreementStatus.APPROVED,
        start_date__lte=agreement.end_date + timedelta(days=1), end_date__gt=agreement.end_date,
    ).exclude(pk=agreement.pk).exists()


def _email(user_ids, subject, body):
    """The same notice by email. A failed email is logged and never undoes the in-app notice."""
    from apps.tenant.models import User
    from apps.tenant.services import dispatch_email
    sent = 0
    for address in User.objects.filter(pk__in=user_ids, is_active=True).exclude(email="").values_list("email", flat=True):
        try:
            sent += bool(dispatch_email(address, subject, body))
        except Exception:
            logger.exception("Could not email the agreement expiry notice")
    return sent


def send_expiry_notices(today=None):
    """Tell the buyer and CIXCI about each approved agreement ending within 60 days. Once per agreement.

    In-app and by email (client decision 2026-12-09). No notice while an approved renewal
    follows the agreement; it is looked at again every day, so a renewal ended early
    still leads to a notice.

    Returns the ids of the agreements a notice was sent for.
    """
    from apps.tenant.models import Company
    from .services import eastern_today

    today = today or eastern_today()
    due = BuyerCommissionAgreement.objects.filter(
        status=AgreementStatus.APPROVED, expiry_notice_sent_at__isnull=True,
        end_date__gte=today, end_date__lte=today + timedelta(days=EXPIRY_NOTICE_DAYS)).values_list("pk", flat=True)
    sent = []
    for agreement_id in list(due):
        try:
            emails = []
            with transaction.atomic():
                agreement = BuyerCommissionAgreement.objects.select_for_update().get(pk=agreement_id)
                if agreement.status != AgreementStatus.APPROVED or agreement.expiry_notice_sent_at is not None:
                    continue
                if has_approved_renewal(agreement):
                    continue
                company_id = agreement.buyer_company_reference
                buyer_name = Company.objects.filter(pk=company_id).values_list("name", flat=True).first() or "Buyer"
                days = (agreement.end_date - today).days
                ends = agreement.end_date.strftime("%m-%d-%Y")
                left = "today" if days == 0 else f"in {days} day{'' if days == 1 else 's'}"
                after = "If it is not renewed, orders continue at the Standard Buyer Commission rate from the next day."
                buyer_ids, cixci_ids = buyer_notice_recipient_ids(company_id), cixci_notice_recipient_ids()
                buyer_title, cixci_title = "Commission agreement ends soon", "Buyer commission agreement ends soon"
                buyer_body = f"Your Custom Buyer Commission agreement ({agreement.commission_percentage}% of MSRP) ends {left}, on {ends}. {after}"
                cixci_body = f"{buyer_name}: the Custom Buyer Commission agreement ({agreement.commission_percentage}% of MSRP) ends {left}, on {ends}. {after}"
                _in_app(buyer_ids, company_id=company_id, agreement=agreement,
                        title=buyer_title, link="/notifications", body=buyer_body)
                _in_app(cixci_ids, company_id=company_id, agreement=agreement,
                        title=cixci_title, link="/settings?tab=commission", body=cixci_body)
                emails = [(buyer_ids, buyer_title, buyer_body), (cixci_ids, cixci_title, cixci_body)]
                agreement.expiry_notice_sent_at = timezone.now()
                agreement.save(update_fields=["expiry_notice_sent_at", "updated_at"])
                audit_agreement(agreement, "expiry_notice_sent",
                                f"Expiry notice sent for {buyer_name}: agreement {agreement.id} ends {agreement.end_date.isoformat()}.", None)
                sent.append(agreement.pk)
            # After the notice is stored, so a slow or failing mail service cannot hold or undo it.
            for user_ids, subject, text in emails:
                _email(user_ids, subject, text)
        except Exception:
            logger.exception("Could not send the expiry notice for buyer agreement %s", agreement_id)
    return sent
