from celery import shared_task


@shared_task(name="apps.invoicing.tasks.process_vendor_evidence", ignore_result=True)
def process_vendor_evidence(submission_id):
    """Check one vendor evidence batch and compare it with the CIXCI statement."""
    from .evidence import process
    return process(submission_id).status
