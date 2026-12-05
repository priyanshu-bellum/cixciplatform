"""Every request CIXCI sends to a vendor API and every webhook a vendor sends to CIXCI."""
import uuid
from django.db import models
from django.utils import timezone


class VendorRequestLog(models.Model):
    """
    Request and response bodies are kept with the customer's name, street lines,
    phone and email masked and credentials redacted. Large catalog pages keep
    metadata only.
    """
    OUTBOUND, INBOUND = "outbound", "inbound"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    direction = models.CharField(max_length=10, choices=[(OUTBOUND, "CIXCI to vendor"), (INBOUND, "Vendor to CIXCI")])
    kind = models.CharField(max_length=40, help_text="order_dispatch, order_cancel, shipment_poll, catalog_sync, webhook_register, webhook, …")
    vendor_company = models.ForeignKey("tenant.Company", null=True, blank=True, on_delete=models.SET_NULL, related_name="vendor_request_logs")
    vendor_name = models.CharField(max_length=255, blank=True)
    connection_id = models.UUIDField(null=True, blank=True)
    profile_id = models.UUIDField(null=True, blank=True)
    method = models.CharField(max_length=10, blank=True)
    url = models.CharField(max_length=500, blank=True)
    query = models.CharField(max_length=500, blank=True)
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    request_body = models.TextField(blank=True)
    response_body = models.TextField(blank=True)
    error_code = models.CharField(max_length=100, blank=True)
    error_message = models.TextField(blank=True)
    provider_request_id = models.CharField(max_length=100, blank=True)
    event_type = models.CharField(max_length=100, blank=True)
    dispatch_id = models.UUIDField(null=True, blank=True, db_index=True)
    suborder_id = models.UUIDField(null=True, blank=True)
    order_id = models.UUIDField(null=True, blank=True, db_index=True)
    buyer_order_number = models.CharField(max_length=200, blank=True)
    po_number = models.CharField(max_length=200, blank=True, db_index=True)

    class Meta:
        db_table = "integration_vendor_request_log"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["vendor_company", "-created_at"], name="vendor_log_vendor_time")]

    def __str__(self):
        return f"{self.direction} {self.kind} {self.status_code} ({self.vendor_name})"
