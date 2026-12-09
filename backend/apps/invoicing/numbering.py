"""Issuing a document: status, issue time and its invoice number in one step.

Client decision 2026-12-09: buyer invoices and vendor statements share one number
series starting at 1000, and a number is given only when the document is issued, so a
deleted or voided draft leaves no gap.
"""
from django.db import transaction
from django.utils import timezone

from .models import Invoice, InvoiceNumberSequence, InvoiceStatus


def next_invoice_number():
    """Take the next number of the series. Call inside a transaction."""
    InvoiceNumberSequence.objects.get_or_create(pk=1)
    sequence = InvoiceNumberSequence.objects.select_for_update().get(pk=1)
    number = sequence.next_number
    sequence.next_number = number + 1
    sequence.save(update_fields=["next_number"])
    return number


def issue(invoice_id, can_issue):
    """Issue a document. ``can_issue(invoice)`` returns an error text or None.

    Returns (invoice, error). The row is locked, so two requests cannot issue the same
    document twice or take two numbers for it.
    """
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
        error = can_issue(invoice)
        if error:
            return invoice, error
        invoice.status = InvoiceStatus.ISSUED
        invoice.issued_at = timezone.now()
        if invoice.invoice_number is None:
            invoice.invoice_number = next_invoice_number()
        invoice.save(update_fields=["status", "issued_at", "invoice_number", "updated_at"])
    return invoice, None
