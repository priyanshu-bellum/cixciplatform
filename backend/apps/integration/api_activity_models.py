"""One row per request that presents a company API key, kept for API Activity."""
import uuid
from django.db import models
from django.utils import timezone


class ApiRequestLog(models.Model):
    """
    Request metadata only. Successful bodies are never stored; a failed request
    keeps the first part of the error we returned so admins can see the reason.
    Company and key names are copied so rows stay readable after a key is deleted.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    api_key = models.ForeignKey("integration.CompanyAPIKey", null=True, blank=True, on_delete=models.SET_NULL, related_name="request_logs")
    key_label = models.CharField(max_length=255, blank=True)
    key_prefix = models.CharField(max_length=20, blank=True)
    company_scope_reference = models.UUIDField(null=True, blank=True)
    company_name = models.CharField(max_length=255, blank=True)
    entity_reference = models.UUIDField(null=True, blank=True)
    user_reference = models.UUIDField(null=True, blank=True)
    storefront_reference = models.CharField(max_length=64, blank=True)
    method = models.CharField(max_length=10)
    path = models.CharField(max_length=500)
    query_string = models.CharField(max_length=1000, blank=True)
    status_code = models.PositiveSmallIntegerField(db_index=True)
    duration_ms = models.PositiveIntegerField(default=0)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    error_message = models.TextField(blank=True)

    class Meta:
        db_table = "integration_api_request_log"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company_scope_reference", "-created_at"], name="api_log_company_time"),
            models.Index(fields=["api_key", "-created_at"], name="api_log_key_time"),
        ]

    def __str__(self):
        return f"{self.method} {self.path} {self.status_code} ({self.key_label or self.key_prefix})"
