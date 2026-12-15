"""Which devices a buyer entity added each product for (BR-EXP-002).

A buyer adds a product for the device it is shopping accessories for. The product's compatibility
sent to the buyer (export file and the storefront API) lists only those devices, not every
portfolio device the product fits. Rows from before this rule carry no device; they are left as
they were: such a product keeps its old, portfolio-wide compatibility until it is added for a
device again.
"""
from datetime import timedelta


def _scope(company_id, entity_id):
    return dict(company_scope_reference=company_id, buyer_entity_reference=entity_id)


def job_devices(job, portfolio=None):
    """Devices an add job adds its products for: the chosen ones, else every portfolio device."""
    chosen = [str(value) for value in (job.device_references or [])]
    if not chosen and job.device_reference:
        chosen = [str(job.device_reference)]
    if chosen:
        return set(chosen)
    if portfolio is None:
        from .compatibility_contract import entity_portfolio_device_ids
        portfolio = entity_portfolio_device_ids(job.company_scope_reference, job.buyer_entity_reference)
    return {str(value) for value in portfolio}


def added_devices(company_id, entity_id, product_ids=None, *, pending=True, portfolio=None):
    """{product_id: {device_id}} the entity added each product for, including add jobs still waiting."""
    from django.utils import timezone
    from .models import BuyerProductExportDate, BuyerProductExportJob, BuyerProductExportSelectionSnapshot
    wanted = {str(value) for value in product_ids} if product_ids is not None else None
    rows = BuyerProductExportDate.objects.filter(device_reference__isnull=False, **_scope(company_id, entity_id))
    if wanted is not None:
        rows = rows.filter(product_id__in=wanted)
    added = {}
    for product_id, device_id in rows.values_list("product_id", "device_reference"):
        added.setdefault(str(product_id), set()).add(str(device_id))
    if pending:
        # A job stuck for over an hour (lost worker) does not block the product for good.
        jobs = BuyerProductExportJob.objects.filter(status__in=["pending", "running", "processing"],
            created_at__gte=timezone.now() - timedelta(hours=1), **_scope(company_id, entity_id))
        snapshots = BuyerProductExportSelectionSnapshot.objects.filter(export_job__in=jobs).select_related("export_job")
        for snapshot in snapshots:
            devices = job_devices(snapshot.export_job, portfolio)
            for product_id in snapshot.product_ids or []:
                if wanted is None or str(product_id) in wanted:
                    added.setdefault(str(product_id), set()).update(devices)
    return added


def compatible_pairs(product_ids, device_ids):
    """{product_id: {device_id}} for current compatibility assertions within these devices."""
    from .models import ProductCompatibilityAssertion
    pairs = {}
    for product_id, device_id in ProductCompatibilityAssertion.objects.filter(
            product_id__in=list(product_ids), device_reference__in=list(device_ids),
            is_compatible=True, is_excluded=False).values_list("product_id", "device_reference"):
        pairs.setdefault(str(product_id), set()).add(str(device_id))
    return pairs


def already_added(company_id, entity_id, product_ids, device_ids, portfolio=None):
    """Products already added for every chosen device they fit, so adding them again changes nothing."""
    added = added_devices(company_id, entity_id, product_ids, portfolio=portfolio)
    fits = compatible_pairs(product_ids, device_ids)
    return {str(product_id) for product_id in product_ids
            if fits.get(str(product_id)) and fits[str(product_id)] <= added.get(str(product_id), set())}


def legacy_added_ids(company_id, entity_id, product_ids=None):
    """Products added before this rule (no device recorded), sent with portfolio-wide compatibility."""
    from .models import BuyerProductExportDate
    rows = BuyerProductExportDate.objects.filter(device_reference__isnull=True, **_scope(company_id, entity_id))
    if product_ids is not None:
        rows = rows.filter(product_id__in=[str(value) for value in product_ids])
    return {str(value) for value in rows.values_list("product_id", flat=True)}
