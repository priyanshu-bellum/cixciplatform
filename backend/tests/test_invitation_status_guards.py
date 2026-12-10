"""TASK-072: an accepted invitation stays accepted; resend/revoke act only on open invitations."""
import secrets
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.tenant.models import InvitationStatus, UserInvitation

pytestmark = pytest.mark.django_db


def invitation(company, status):
    return UserInvitation.objects.create(target_company=company, email=f"{secrets.token_hex(4)}@buyer.test",
        first_name="Ada", last_name="L", status=status, token=secrets.token_urlsafe(16),
        expires_at=timezone.now() + timedelta(days=3))


@pytest.mark.parametrize("action", ["resend", "revoke"])
def test_accepted_invitation_cannot_be_resent_or_revoked(admin_client, buyer_company, action):
    accepted = invitation(buyer_company, InvitationStatus.ACCEPTED)
    response = admin_client.post(f"/api/v1/tenant/invitations/{accepted.pk}/{action}/")
    assert response.status_code == 400 and "INVITATION_NOT_OPEN" in str(response.data)
    accepted.refresh_from_db()
    assert accepted.status == InvitationStatus.ACCEPTED


def test_open_invitation_can_still_be_resent_and_revoked(admin_client, buyer_company):
    pending = invitation(buyer_company, InvitationStatus.PENDING)
    assert admin_client.post(f"/api/v1/tenant/invitations/{pending.pk}/resend/").status_code == 200
    assert admin_client.post(f"/api/v1/tenant/invitations/{pending.pk}/revoke/").status_code == 200
    pending.refresh_from_db()
    assert pending.status == InvitationStatus.REVOKED
