"""Poll Balaji finance API endpoints — invoices, credit memos, payments, returns."""
from datetime import timedelta
from django.db import transaction, IntegrityError
from django.utils import timezone
from .commerce_models import VendorCommerceProfile, VendorFinanceRecord, VendorReturnRecord, VendorCommercePollRun
from .catalog_config import path_value
from .catalog_sync import _reserve_request, audit
from .order_dispatch import profile_transport
from .catalog_transport import request_json, CatalogTransportError

FINANCE_ENDPOINTS = {
    'invoice': '/api/v1/invoices',
    'credit_memo': '/api/v1/credit-memos',
    'payment': '/api/v1/payments',
    'return': '/api/v1/returns',
}

MAX_PAGES = 20
# A run that has not finished within this time is taken to be lost (worker stopped,
# task never published) and no longer blocks the next sync of its kind.
RUNNING_LEASE = timedelta(minutes=15)
QUEUED_LEASE = timedelta(hours=1)
ACTIVE = ['queued', 'running', 'retrying']


def _release_stale_run(profile, run_kind):
    """Fail an active run that can no longer be making progress."""
    now = timezone.now()
    for run in VendorCommercePollRun.objects.filter(profile=profile, kind=run_kind, status__in=ACTIVE):
        if run.status == 'running':
            stale = run.lease_expires_at is None or run.lease_expires_at < now
        elif run.status == 'retrying':
            stale = run.next_retry_at is not None and run.next_retry_at + QUEUED_LEASE < now
        else:
            stale = run.created_at + QUEUED_LEASE < now
        if stale:
            run.status, run.error_code, run.completed_at = 'failed', 'STALE_RUN', now
            run.save(update_fields=['status', 'error_code', 'completed_at'])


def _resume_point(profile, run_kind):
    """(watermark, cursor) the next run starts from.

    The watermark is the one the last finished run ended with, so a sync asks only for
    what changed since. A run stopped by the page limit left its watermark untouched
    and its cursor saved; the next run continues from that cursor.
    """
    last = (VendorCommercePollRun.objects.filter(profile=profile, kind=run_kind, status__in=['completed', 'incomplete'])
            .order_by('-completed_at').first())
    if last is None:
        return '', None
    return last.watermark or '', (last.cursor if last.status == 'incomplete' else None)


def request_finance_sync(profile_id, *, kind='invoice', actor=None):
    profile = VendorCommerceProfile.objects.select_related(
        'connection__vendor_company', 'updated_by',
    ).get(pk=profile_id)
    if not profile.order_enabled or profile.adapter != 'balaji':
        return None
    if kind not in FINANCE_ENDPOINTS:
        return None
    _release_stale_run(profile, f'finance_{kind}')
    watermark, cursor = _resume_point(profile, f'finance_{kind}')
    run, created = VendorCommercePollRun.objects.get_or_create(
        profile=profile, kind=f'finance_{kind}',
        status__in=ACTIVE,
        defaults={
            'config_version': profile.config_version,
            'config_snapshot': profile.config,
            'status': 'queued',
            'watermark': watermark,
            'cursor': cursor,
        },
    )
    if created:
        audit(f'finance_sync_{kind}_queued', profile.connection,
              actor or profile.updated_by, profile_id=str(profile.pk))
        from .tasks import process_finance_sync
        transaction.on_commit(lambda: process_finance_sync.delay(str(run.pk)))
    return run


def process_finance_poll(run_id):
    run = VendorCommercePollRun.objects.select_related(
        'profile__connection__vendor_company', 'profile__updated_by',
    ).get(pk=run_id)
    if run.status not in ('queued', 'retrying'):
        return

    profile = run.profile
    kind = run.kind.replace('finance_', '')
    if kind not in FINANCE_ENDPOINTS:
        run.status = 'failed'
        run.error_code = 'UNKNOWN_FINANCE_KIND'
        run.save(update_fields=['status', 'error_code'])
        return

    endpoint = FINANCE_ENDPOINTS[kind]

    run.status = 'running'
    run.attempt_count += 1
    run.lease_expires_at = timezone.now() + RUNNING_LEASE
    run.save(update_fields=['status', 'attempt_count', 'lease_expires_at'])

    try:
        _reserve_request(profile.connection, catalog_rows=False)
        transport = profile_transport(profile, endpoint)
        params = {}
        if run.watermark:
            params['updated_since'] = run.watermark

        total_processed = 0
        unreadable = 0
        pages = 0
        latest_updated = run.watermark or ''
        provider_watermark = ''
        more_pages = False

        while True:
            if run.cursor:
                params['cursor'] = run.cursor.get('next', '')
            from .vendor_activity import vendor_activity
            with vendor_activity('finance_sync', vendor_company_id=profile.vendor_company_id, connection_id=profile.connection_id,
                                 profile_id=profile.pk):
                http_status, response = request_json(
                    transport, params, method='GET', accepted_statuses=(200,))
            if not isinstance(response, dict):
                break

            data = response.get('data')
            items = data.get(f'{kind}s', []) if isinstance(data, dict) else data
            if not isinstance(items, list):
                items = []

            for item in items:
                if not isinstance(item, dict):
                    continue
                try:
                    if kind == 'return':
                        _upsert_return(item, profile)
                    else:
                        _upsert_finance(item, kind, profile)
                except (ValueError, TypeError):
                    # One record with an amount we cannot read does not stop the others.
                    unreadable += 1
                    continue
                total_processed += 1
                item_updated = str(item.get('updated_at', ''))
                if item_updated > latest_updated:
                    latest_updated = item_updated

            pages += 1
            if isinstance(data, dict) and data.get('next_updated_since'):
                provider_watermark = str(data['next_updated_since'])
            next_cursor = data.get('next_cursor', '') if isinstance(data, dict) else ''
            if not next_cursor:
                break
            run.cursor = {'next': next_cursor}
            params['cursor'] = next_cursor
            if pages >= MAX_PAGES:
                more_pages = True
                break

        run.processed_count = total_processed
        run.review_count = unreadable
        run.completed_at = timezone.now()
        if more_pages:
            # Not everything was read: keep the cursor and the old watermark so the next
            # run continues here instead of reporting a complete sync.
            run.status = 'incomplete'
            run.error_code = 'PAGE_LIMIT_REACHED'
        else:
            run.status = 'completed'
            # The provider's own next watermark when it sends one, else the newest record seen.
            run.watermark = (provider_watermark or latest_updated)[:100]
            run.cursor = None
        run.save()
        audit(f'finance_sync_{kind}_done' if not more_pages else f'finance_sync_{kind}_incomplete', profile.connection,
              profile.updated_by, profile_id=str(profile.pk), processed=total_processed, unreadable=unreadable)

    except CatalogTransportError as exc:
        temporary = exc.status == 429 or (exc.status and exc.status >= 500)
        if temporary and run.attempt_count < 3:
            delay = exc.retry_after or min(900, 60 * 2 ** run.attempt_count)
            run.status = 'retrying'
            run.next_retry_at = timezone.now() + timedelta(seconds=delay)
            run.error_code = exc.code or 'TRANSPORT_ERROR'
            run.save()
            from .tasks import process_finance_sync
            process_finance_sync.apply_async(
                args=[str(run.pk)], countdown=delay, queue='vendor_commerce')
        else:
            run.status = 'failed'
            run.error_code = exc.code or 'TRANSPORT_ERROR'
            run.completed_at = timezone.now()
            run.save()

    except Exception as exc:
        run.status = 'failed'
        run.error_code = str(exc)[:100]
        run.completed_at = timezone.now()
        run.save()


def whole_cents(value):
    """An amount in whole cents. Raises ValueError for anything that is not a whole number."""
    from decimal import Decimal, InvalidOperation
    if value in (None, ''):
        return 0
    if isinstance(value, bool):
        raise ValueError('amount is not a number')
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise ValueError('amount is not a number') from None
    if not amount.is_finite() or amount != amount.to_integral_value():
        raise ValueError('amount is not whole cents')
    return int(amount)


def stated_currency(item):
    """The currency the vendor stated, upper case; empty when it stated none (never assumed)."""
    return str(item.get('currency') or '').strip().upper()[:3]


def _moment(value):
    from django.utils.dateparse import parse_datetime
    try:
        return parse_datetime(str(value)) if value else None
    except ValueError:
        return None


def keep_version(profile, record_kind, external_id, item, source, current_raw=None):
    """Keep this payload as a version of the record. Returns True when it should be applied.

    False means the payload is older than the one the record already holds (a late or
    replayed delivery): it is kept as history and the current record is left as it is.
    """
    import hashlib
    import json
    from .commerce_models import VendorFinanceRecordVersion
    incoming, current = _moment(item.get('updated_at')), _moment((current_raw or {}).get('updated_at'))
    try:
        stale = bool(incoming and current and incoming < current)
    except TypeError:  # one value has a time zone and the other has none
        stale = False
    payload_hash = hashlib.sha256(json.dumps(item, sort_keys=True, default=str).encode('utf-8')).hexdigest()
    VendorFinanceRecordVersion.objects.get_or_create(
        profile=profile, record_kind=record_kind, external_id=external_id[:200], payload_hash=payload_hash,
        defaults={'vendor_company': profile.vendor_company, 'raw_data': item, 'source': source,
                  'provider_updated_at': str(item.get('updated_at') or '')[:40], 'applied': not stale})
    return not stale


def _upsert_finance(item, kind, profile, source='api_sync'):
    external_id = str(item.get('id', ''))
    if not external_id:
        return None
    current = VendorFinanceRecord.objects.filter(profile=profile, record_type=kind, external_id=external_id[:200]).first()
    # Amounts are read before anything is stored, so an unreadable record leaves no trace as applied.
    amounts = (whole_cents(item.get('total_cents')), whole_cents(item.get('amount_due_cents') or item.get('amount_remaining_cents')))
    if not keep_version(profile, kind, external_id, item, source, current.raw_data if current else None):
        return current
    defaults = {
        'vendor_company': profile.vendor_company,
        'external_number': str(item.get('invoice_number') or item.get('number', ''))[:200],
        'status': str(item.get('status', ''))[:50],
        'total_cents': amounts[0],
        'amount_due_cents': amounts[1],
        'currency': stated_currency(item),
        'po_number': str(item.get('po_number', ''))[:150],
        'pdf_url': str(item.get('pdf_url', ''))[:1000],
        'raw_data': item,
        'source': source,
    }
    for date_field in ('issued_on', 'due_on'):
        raw = item.get(date_field)
        if raw:
            try:
                from django.utils.dateparse import parse_date
                defaults[date_field] = parse_date(str(raw)[:10])
            except (ValueError, TypeError):
                pass
    applied_to = item.get('applied_to')
    for applied in applied_to if isinstance(applied_to, list) else []:
        if isinstance(applied, dict) and applied.get('invoice_number') and not defaults['po_number']:
            defaults['po_number'] = str(applied.get('po_number', ''))[:150]
    try:
        record, _ = VendorFinanceRecord.objects.update_or_create(
            profile=profile, record_type=kind, external_id=external_id[:200],
            defaults=defaults,
        )
    except IntegrityError:  # the same record written by a webhook at the same moment
        record = VendorFinanceRecord.objects.filter(profile=profile, record_type=kind, external_id=external_id[:200]).first()
    return record


def _upsert_return(item, profile, source='api_sync'):
    external_id = str(item.get('id', ''))
    if not external_id:
        return None
    source_order = item.get('source_order', {})
    if not isinstance(source_order, dict):
        source_order = {}
    credit_memo = item.get('credit_memo', {})
    if not isinstance(credit_memo, dict):
        credit_memo = {}
    current = VendorReturnRecord.objects.filter(profile=profile, external_id=external_id[:200]).first()
    total = whole_cents(item.get('total_cents'))
    if not keep_version(profile, 'return', external_id, item, source, current.raw_data if current else None):
        return current
    defaults = {
        'vendor_company': profile.vendor_company,
        'status': str(item.get('status', ''))[:50],
        'source_order_number': str(source_order.get('order_number', ''))[:200],
        'po_number': str(source_order.get('po_number', '') or item.get('po_number', ''))[:150],
        'total_cents': total,
        'currency': stated_currency(item),
        'credit_memo_id': str(credit_memo.get('id', ''))[:200],
        'raw_data': item,
        'source': source,
    }
    try:
        record, _ = VendorReturnRecord.objects.update_or_create(
            profile=profile, external_id=external_id[:200],
            defaults=defaults,
        )
    except IntegrityError:
        record = VendorReturnRecord.objects.filter(profile=profile, external_id=external_id[:200]).first()
    return record


def dispatch_due_finance_syncs():
    """Hourly: start a sync of each finance kind for every profile that has finance sync switched on."""
    profiles = VendorCommerceProfile.objects.filter(
        finance_sync_enabled=True, adapter='balaji',
        connection__is_retired=False,
        vendor_company__status='active',
    ).values_list('pk', flat=True)[:50]
    started = 0
    for profile_id in profiles:
        for kind in ('invoice', 'credit_memo', 'payment', 'return'):
            try:
                run = request_finance_sync(profile_id, kind=kind)
                if run:
                    started += 1
            except Exception:
                pass
    return started
