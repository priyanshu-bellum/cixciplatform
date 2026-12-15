"""Sign-in without a password (BR-TEN-005): a one-time code sent by email, or a passkey.

Both end in the same tokens as the password sign-in and pass the same checks (active user,
maintenance, suspended company). Every code sent, sign-in, failed attempt and passkey change is
written to the audit log.
"""
import hashlib
import hmac
import json
import logging
import secrets
from datetime import timedelta
from urllib.parse import urlparse

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed, ValidationError

from .login_models import EmailLoginCode, Passkey

logger = logging.getLogger(__name__)

CODE_MINUTES = 10
CODE_ATTEMPTS = 5            # wrong entries before a code stops working
CODES_PER_WINDOW = 5         # codes one user may be sent per window
CODE_WINDOW = timedelta(minutes=15)
CHALLENGE_SECONDS = 300
FAILED = "The code is wrong or has expired."


def _company_id(user):
    """The user's company; a CIXCI admin without one is recorded under the platform scope (all zeros),
    as maintenance records are, since an audit record always names a company scope."""
    import uuid
    entity = getattr(user, "entity", None)
    return getattr(user, "company_id", None) or (entity.company_id if entity else None) or uuid.UUID(int=0)


def _audit(event_code, user, description, status="success", actor=None):
    from .services import log_tenant_audit
    log_tenant_audit(event_code=event_code, description=description, company_id=_company_id(user),
                     actor_id=(actor or user).pk, source_record_type="User", source_record_id=user.pk, status=status)


def issue_login(user, method):
    """Tokens for a user who proved who they are, after the password sign-in's own checks."""
    from django.contrib.auth.models import update_last_login
    from rest_framework_simplejwt.tokens import RefreshToken
    from .maintenance import reject_login_during_maintenance
    if not user.is_active:
        raise AuthenticationFailed("This account is not active.")
    reject_login_during_maintenance(user)
    if not getattr(user, "is_cixci_admin", False) and getattr(user, "company", None) and user.company.status == "suspended":
        raise AuthenticationFailed("Your company account has been suspended. Please contact CIXCI support.")
    refresh = RefreshToken.for_user(user)
    update_last_login(None, user)
    _audit("user.login", user, json.dumps({"method": method}))
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


# ── Email code ────────────────────────────────────────────────────────────────

def _active_user(email):
    from .models import User
    email = (email or "").strip()
    return User.objects.filter(email__iexact=email, is_active=True).first() if email else None


def _hash(user, code):
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, f"{user.pk}:{code}".encode(), hashlib.sha256).hexdigest()


def request_email_code(email, ip=None):
    """Send a code to an active account. Says nothing about whether the account exists."""
    user = _active_user(email)
    if not user:
        return
    now = timezone.now()
    recent = EmailLoginCode.objects.filter(user=user, created_at__gte=now - CODE_WINDOW).count()
    if recent >= CODES_PER_WINDOW:
        _audit("user.login_code_limited", user, f"Sign-in code not sent to {user.email}: too many requests", status="failure")
        return
    # Only the newest code works.
    EmailLoginCode.objects.filter(user=user, used_at__isnull=True, expires_at__gt=now).update(expires_at=now)
    code = f"{secrets.randbelow(10 ** 6):06d}"
    EmailLoginCode.objects.create(user=user, code_hash=_hash(user, code), expires_at=now + timedelta(minutes=CODE_MINUTES),
                                  requested_ip=ip)
    _send_code(user, code)
    _audit("user.login_code_sent", user, f"Sent a sign-in code to {user.email}")


def _send_code(user, code):
    from django.template.loader import render_to_string
    from .services import dispatch_email
    first_name = user.first_name or "there"
    context = {"first_name": first_name, "code": code, "minutes": CODE_MINUTES, "year": timezone.now().year}
    try:
        html = render_to_string("emails/login_code.html", context)
    except Exception as error:  # the plain text still goes out
        logger.warning("Failed to render login_code template: %s", error)
        html = None
    plain = (f"Your sign-in code\n\nHi {first_name},\n\nUse this code to sign in to CIXCI: {code}\n\n"
             f"It expires in {CODE_MINUTES} minutes and works once. Didn't try to sign in? Ignore this email; "
             f"nobody can sign in without the code. Never share it.\n\nThe CIXCI Team")
    dispatch_email(recipient_email=user.email, subject=f"{code} is your CIXCI sign-in code", plain_message=plain, html_content=html)


def verify_email_code(email, code):
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    user = _active_user(email)
    if not user or len(code) != 6:
        raise AuthenticationFailed(FAILED)
    now = timezone.now()
    row = EmailLoginCode.objects.filter(user=user, used_at__isnull=True, expires_at__gt=now).order_by("-created_at").first()
    if not row or row.attempts >= CODE_ATTEMPTS:
        _audit("user.login_failed", user, json.dumps({"method": "email_code", "reason": "no open code"}), status="failure")
        raise AuthenticationFailed(FAILED)
    if not hmac.compare_digest(row.code_hash, _hash(user, code)):
        row.attempts += 1
        row.save(update_fields=["attempts"])
        _audit("user.login_failed", user, json.dumps({"method": "email_code", "reason": "wrong code", "attempt": row.attempts}),
               status="failure")
        raise AuthenticationFailed(FAILED)
    # Used once: a second request with the same code finds nothing open.
    if not EmailLoginCode.objects.filter(pk=row.pk, used_at__isnull=True).update(used_at=now):
        raise AuthenticationFailed(FAILED)
    return issue_login(user, "email_code")


# ── Passkeys (WebAuthn) ───────────────────────────────────────────────────────

def rp_id():
    """The domain passkeys belong to: cixci.com for every *.cixci.com site, so one passkey works on
    test and live; elsewhere (local) the frontend's host."""
    configured = getattr(settings, "WEBAUTHN_RP_ID", "")
    if configured:
        return configured
    host = urlparse(settings.FRONTEND_URL).hostname or "localhost"
    return "cixci.com" if host == "cixci.com" or host.endswith(".cixci.com") else host


def expected_origin(request):
    """The page origin the browser signed: the frontend URL, or another https page on the passkey domain."""
    origin = (request.headers.get("Origin") or "").rstrip("/")
    parsed = urlparse(origin)
    domain = rp_id()
    if parsed.scheme == "https" and parsed.hostname and (parsed.hostname == domain or parsed.hostname.endswith("." + domain)):
        return origin
    frontend = urlparse(settings.FRONTEND_URL)
    return f"{frontend.scheme}://{frontend.netloc}"


def _remember(kind, payload):
    state = secrets.token_urlsafe(24)
    cache.set(f"passkey:{kind}:{state}", payload, CHALLENGE_SECONDS)
    return state


def _take(kind, state):
    key = f"passkey:{kind}:{state}"
    payload = cache.get(key) if state else None
    cache.delete(key)
    if not payload:
        raise ValidationError({"state": "This passkey request expired. Try again."})
    return payload


def registration_options(user):
    from webauthn import generate_registration_options, options_to_json
    from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
    from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
                                          ResidentKeyRequirement, UserVerificationRequirement)
    options = generate_registration_options(
        rp_id=rp_id(), rp_name="CIXCI", user_id=user.pk.bytes, user_name=user.email,
        user_display_name=(f"{user.first_name} {user.last_name}".strip() or user.email),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(key.credential_id))
                             for key in Passkey.objects.filter(user=user)],
        authenticator_selection=AuthenticatorSelectionCriteria(resident_key=ResidentKeyRequirement.REQUIRED,
                                                               user_verification=UserVerificationRequirement.PREFERRED),
    )
    state = _remember("register", {"challenge": bytes_to_base64url(options.challenge), "user": str(user.pk)})
    return {"state": state, "options": json.loads(options_to_json(options))}


def register_passkey(user, request, state, credential, name):
    from webauthn import verify_registration_response
    from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
    payload = _take("register", state)
    if payload["user"] != str(user.pk):
        raise ValidationError({"state": "This passkey request belongs to another sign-in."})
    try:
        verified = verify_registration_response(credential=credential, expected_challenge=base64url_to_bytes(payload["challenge"]),
                                                expected_rp_id=rp_id(), expected_origin=expected_origin(request))
    except Exception as error:
        logger.info("Passkey registration refused for %s: %s", user.pk, error)
        raise ValidationError({"credential": "The passkey could not be verified. Try again."}) from None
    credential_id = bytes_to_base64url(verified.credential_id)
    if Passkey.objects.filter(credential_id=credential_id).exists():
        raise ValidationError({"credential": "This passkey is already registered."})
    transports = (credential.get("response") or {}).get("transports") if isinstance(credential, dict) else []
    name = (name or "").strip()[:100] or "Passkey"
    key = Passkey.objects.create(user=user, credential_id=credential_id, public_key=verified.credential_public_key,
                                 sign_count=verified.sign_count, transports=[str(value) for value in transports or []][:10], name=name)
    _audit("user.passkey_added", user, json.dumps({"passkey_id": str(key.pk), "name": name}))
    return key


def authentication_options():
    from webauthn import generate_authentication_options, options_to_json
    from webauthn.helpers import bytes_to_base64url
    from webauthn.helpers.structs import UserVerificationRequirement
    options = generate_authentication_options(rp_id=rp_id(), user_verification=UserVerificationRequirement.PREFERRED)
    state = _remember("login", {"challenge": bytes_to_base64url(options.challenge)})
    return {"state": state, "options": json.loads(options_to_json(options))}


def login_with_passkey(request, state, credential):
    from webauthn import verify_authentication_response
    from webauthn.helpers import base64url_to_bytes
    payload = _take("login", state)
    credential_id = credential.get("id") if isinstance(credential, dict) else None
    key = Passkey.objects.select_related("user").filter(credential_id=credential_id).first() if credential_id else None
    if not key:
        raise AuthenticationFailed("This passkey is not registered with CIXCI.")
    try:
        verified = verify_authentication_response(
            credential=credential, expected_challenge=base64url_to_bytes(payload["challenge"]), expected_rp_id=rp_id(),
            expected_origin=expected_origin(request), credential_public_key=bytes(key.public_key),
            credential_current_sign_count=key.sign_count)
    except Exception as error:
        logger.info("Passkey sign-in refused for passkey %s: %s", key.pk, error)
        _audit("user.login_failed", key.user, json.dumps({"method": "passkey", "passkey_id": str(key.pk)}), status="failure")
        raise AuthenticationFailed("The passkey could not be verified.") from None
    Passkey.objects.filter(pk=key.pk).update(sign_count=verified.new_sign_count, last_used_at=timezone.now())
    return issue_login(key.user, "passkey")


def remove_passkey(actor, key):
    _audit("user.passkey_removed", key.user, json.dumps({"passkey_id": str(key.pk), "name": key.name}), actor=actor)
    key.delete()
