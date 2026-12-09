"""TASK-066: a Custom buyer's rate comes from an agreement a CIXCI admin approves. When it
expires without a renewal the buyer is priced at the Standard rate; 60 days before the end
the buyer and CIXCI are told (client answer to follow-up question 2, 2026-12-09)."""
from datetime import timedelta
from decimal import Decimal

import pytest

from apps.audit.models import AuditRecord
from apps.notification.models import InAppNotification
from apps.pricing.agreements import EXPIRY_EVENT, send_expiry_notices
from apps.pricing.models import AgreementNoticeRecipient, BuyerCommissionAgreement
from apps.pricing.services import buyer_commission_terms, buyer_wholesale_price, eastern_today, reset_buyer_agreement_cache
from apps.tenant.models import Company, CompanyUserMembership, User

pytestmark = pytest.mark.django_db
URL = "/api/v1/pricing/buyer-agreements/"
RECIPIENTS_URL = "/api/v1/pricing/agreement-notice-recipients/"


@pytest.fixture(autouse=True)
def _fresh_agreement_memo():
    reset_buyer_agreement_cache()
    yield
    reset_buyer_agreement_cache()


@pytest.fixture
def custom_buyer(buyer_company):
    Company.objects.filter(pk=buyer_company.pk).update(buyer_pricing_mode="custom", commission_percentage=Decimal("10.00"))
    buyer_company.refresh_from_db()
    return buyer_company


def agreement(company, admin, percentage="8.00", start=-10, end=100, status="approved"):
    today = eastern_today()
    return BuyerCommissionAgreement.objects.create(
        buyer_company_reference=company.id, commission_percentage=Decimal(percentage), status=status,
        start_date=today + timedelta(days=start), end_date=today + timedelta(days=end), created_by=admin.id)


def body(company, **changes):
    today = eastern_today()
    data = {"buyer_company_reference": str(company.id), "commission_percentage": "9.50",
            "start_date": today.isoformat(), "end_date": (today + timedelta(days=365)).isoformat(), "note": "Signed 2026"}
    data.update(changes)
    return data


def test_a_custom_buyer_without_agreement_records_keeps_the_percentage_saved_on_the_company(custom_buyer):
    assert buyer_commission_terms(custom_buyer) == ("custom", Decimal("10.00"))
    assert buyer_wholesale_price(Decimal("25.00"), Decimal("50.00"), custom_buyer) == Decimal("30.0000")


def test_the_agreement_in_force_gives_the_custom_rate(custom_buyer, admin_user):
    agreement(custom_buyer, admin_user, "8.00")
    assert buyer_commission_terms(custom_buyer) == ("custom", Decimal("8.00"))
    assert buyer_wholesale_price(Decimal("25.00"), Decimal("50.00"), custom_buyer) == Decimal("29.0000")


def test_an_expired_agreement_leaves_the_buyer_on_the_standard_rate(custom_buyer, admin_user):
    agreement(custom_buyer, admin_user, "8.00", start=-400, end=-1)
    assert buyer_commission_terms(custom_buyer) == ("standard", Decimal("14.00"))
    assert buyer_wholesale_price(Decimal("25.00"), Decimal("50.00"), custom_buyer) == Decimal("32.0000")
    # The last day of the agreement is still at the agreed rate.
    BuyerCommissionAgreement.objects.all().delete()
    reset_buyer_agreement_cache()
    agreement(custom_buyer, admin_user, "8.00", start=-400, end=0)
    assert buyer_commission_terms(custom_buyer) == ("custom", Decimal("8.00"))


def test_terminated_and_not_yet_started_agreements_are_standard_and_unapproved_ones_do_not_count(custom_buyer, admin_user):
    pending = agreement(custom_buyer, admin_user, "5.00", status="pending_approval")
    assert buyer_commission_terms(custom_buyer) == ("custom", Decimal("10.00"))       # nothing agreed yet
    pending.delete()
    reset_buyer_agreement_cache()
    future = agreement(custom_buyer, admin_user, "8.00", start=5, end=100)
    assert buyer_commission_terms(custom_buyer) == ("standard", Decimal("14.00"))
    future.status = "terminated"
    future.save()
    assert buyer_commission_terms(custom_buyer) == ("standard", Decimal("14.00"))


def test_standard_and_no_commission_buyers_ignore_agreements(buyer_company, admin_user):
    agreement(buyer_company, admin_user, "8.00")
    assert buyer_commission_terms(buyer_company) == ("standard", Decimal("14.00"))
    Company.objects.filter(pk=buyer_company.pk).update(buyer_pricing_mode="no_commission")
    buyer_company.refresh_from_db()
    assert buyer_commission_terms(buyer_company) == ("no_commission", Decimal("0.00"))


def test_admin_creates_and_approves_and_the_rate_applies(admin_client, admin_user, custom_buyer):
    created = admin_client.post(URL, body(custom_buyer, status="approved"), format="json")
    assert created.status_code == 201, created.data
    assert created.data["status"] == "pending_approval" and created.data["created_by"] == str(admin_user.id)
    assert buyer_commission_terms(custom_buyer) == ("custom", Decimal("10.00"))       # not approved yet
    approved = admin_client.post(f"{URL}{created.data['id']}/approve/")
    assert approved.status_code == 200, approved.data
    assert approved.data["status"] == "approved" and approved.data["approved_by"] == str(admin_user.id)
    assert approved.data["in_force"] is True and approved.data["days_left"] == 365
    assert approved.data["buyer_company_name"] == custom_buyer.name
    assert buyer_commission_terms(custom_buyer) == ("custom", Decimal("9.50"))
    codes = sorted(AuditRecord.objects.filter(source_record_type="BuyerCommissionAgreement")
                   .values_list("event_code", "actor_reference", "company_scope_reference"))
    assert codes == [("pricing.buyer_agreement.approved", admin_user.id, custom_buyer.id),
                     ("pricing.buyer_agreement.created", admin_user.id, custom_buyer.id)]


def test_terminate_ends_the_custom_rate_and_is_audited(admin_client, admin_user, custom_buyer):
    row = agreement(custom_buyer, admin_user, "8.00")
    ended = admin_client.post(f"{URL}{row.id}/terminate/", {"note": "Buyer left"}, format="json")
    assert ended.status_code == 200 and ended.data["status"] == "terminated" and ended.data["days_left"] is None
    assert buyer_commission_terms(custom_buyer) == ("standard", Decimal("14.00"))
    assert "Buyer left" in AuditRecord.objects.get(event_code="pricing.buyer_agreement.terminated").event_description
    assert admin_client.post(f"{URL}{row.id}/approve/").status_code == 400
    assert admin_client.post(f"{URL}{row.id}/terminate/").status_code == 400


def test_reject_and_overlap_and_past_end_rules(admin_client, admin_user, custom_buyer):
    agreement(custom_buyer, admin_user, "8.00", start=-10, end=100)
    overlapping = admin_client.post(URL, body(custom_buyer), format="json").data
    refused = admin_client.post(f"{URL}{overlapping['id']}/approve/")
    assert refused.status_code == 400 and "overlap" in refused.data["error"]
    assert admin_client.post(f"{URL}{overlapping['id']}/reject/").data["status"] == "rejected"
    assert admin_client.post(f"{URL}{overlapping['id']}/approve/").status_code == 400
    # A renewal that starts the day after the current one ends is accepted.
    today = eastern_today()
    renewal = admin_client.post(URL, body(custom_buyer, start_date=(today + timedelta(days=101)).isoformat(),
                                          end_date=(today + timedelta(days=400)).isoformat()), format="json").data
    assert admin_client.post(f"{URL}{renewal['id']}/approve/").status_code == 200
    old = agreement(custom_buyer, admin_user, "7.00", start=-900, end=-500, status="pending_approval")
    assert admin_client.post(f"{URL}{old.id}/approve/").status_code == 400


def test_invalid_agreements_are_refused(admin_client, custom_buyer, vendor_company):
    today = eastern_today()
    for changes in ({"commission_percentage": "100"}, {"commission_percentage": "-1"},
                    {"end_date": (today - timedelta(days=1)).isoformat()},
                    {"buyer_company_reference": str(vendor_company.id)}, {"start_date": ""}):
        assert admin_client.post(URL, body(custom_buyer, **changes), format="json").status_code == 400, changes
    assert not BuyerCommissionAgreement.objects.exists()


def test_an_approved_agreement_cannot_be_edited_or_deleted(admin_client, admin_user, custom_buyer):
    row = agreement(custom_buyer, admin_user, "8.00")
    assert admin_client.patch(f"{URL}{row.id}/", {"commission_percentage": "1.00"}, format="json").status_code == 405
    assert admin_client.put(f"{URL}{row.id}/", body(custom_buyer), format="json").status_code == 405
    assert admin_client.delete(f"{URL}{row.id}/").status_code == 405
    for field, value in (("commission_percentage", Decimal("1.00")), ("end_date", row.end_date + timedelta(days=30)),
                         ("start_date", row.start_date - timedelta(days=1))):
        fresh = BuyerCommissionAgreement.objects.get(pk=row.pk)
        setattr(fresh, field, value)
        with pytest.raises(ValueError):
            fresh.save()
    assert BuyerCommissionAgreement.objects.get(pk=row.pk).commission_percentage == Decimal("8.00")


def test_buyers_and_vendors_cannot_create_or_decide(buyer_client, vendor_client, admin_user, custom_buyer):
    pending = agreement(custom_buyer, admin_user, "5.00", status="pending_approval")
    approved = agreement(custom_buyer, admin_user, "8.00", start=200, end=300)
    for client in (buyer_client, vendor_client):
        assert client.post(URL, body(custom_buyer), format="json").status_code == 403
        assert client.post(f"{URL}{pending.id}/approve/").status_code == 403
        assert client.post(f"{URL}{pending.id}/reject/").status_code == 403
        assert client.post(f"{URL}{approved.id}/terminate/").status_code == 403
        assert client.get(f"{URL}buyers/").status_code == 403
        assert client.get(RECIPIENTS_URL).status_code == 403
        assert client.put(RECIPIENTS_URL, {"user_ids": []}, format="json").status_code == 403
    assert BuyerCommissionAgreement.objects.count() == 2
    assert BuyerCommissionAgreement.objects.get(pk=pending.pk).status == "pending_approval"
    assert BuyerCommissionAgreement.objects.get(pk=approved.pk).status == "approved"


def test_a_buyer_reads_only_its_own_agreed_agreements_and_a_vendor_none(buyer_client, vendor_client, admin_client, admin_user, custom_buyer):
    other = Company.objects.create(name="Other Buyer", company_type="buyer", status="active", slug="other-buyer")
    mine = agreement(custom_buyer, admin_user, "8.00")
    agreement(custom_buyer, admin_user, "5.00", start=200, end=300, status="pending_approval")
    theirs = agreement(other, admin_user, "6.00")
    assert [row["id"] for row in buyer_client.get(URL).data] == [str(mine.id)]
    assert buyer_client.get(f"{URL}{mine.id}/").status_code == 200
    assert buyer_client.get(f"{URL}{theirs.id}/").status_code == 404
    assert buyer_client.get(URL, {"buyer_company_reference": str(other.id)}).data == []
    assert vendor_client.get(URL).data == [] and vendor_client.get(f"{URL}{mine.id}/").status_code == 404
    assert len(admin_client.get(URL).data) == 3
    names = {row["name"]: row["buyer_pricing_mode"] for row in admin_client.get(f"{URL}buyers/").data["buyers"]}
    assert names == {custom_buyer.name: "custom", "Other Buyer": "standard"}


def test_notice_recipients_are_chosen_by_an_admin(admin_client, admin_user, buyer_user):
    second = User.objects.create_superuser(email="second-admin@cixci.test", password="adminpass123")
    state = admin_client.get(RECIPIENTS_URL).data
    assert state["user_ids"] == [] and state["sends_to_all_admins"] is True and state["notice_days"] == 60
    assert {row["email"] for row in state["admins"]} == {admin_user.email, second.email}
    saved = admin_client.put(RECIPIENTS_URL, {"user_ids": [str(second.id)]}, format="json")
    assert saved.status_code == 200 and saved.data["user_ids"] == [str(second.id)] and saved.data["sends_to_all_admins"] is False
    assert second.email in AuditRecord.objects.get(event_code="pricing.agreement_notice_recipients.set").event_description
    # Only CIXCI admins can be recipients.
    assert admin_client.put(RECIPIENTS_URL, {"user_ids": [str(buyer_user.id)]}, format="json").status_code == 400
    assert admin_client.put(RECIPIENTS_URL, {"user_ids": "x"}, format="json").status_code == 400
    assert list(AgreementNoticeRecipient.objects.values_list("user_id", flat=True)) == [second.id]
    assert admin_client.put(RECIPIENTS_URL, {"user_ids": []}, format="json").data["sends_to_all_admins"] is True


def test_expiry_notice_goes_once_to_the_buyer_admins_and_the_chosen_cixci_admins(admin_user, buyer_user, buyer_entity, custom_buyer, vendor_user):
    second = User.objects.create_superuser(email="second-admin@cixci.test", password="adminpass123")
    colleague = User.objects.create_user(email="colleague@buyer.test", entity=buyer_entity, password="buyerpass123")
    CompanyUserMembership.objects.create(user=buyer_user, company=custom_buyer, entity=buyer_entity, is_company_admin=True)
    AgreementNoticeRecipient.objects.create(user=second)
    soon = agreement(custom_buyer, admin_user, "8.00", start=-300, end=45)
    other = Company.objects.create(name="Other Buyer", company_type="buyer", status="active", slug="other-buyer")
    agreement(other, admin_user, "6.00", start=-10, end=61)                                   # not yet inside 60 days
    agreement(other, admin_user, "6.00", start=-400, end=-200)                                # already over
    agreement(other, admin_user, "6.00", start=62, end=70, status="pending_approval")         # never approved

    assert send_expiry_notices() == [soon.id]
    notices = InAppNotification.objects.filter(event_type=EXPIRY_EVENT)
    assert set(notices.values_list("recipient_id", flat=True)) == {buyer_user.id, second.id}
    assert colleague.id not in set(notices.values_list("recipient_id", flat=True))
    assert all(row.source_record_id == soon.id and row.company_scope_reference == custom_buyer.id for row in notices)
    buyer_notice = notices.get(recipient=buyer_user)
    assert "8.00% of MSRP" in buyer_notice.body and "in 45 days" in buyer_notice.body and "Standard" in buyer_notice.body
    assert custom_buyer.name in notices.get(recipient=second).body
    soon.refresh_from_db()
    assert soon.expiry_notice_sent_at is not None
    assert AuditRecord.objects.filter(event_code="pricing.buyer_agreement.expiry_notice_sent", source_record_id=soon.id).count() == 1

    assert send_expiry_notices() == [] and notices.count() == 2                               # never sent twice


def test_with_no_recipient_chosen_every_cixci_admin_is_told_and_a_buyer_without_admins_tells_all_its_users(admin_user, buyer_user, buyer_entity, custom_buyer):
    second = User.objects.create_superuser(email="second-admin@cixci.test", password="adminpass123")
    inactive = User.objects.create_superuser(email="gone-admin@cixci.test", password="adminpass123")
    User.objects.filter(pk=inactive.pk).update(is_active=False)
    colleague = User.objects.create_user(email="colleague@buyer.test", entity=buyer_entity, password="buyerpass123")
    soon = agreement(custom_buyer, admin_user, "8.00", start=-300, end=60)
    assert send_expiry_notices() == [soon.id]
    told = set(InAppNotification.objects.filter(event_type=EXPIRY_EVENT).values_list("recipient_id", flat=True))
    assert told == {admin_user.id, second.id, buyer_user.id, colleague.id}


def test_the_daily_task_is_scheduled_and_calls_the_notice(settings, admin_user, custom_buyer):
    from apps.pricing.tasks import send_buyer_agreement_expiry_notices
    assert any(entry["task"] == "apps.pricing.tasks.send_buyer_agreement_expiry_notices" and entry["schedule"] == 86400.0
               for entry in settings.CELERY_BEAT_SCHEDULE.values())
    agreement(custom_buyer, admin_user, "8.00", start=-300, end=10)
    assert send_buyer_agreement_expiry_notices() == 1


def test_the_expiry_notice_is_also_sent_by_email(settings, mailoutbox, admin_user, buyer_user, custom_buyer):
    """Second follow-up answer 10 (a), 2026-12-09."""
    settings.RESEND_API_KEY = ""
    soon = agreement(custom_buyer, admin_user, "8.00", start=-300, end=45)
    assert send_expiry_notices() == [soon.id]
    assert {address for mail in mailoutbox for address in mail.to} == {buyer_user.email, admin_user.email}
    buyer_mail = next(mail for mail in mailoutbox if mail.to == [buyer_user.email])
    assert buyer_mail.subject == "Commission agreement ends soon" and "in 45 days" in buyer_mail.body
    assert custom_buyer.name in next(mail for mail in mailoutbox if mail.to == [admin_user.email]).body
    assert send_expiry_notices() == [] and len(mailoutbox) == 2


def test_a_failing_email_does_not_undo_the_notice(settings, admin_user, buyer_user, custom_buyer):
    from unittest import mock
    soon = agreement(custom_buyer, admin_user, "8.00", start=-300, end=45)
    with mock.patch("apps.tenant.services.dispatch_email", side_effect=RuntimeError("mail service down")):
        assert send_expiry_notices() == [soon.id]
    assert InAppNotification.objects.filter(event_type=EXPIRY_EVENT).count() == 2
    assert BuyerCommissionAgreement.objects.get(pk=soon.pk).expiry_notice_sent_at is not None


def test_no_expiry_notice_once_a_renewal_is_approved(mailoutbox, admin_user, buyer_user, custom_buyer):
    """Second follow-up answer 10 (b), 2026-12-09."""
    soon = agreement(custom_buyer, admin_user, "8.00", start=-300, end=45)
    renewal = agreement(custom_buyer, admin_user, "7.00", start=46, end=400)
    assert send_expiry_notices() == []
    assert not InAppNotification.objects.filter(event_type=EXPIRY_EVENT).exists() and mailoutbox == []
    assert BuyerCommissionAgreement.objects.get(pk=soon.pk).expiry_notice_sent_at is None
    # The renewal is ended early: the notice for the current agreement goes out after all.
    renewal.status = "terminated"
    renewal.save()
    assert send_expiry_notices() == [soon.id]


def test_a_renewal_that_is_not_approved_or_leaves_a_gap_does_not_stop_the_notice(admin_user, buyer_user, custom_buyer):
    soon = agreement(custom_buyer, admin_user, "8.00", start=-300, end=45)
    agreement(custom_buyer, admin_user, "7.00", start=46, end=400, status="pending_approval")
    agreement(custom_buyer, admin_user, "7.00", start=60, end=400)                             # Standard rate from day 46 to 59
    assert send_expiry_notices() == [soon.id]
