"""Platform maintenance window: one row, switched by CIXCI admins."""
from django.db import models
from django.utils import timezone


class PlatformMaintenance(models.Model):
    """
    While enabled and before ``ends_at``, every non-admin API request receives 503
    and the web app shows a maintenance screen. The window ends by itself at
    ``ends_at``; no write is needed for that.
    """
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    is_enabled = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    message = models.TextField(blank=True)
    updated_by = models.ForeignKey("tenant.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "tenant_platform_maintenance"

    def __str__(self):
        return f"Maintenance {'on' if self.is_enabled else 'off'} until {self.ends_at}"
