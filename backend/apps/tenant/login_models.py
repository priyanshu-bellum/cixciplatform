"""Sign-in without a password: one-time email codes and passkeys (BR-TEN-005)."""
import uuid

from django.db import models
from django.utils import timezone


class EmailLoginCode(models.Model):
    """A six-digit sign-in code sent by email. Only its keyed hash is stored; used once."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey("tenant.User", on_delete=models.CASCADE, related_name="+")
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    requested_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = "tenant_email_login_code"
        indexes = [models.Index(fields=["user", "created_at"])]


class Passkey(models.Model):
    """A WebAuthn credential a user registered. Holds the public key only, never a secret."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey("tenant.User", on_delete=models.CASCADE, related_name="passkeys")
    credential_id = models.CharField(max_length=1024, unique=True, help_text="base64url credential ID")
    public_key = models.BinaryField()
    sign_count = models.PositiveBigIntegerField(default=0)
    transports = models.JSONField(default=list, blank=True)
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(default=timezone.now)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tenant_passkey"
        ordering = ["created_at"]

    def __str__(self):
        return f"Passkey {self.name} ({self.user_id})"
