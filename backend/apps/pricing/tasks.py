from celery import shared_task


@shared_task(name="apps.pricing.tasks.send_buyer_agreement_expiry_notices", ignore_result=True)
def send_buyer_agreement_expiry_notices():
    """Daily: the 60-day expiry notice for Custom Buyer Commission agreements."""
    from .agreements import send_expiry_notices
    return len(send_expiry_notices())
