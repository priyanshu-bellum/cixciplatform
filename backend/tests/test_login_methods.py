"""TASK-097 / BR-TEN-005: sign-in by a one-time email code or by a passkey.

Passkeys are exercised end to end with a software authenticator (P-256 key, "none" attestation)
that signs exactly what a browser authenticator signs.
"""
import base64
import hashlib
import json
import re
import struct
from datetime import timedelta

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.tenant.login_models import EmailLoginCode, Passkey

pytestmark = pytest.mark.django_db
# Refused sign-ins answer 403 (no authenticator on these public endpoints), so the web app does not
# try to refresh a token for them.
SITE = "https://testnew.cixci.com"


@pytest.fixture(autouse=True)
def _site(settings):
    settings.FRONTEND_URL = SITE
    settings.WEBAUTHN_RP_ID = ""
    cache.clear()


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def anonymous(origin=SITE):
    return APIClient(HTTP_ORIGIN=origin)


# ── Email code ────────────────────────────────────────────────────────────────

def ask_code(client, email):
    mail.outbox.clear()
    response = client.post("/api/v1/auth/email-code/request/", {"email": email}, format="json")
    assert response.status_code == 200, response.data
    return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1) if mail.outbox else None


def test_an_email_code_signs_the_user_in_once(buyer_user):
    client = anonymous()
    code = ask_code(client, buyer_user.email.upper())
    assert code and mail.outbox[-1].to == [buyer_user.email]
    assert EmailLoginCode.objects.get(user=buyer_user).code_hash != code      # only a hash is stored
    response = client.post("/api/v1/auth/email-code/verify/", {"email": buyer_user.email, "code": code}, format="json")
    assert response.status_code == 200 and response.data["access"] and response.data["refresh"]
    me = APIClient(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}").get("/api/v1/tenant/users/me/")
    assert me.status_code == 200 and me.data["email"] == buyer_user.email
    again = client.post("/api/v1/auth/email-code/verify/", {"email": buyer_user.email, "code": code}, format="json")
    assert again.status_code == 403
    assert AuditRecord.objects.filter(event_code="user.login", event_description__contains="email_code").exists()


def test_an_unknown_email_gets_the_same_answer_and_no_mail(db):
    client = anonymous()
    assert ask_code(client, "nobody@example.com") is None
    assert not mail.outbox


def test_a_wrong_code_counts_and_five_wrong_codes_end_it(buyer_user):
    client = anonymous()
    code = ask_code(client, buyer_user.email)
    wrong = f"{(int(code) + 1) % 10 ** 6:06d}"
    for _ in range(5):
        assert client.post("/api/v1/auth/email-code/verify/", {"email": buyer_user.email, "code": wrong}, format="json").status_code == 403
    assert client.post("/api/v1/auth/email-code/verify/", {"email": buyer_user.email, "code": code}, format="json").status_code == 403
    assert AuditRecord.objects.filter(event_code="user.login_failed").count() >= 5


def test_an_expired_or_replaced_code_does_not_work(buyer_user):
    client = anonymous()
    first = ask_code(client, buyer_user.email)
    second = ask_code(client, buyer_user.email)
    if first != second:
        assert client.post("/api/v1/auth/email-code/verify/", {"email": buyer_user.email, "code": first}, format="json").status_code == 403
    EmailLoginCode.objects.filter(user=buyer_user).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert client.post("/api/v1/auth/email-code/verify/", {"email": buyer_user.email, "code": second}, format="json").status_code == 403


def test_codes_per_user_are_limited(buyer_user):
    client = anonymous()
    for _ in range(5):
        assert ask_code(client, buyer_user.email)
    assert ask_code(client, buyer_user.email) is None       # sixth in 15 minutes: nothing sent


def test_inactive_users_and_suspended_companies_cannot_use_a_code(buyer_user):
    client = anonymous()
    code = ask_code(client, buyer_user.email)
    company = buyer_user.entity.company
    company.status = "suspended"
    company.save(update_fields=["status"])
    response = client.post("/api/v1/auth/email-code/verify/", {"email": buyer_user.email, "code": code}, format="json")
    assert response.status_code == 403 and "suspended" in str(response.data)
    buyer_user.is_active = False
    buyer_user.save(update_fields=["is_active"])
    assert ask_code(client, buyer_user.email) is None


# ── Passkeys ──────────────────────────────────────────────────────────────────

class SoftwareAuthenticator:
    def __init__(self, rp_id="cixci.com"):
        self.rp_id = rp_id
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = hashlib.sha256(str(id(self)).encode()).digest()[:16]
        self.count = 0

    def _client_data(self, kind, challenge, origin):
        return json.dumps({"type": kind, "challenge": challenge, "origin": origin, "crossOrigin": False}).encode()

    def create(self, options, origin=SITE):
        numbers = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")})
        auth_data = (hashlib.sha256(self.rp_id.encode()).digest() + bytes([0x45]) + struct.pack(">I", 0)
                     + bytes(16) + struct.pack(">H", len(self.credential_id)) + self.credential_id + cose)
        attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        return {"id": b64(self.credential_id), "rawId": b64(self.credential_id), "type": "public-key",
                "response": {"clientDataJSON": b64(self._client_data("webauthn.create", options["challenge"], origin)),
                             "attestationObject": b64(attestation), "transports": ["internal"]},
                "clientExtensionResults": {}}

    def get(self, options, user_handle, origin=SITE):
        self.count += 1
        auth_data = hashlib.sha256(self.rp_id.encode()).digest() + bytes([0x05]) + struct.pack(">I", self.count)
        client_data = self._client_data("webauthn.get", options["challenge"], origin)
        signature = self.key.sign(auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64(self.credential_id), "rawId": b64(self.credential_id), "type": "public-key",
                "response": {"clientDataJSON": b64(client_data), "authenticatorData": b64(auth_data),
                             "signature": b64(signature), "userHandle": user_handle},
                "clientExtensionResults": {}}


def register(client, device, name="Laptop", origin=SITE):
    started = client.post("/api/v1/auth/passkeys/register/options/", {}, format="json", HTTP_ORIGIN=origin)
    assert started.status_code == 200, started.data
    assert started.data["options"]["rp"]["id"] == "cixci.com"
    return client.post("/api/v1/auth/passkeys/register/", {"state": started.data["state"], "name": name,
                       "credential": device.create(started.data["options"], origin)}, format="json", HTTP_ORIGIN=origin)


def sign_in(device, user, origin=SITE):
    client = anonymous(origin)
    started = client.post("/api/v1/auth/passkey/options/", {}, format="json")
    assert started.status_code == 200
    return client.post("/api/v1/auth/passkey/verify/", {"state": started.data["state"],
                       "credential": device.get(started.data["options"], b64(user.pk.bytes), origin)}, format="json")


def test_a_registered_passkey_signs_in_on_test_and_live(buyer_user, buyer_client):
    device = SoftwareAuthenticator()
    added = register(buyer_client, device)
    assert added.status_code == 201, added.data
    key = Passkey.objects.get(user=buyer_user)
    assert key.name == "Laptop" and key.transports == ["internal"]
    for site in (SITE, "https://livenew.cixci.com"):           # one passkey for every *.cixci.com site
        response = sign_in(device, buyer_user, site)
        assert response.status_code == 200, response.data
        assert response.data["access"]
    key.refresh_from_db()
    assert key.sign_count == 2 and key.last_used_at
    assert AuditRecord.objects.filter(event_code="user.passkey_added").exists()
    assert AuditRecord.objects.filter(event_code="user.login", event_description__contains="passkey").count() == 2


def test_a_passkey_from_another_site_or_a_replayed_challenge_is_refused(buyer_user, buyer_client):
    device = SoftwareAuthenticator()
    register(buyer_client, device)
    assert sign_in(device, buyer_user, "https://cixci-login.example.com").status_code == 403
    client = anonymous()
    started = client.post("/api/v1/auth/passkey/options/", {}, format="json")
    answer = device.get(started.data["options"], b64(buyer_user.pk.bytes))
    assert client.post("/api/v1/auth/passkey/verify/", {"state": started.data["state"], "credential": answer}, format="json").status_code == 200
    assert client.post("/api/v1/auth/passkey/verify/", {"state": started.data["state"], "credential": answer}, format="json").status_code == 400


def test_an_unknown_passkey_or_a_suspended_company_cannot_sign_in(buyer_user, buyer_client):
    assert sign_in(SoftwareAuthenticator(), buyer_user).status_code == 403
    device = SoftwareAuthenticator()
    register(buyer_client, device)
    company = buyer_user.entity.company
    company.status = "suspended"
    company.save(update_fields=["status"])
    assert sign_in(device, buyer_user).status_code == 403


def test_users_list_and_remove_their_own_passkeys_and_an_admin_removes_any(buyer_user, buyer_client, vendor_client, admin_client):
    device = SoftwareAuthenticator()
    key_id = register(buyer_client, device).data["id"]
    assert [row["id"] for row in buyer_client.get("/api/v1/auth/passkeys/").data] == [key_id]
    assert vendor_client.get("/api/v1/auth/passkeys/").data == []
    assert vendor_client.get("/api/v1/auth/passkeys/", {"user": str(buyer_user.pk)}).status_code == 403
    assert vendor_client.delete(f"/api/v1/auth/passkeys/{key_id}/").status_code == 404
    assert [row["id"] for row in admin_client.get("/api/v1/auth/passkeys/", {"user": str(buyer_user.pk)}).data] == [key_id]
    assert admin_client.delete(f"/api/v1/auth/passkeys/{key_id}/").status_code == 204
    assert sign_in(device, buyer_user).status_code == 403
    assert AuditRecord.objects.filter(event_code="user.passkey_removed").exists()


def test_the_same_passkey_cannot_be_registered_twice(buyer_client):
    device = SoftwareAuthenticator()
    assert register(buyer_client, device).status_code == 201
    assert register(buyer_client, device).status_code == 400


def test_a_cixci_admin_without_a_company_signs_in_by_code_and_passkey(admin_user, admin_client):
    client = anonymous()
    code = ask_code(client, admin_user.email)
    assert client.post("/api/v1/auth/email-code/verify/", {"email": admin_user.email, "code": code}, format="json").status_code == 200
    device = SoftwareAuthenticator()
    assert register(admin_client, device).status_code == 201
    assert sign_in(device, admin_user).status_code == 200
    assert AuditRecord.objects.filter(event_code="user.login", actor_reference=admin_user.pk).count() == 2
