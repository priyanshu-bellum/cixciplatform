"""Durable page-at-a-time catalog synchronization and weekly dispatch."""
from datetime import datetime, time, timedelta
from hashlib import sha256
import json
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.core.exceptions import ValidationError
from .catalog_config import saved_integration_mode, validate_config, path_value
from .catalog_transport import fetch_json, CatalogTransportError
from .models import VendorCatalogConnection, VendorCatalogSyncRun, VendorCatalogItem, VendorCatalogBudget

ACTIVE = ("queued", "running", "retrying")


def audit(event, connection, actor=None, *, status='success', **data):
    from apps.audit.models import AuditRecord
    AuditRecord.objects.create(event_code="integration.vendor_catalog." + event, event_description=json.dumps(data, default=str),
        status=status, actor_reference=getattr(actor, "id", None), company_scope_reference=connection.vendor_company_id,
        source_module="integration", source_record_type="VendorCatalogConnection", source_record_id=connection.id)


def publish_job(run_id, delay=0):
    # send_task deliberately queues even when unrelated legacy tasks use eager mode.
    from config.celery import app
    try:
        app.send_task("integration.vendor_catalog.process_page", args=[str(run_id)], queue="vendor_catalog", countdown=max(0, delay), retry=False)
    except Exception:
        # The durable queued/retrying row is picked up by the dispatcher again.
        VendorCatalogSyncRun.objects.filter(pk=run_id, status__in=ACTIVE).update(error_code="QUEUE_UNAVAILABLE")


def _publish_after_commit(run_id, delay=0):
    transaction.on_commit(lambda: publish_job(run_id, delay))


@transaction.atomic
def request_sync(connection, actor=None, trigger="manual", *, force_full=False):
    connection = VendorCatalogConnection.objects.select_for_update(of=("self",)).select_related("vendor_company").get(pk=connection.pk)
    if connection.is_retired or saved_integration_mode(connection.vendor_company) != "api":
        raise ValueError("Save the Vendor Company Profile in API Integration Mode before synchronizing.")
    if connection.vendor_company.company_type != "vendor" or connection.vendor_company.status in ("retired", "archived", "suspended"):
        raise ValueError("This Vendor is not available for synchronization.")
    validate_config(connection.config)
    existing = connection.sync_runs.filter(status__in=ACTIVE).first()
    if existing:
        return existing
    if force_full and connection.last_watermark:
        connection.last_watermark = ""
        connection.save(update_fields=["last_watermark", "updated_at"])
    run = VendorCatalogSyncRun.objects.create(connection=connection, requested_by=actor, trigger=trigger, config_version=connection.config_version)
    audit("requested", connection, actor, run_id=run.id, trigger=trigger, force_full=force_full)
    _publish_after_commit(run.id)
    return run


def _reset_at(connection, now):
    zone = ZoneInfo(connection.config.get("budget_timezone", "UTC"))
    tomorrow = now.astimezone(zone).date() + timedelta(days=1)
    return datetime.combine(tomorrow, time(), tzinfo=zone)


@transaction.atomic
def _reserve_request(connection, *, catalog_rows=True):
    now = timezone.now()
    zone = ZoneInfo(connection.config.get("budget_timezone", "UTC"))
    budget, _ = VendorCatalogBudget.objects.get_or_create(vendor_company_id=connection.vendor_company_id,
        origin=urlsplit(connection.endpoint_url).hostname, day=now.astimezone(zone).date())
    budget = VendorCatalogBudget.objects.select_for_update().get(pk=budget.pk)
    cfg = connection.config
    if (catalog_rows and budget.rows + cfg["page_size"] > cfg["daily_row_limit"]) or budget.requests >= cfg["daily_request_limit"]:
        raise CatalogTransportError("DAILY_BUDGET_REACHED", status=429, retry_after=int((_reset_at(connection, now) - now).total_seconds()))
    if now >= budget.window_started_at + timedelta(minutes=1):
        budget.window_started_at, budget.window_requests = now, 0
    if budget.window_requests >= cfg["requests_per_minute"]:
        raise CatalogTransportError("REQUEST_BUDGET_REACHED", status=429, retry_after=max(1, int((budget.window_started_at + timedelta(minutes=1) - now).total_seconds())))
    budget.requests += 1; budget.window_requests += 1
    budget.save(update_fields=["requests", "window_requests", "window_started_at"])
    return budget.pk


def catalog_request_params(config, cursor=None, *, limit=None):
    params = {config['limit_param']: config['page_size'] if limit is None else limit}
    mode = config['pagination']
    if mode == 'cursor' and cursor is not None:
        params[config['cursor_param']] = cursor
    elif mode == 'page':
        params[config.get('page_param', 'page')] = int(cursor or 1)
    elif mode == 'offset':
        params[config.get('offset_param', 'offset')] = int(cursor or 0)
    return params


IMAGE_BATCH = 20


def _process_deferred_images(deferred_images, top_up=False):
    """Download a bounded batch of products' images in parallel, then store them.

    Worker threads only fetch bytes; every database write stays on this thread.
    ``top_up`` also visits products that already have a primary image, to add the
    feed images they do not hold yet (the hourly retry); a sync page leaves those
    alone so it is not slowed by downloads.
    """
    from .catalog_media import prefetch_vendor_images, process_vendor_product_images, stored_source_urls, urls_to_fetch
    from apps.catalog.models import Product
    for start in range(0, len(deferred_images), IMAGE_BATCH):
        batch = deferred_images[start:start + IMAGE_BATCH]
        rows = Product.objects.filter(pk__in=[item[0] for item in batch])
        if not top_up:
            rows = rows.filter(primary_image_reference__isnull=True)
        products = {row.pk: row for row in rows}
        waiting = [row.pk for row in products.values() if row.status == 'draft' and not row.primary_image_reference]
        try:
            stored = stored_source_urls(products)
            fetched = prefetch_vendor_images(url for item in batch if item[0] in products
                for url in urls_to_fetch(products[item[0]], item[1], stored.get(item[0], set())))
        except Exception:
            fetched = None
        for product_pk, image_urls, vendor_company_id, actor_id, *_ in batch:
            try:
                product = products.get(product_pk)
                if product is not None and (top_up or not product.primary_image_reference):
                    process_vendor_product_images(product, image_urls, vendor_company_id, actor_id, fetched=fetched)
            except Exception:
                pass
        # BR-MED-002: a product created by this sync whose images could not be stored starts as a Draft.
        created = [item[0] for item in batch if len(item) > 4 and item[4]]
        if created and not top_up:
            from apps.catalog.services import draft_products_without_image
            draft_products_without_image(created, 'vendor_images_not_stored')
        # The images are stored: the "images still being processed" note no longer applies.
        clear_stored_image_notes(products.keys())
        if waiting:
            # BR-MED-002: a Draft held only for its image becomes Active once the image is stored.
            from apps.catalog.services import activate_drafts_with_image, logger
            try:
                activate_drafts_with_image(waiting)
            except Exception:
                # The images are stored; a product that could not be activated stays a Draft for an admin.
                logger.exception("Activating Drafts after their images were stored failed")


def clear_stored_image_notes(product_ids=None):
    """Drop MEDIA_REVIEW_REQUIRED from feed rows whose product now has its primary image.

    Every new synced row gets the note before its images are downloaded; a source row
    with any review note is hidden from buyers (source_visibility), so a stale note kept
    an Active product with its image out of every buyer catalog until the next change
    from the vendor. Other notes stay. Returns the number of rows changed.
    """
    import json
    from apps.audit.models import AuditRecord
    from .models import VendorCatalogItem
    rows = VendorCatalogItem.objects.filter(review_required=True, product__primary_image_reference__isnull=False)
    if product_ids is not None:
        rows = rows.filter(product_id__in=list(product_ids))
    changed = {}
    for item_id, errors, product_id, vendor_id in rows.values_list(
            "id", "review_errors", "product_id", "connection__vendor_company_id").iterator(chunk_size=500):
        errors = errors or []
        kept = [e for e in errors if not (isinstance(e, dict) and e.get("code") == "MEDIA_REVIEW_REQUIRED")]
        if len(kept) != len(errors):
            VendorCatalogItem.objects.filter(pk=item_id).update(review_errors=kept, review_required=bool(kept))
            changed.setdefault(vendor_id, []).append(str(product_id))
    for vendor_id, products in changed.items():
        AuditRecord.objects.create(event_code="integration.vendor_catalog.image_note_cleared", status="success",
            event_description=json.dumps({"rows": len(products), "products": products[:50]}),
            company_scope_reference=vendor_id, source_module="integration", source_record_type="VendorCatalogItem")
    return sum(len(products) for products in changed.values())


IMAGE_RETRY_BACKOFF_SECONDS = 6 * 60 * 60


def _missing_image_rows(vendor_company_id=None):
    """Listed feed rows linked to a product, oldest first (optionally one vendor)."""
    from .models import VendorCatalogItem
    rows = VendorCatalogItem.objects.filter(product__isnull=False, connection__is_retired=False, is_listed=True)
    if vendor_company_id:
        rows = rows.filter(connection__vendor_company_id=vendor_company_id)
    return rows.select_related("connection", "connection__vendor_company", "product").order_by("last_seen_at", "pk")


def _feed_images(item):
    from .catalog_import import mapped_values
    try:
        fields, _ = mapped_values(item.payload, item.connection.config)
    except (KeyError, TypeError):
        fields = {}
    images = fields.get("images")
    return images if images and isinstance(images, list) else None


def missing_vendor_images_report(vendor_company_id=None):
    """Per vendor: listed products, products without a primary image, products and image URLs still to download.

    Reads only the stored feed rows and media records; nothing is downloaded.
    """
    from itertools import islice
    from .catalog_media import stored_source_urls, urls_to_fetch
    report = {}
    iterator = _missing_image_rows(vendor_company_id).iterator(chunk_size=200)
    while True:
        chunk = list(islice(iterator, 200))
        if not chunk:
            break
        stored = stored_source_urls(item.product_id for item in chunk)
        for item in chunk:
            vendor = report.setdefault(item.connection.vendor_company.name, {
                "products": 0, "no_primary_image": 0, "products_missing_images": 0, "images_missing": 0, "no_feed_images": 0})
            vendor["products"] += 1
            if not item.product.primary_image_reference:
                vendor["no_primary_image"] += 1
            images = _feed_images(item)
            if not images:
                vendor["no_feed_images"] += 1
                continue
            missing = urls_to_fetch(item.product, images, stored.get(item.product_id, set()))
            if missing:
                vendor["products_missing_images"] += 1
                vendor["images_missing"] += len(missing)
    return report


def retry_missing_vendor_images(limit=200, vendor_company_id=None, ignore_backoff=False, skip=None):
    """Fetch the vendor images a product should have and does not hold yet.

    Covers products with no primary image and products whose feed row lists
    images that are not stored (a failed download, or images the vendor added
    later). A failed download used to wait until the vendor changed the product.
    Each product is attempted at most once per backoff window, from the image
    URLs already stored with its source row; no provider API call is made.
    """
    from itertools import islice
    from django.core.cache import cache
    from .catalog_media import stored_source_urls, urls_to_fetch
    rows = _missing_image_rows(vendor_company_id)
    skip = skip if skip is not None else set()
    deferred, checked = [], 0
    iterator = rows.iterator(chunk_size=200)
    while len(deferred) < limit:
        chunk = list(islice(iterator, 200))
        if not chunk:
            break
        stored = stored_source_urls(item.product_id for item in chunk)
        for item in chunk:
            if len(deferred) >= limit:
                break
            if item.product_id in skip:
                continue  # already tried in this run (fetch_missing_vendor_images loop)
            images = _feed_images(item)
            has_images = images is not None
            if item.product.primary_image_reference and not (
                    has_images and urls_to_fetch(item.product, images, stored.get(item.product_id, set()))):
                continue  # nothing missing
            checked += 1
            if not has_images:
                continue
            # The hourly job waits 6 h between attempts per product; the admin command may skip the wait.
            if not cache.add(f"vendor-image-retry:{item.product_id}", 1, IMAGE_RETRY_BACKOFF_SECONDS) and not ignore_backoff:
                continue
            deferred.append((item.product_id, images, item.connection.vendor_company_id, item.connection.updated_by_id))
    if deferred:
        _process_deferred_images(deferred, top_up=True)
    from apps.catalog.models import Product
    attempted_ids = [row[0] for row in deferred]
    skip.update(attempted_ids)
    linked = Product.objects.filter(pk__in=attempted_ids, primary_image_reference__isnull=False).count()
    return {"checked": checked, "attempted": len(deferred), "linked": linked}


def test_catalog_connection(connection, actor):
    """Bounded authenticated preview, not a successful catalog import."""
    if (connection.is_retired or saved_integration_mode(connection.vendor_company) != 'api'
            or connection.vendor_company.status in ('retired', 'archived', 'suspended')):
        raise ValidationError('Save an available Vendor in API mode before testing.')
    config = validate_config(connection.config)
    limit = min(3, config['page_size'])
    budget_id = _reserve_request(connection)
    try:
        from .vendor_activity import vendor_activity
        with vendor_activity('catalog_test', vendor_company_id=connection.vendor_company_id, connection_id=connection.pk, bodies=False):
            payload = fetch_json(connection, catalog_request_params(config, limit=limit))
        if config.get('success_path') and path_value(payload, config['success_path']) is not True:
            raise CatalogTransportError('PROVIDER_REPORTED_FAILURE')
        items = path_value(payload, config['items_path'])
        if not isinstance(items, list) or len(items) > limit or any(not isinstance(item, dict) for item in items):
            raise CatalogTransportError('INVALID_PAGE_SHAPE')
        from django.db.models import F
        VendorCatalogBudget.objects.filter(pk=budget_id).update(rows=F('rows') + len(items))
        from .catalog_import import mapped_values
        from .catalog_secrets import decrypt_credentials, redact
        secrets = list(decrypt_credentials(connection).values())
        samples = []
        for item in items:
            fields, _ = mapped_values(redact(item, secrets), config)
            samples.append({key: str(fields[key])[:200] for key in ('sku', 'name', 'brand') if key in fields})
        audit('connection_tested', connection, actor, sample_count=len(items), http_status=200)
        return {'http_status': 200, 'sample_count': len(items), 'samples': samples, 'imported_count': 0,
                'detail': 'Connection succeeded. Preview only; use Sync Now to import. Missing required Product data remains in review.'}
    except CatalogTransportError as error:
        audit('connection_test_failed', connection, actor, status='failure', code=error.code)
        raise


def delta_run(connection, run):
    """A run that asks only for rows changed since the last one: scheduled runs of a connection that opts
    in with ``delta_sync``. Every other run reads the whole catalog (Balaji sends it whole anyway)."""
    return bool(connection.config.get("delta_sync")) and run.trigger not in ("manual", "review")


def _page(connection, run):
    if run.trigger == "review":
        query = connection.source_items.filter(review_required=True).order_by("pk")
        if run.page_cursor:
            query = query.filter(pk__gt=run.page_cursor)
        rows = list(query[:connection.config["page_size"] + 1])
        next_cursor = str(rows[-2].pk) if len(rows) > connection.config["page_size"] else None
        return [row.payload for row in rows[:connection.config["page_size"]]], next_cursor, None
    cfg = connection.config
    params = catalog_request_params(cfg, run.page_cursor)
    if delta_run(connection, run) and run.page_index == 0 and connection.last_watermark:
        params[cfg.get("updated_since_param", "updated_since")] = connection.last_watermark
    mode = cfg["pagination"]
    budget_id = _reserve_request(connection)
    from .vendor_activity import vendor_activity
    # Catalog pages are large: metadata only (bodies only when the vendor refuses).
    with vendor_activity('catalog_sync', vendor_company_id=connection.vendor_company_id, connection_id=connection.pk, bodies=False):
        payload = fetch_json(connection, params)
    if cfg.get("success_path") and path_value(payload, cfg["success_path"]) is not True:
        raise CatalogTransportError("PROVIDER_REPORTED_FAILURE")
    items = path_value(payload, cfg["items_path"])
    if not isinstance(items, list) or len(items) > cfg["page_size"] or any(not isinstance(item, dict) for item in items):
        raise CatalogTransportError("INVALID_PAGE_SHAPE")
    from django.db.models import F
    VendorCatalogBudget.objects.filter(pk=budget_id).update(rows=F("rows") + len(items))
    if mode == "cursor":
        missing = object()
        next_cursor = path_value(payload, cfg["next_cursor_path"], missing)
        if next_cursor is missing or (next_cursor is not None and (not isinstance(next_cursor, (str, int)) or isinstance(next_cursor, bool) or not str(next_cursor) or len(str(next_cursor)) > 4096)):
            raise CatalogTransportError("INVALID_PAGINATION")
    elif mode in ("page", "offset"):
        has_more = path_value(payload, cfg["has_more_path"])
        if type(has_more) is not bool:
            raise CatalogTransportError("INVALID_PAGINATION")
        next_cursor = (int(run.page_cursor or (1 if mode == "page" else 0)) + (1 if mode == "page" else cfg["page_size"])) if has_more else None
    else:
        next_cursor = None
    watermark = path_value(payload, cfg.get("watermark_path", "")) if cfg.get("watermark_path") else None
    if watermark is not None:
        try:
            parsed = parse_datetime(watermark) if isinstance(watermark, str) else None
            if not parsed or timezone.is_naive(parsed):
                raise ValueError()
        except (ValueError, TypeError):
            raise CatalogTransportError("INVALID_WATERMARK")
    return items, next_cursor, watermark


def _fail(run_id, token, error):
    with transaction.atomic():
        run = VendorCatalogSyncRun.objects.select_for_update().get(pk=run_id)
        if run.lease_token != token or run.status != "running":
            return
        now = timezone.now()
        temporary = error.status == 429 or (error.status is not None and error.status >= 500)
        if temporary and (run.attempt_count < 5 or error.status == 429):
            delay = error.retry_after or min(3600, 30 * 2 ** min(run.attempt_count, 6))
            run.status, run.next_retry_at = "retrying", now + timedelta(seconds=delay)
            _publish_after_commit(run.id, delay)
        else:
            run.status, run.completed_at = "failed", now
        run.error_code = error.code
        run.lease_token, run.lease_expires_at = None, None
        run.save()
        VendorCatalogConnection.objects.filter(pk=run.connection_id).update(last_error_code=error.code)
        audit("page_failed", run.connection, run.requested_by, run_id=run.id, code=error.code, retry_at=run.next_retry_at)


def process_sync_page(run_id):
    connection_id = VendorCatalogSyncRun.objects.only("connection_id").get(pk=run_id).connection_id
    with transaction.atomic():
        connection = VendorCatalogConnection.objects.select_for_update(of=("self",)).select_related("vendor_company", "updated_by").get(pk=connection_id)
        run = VendorCatalogSyncRun.objects.select_for_update().get(pk=run_id)
        now = timezone.now()
        if run.status not in ACTIVE or (run.next_retry_at and run.next_retry_at > now) or (run.status == "running" and run.lease_expires_at and run.lease_expires_at > now):
            return
        if connection.is_retired or connection.vendor_company.company_type != 'vendor' or connection.vendor_company.status in ('retired', 'archived', 'suspended') or saved_integration_mode(connection.vendor_company) != "api" or connection.config_version != run.config_version:
            run.status, run.error_code, run.completed_at = "cancelled", "CONNECTION_CHANGED", now
            run.save(); return
        token = uuid4()
        run.status, run.lease_token, run.lease_expires_at = "running", token, now + timedelta(minutes=3)
        run.started_at = run.started_at or now
        run.attempt_count += 1
        run.save()
    try:
        actor = run.requested_by or connection.updated_by
        if not actor or not actor.is_active or not actor.is_cixci_admin:
            raise CatalogTransportError("CONFIGURING_ADMIN_REQUIRED")
        from .catalog_onboarding import activate_catalog_vendor
        activate_catalog_vendor(connection, actor, statuses=('draft',))
        items, next_cursor, watermark = _page(connection, run)
        if next_cursor is not None:
            cursor_hash = sha256(str(next_cursor).encode()).hexdigest()
            if cursor_hash in run.cursor_hashes or run.page_index >= 999:
                raise CatalogTransportError("PAGINATION_LOOP")
        else:
            cursor_hash = None
        with transaction.atomic():
            current = VendorCatalogConnection.objects.select_for_update(of=("self",)).select_related("vendor_company").get(pk=connection_id)
            run = VendorCatalogSyncRun.objects.select_for_update().get(pk=run_id)
            if run.status != "running" or run.lease_token != token:
                return
            if current.config_version != run.config_version or current.vendor_company.company_type != 'vendor' or current.vendor_company.status in ('retired', 'archived', 'suspended') or saved_integration_mode(current.vendor_company) != "api" or current.is_retired:
                run.status, run.error_code, run.completed_at = "cancelled", "CONNECTION_CHANGED", timezone.now()
                run.save(); return
            from .catalog_import import ingest_rows
            from apps.catalog.services import defer_buyer_projection_refresh
            with defer_buyer_projection_refresh():
                counts, deferred_images = ingest_rows(current, run, items, actor)
            for name, value in counts.items():
                setattr(run, name, getattr(run, name) + value)
            changed_for_buyers = bool(counts.get("created_count") or counts.get("updated_count"))
            run.rows_seen += len(items); run.page_index += 1
            run.page_cursor = next_cursor
            run.attempt_count, run.next_retry_at, run.error_code = 0, None, ""
            run.lease_token, run.lease_expires_at = None, None
            if cursor_hash:
                run.cursor_hashes = [*run.cursor_hashes, cursor_hash]
                run.status = "queued"
                _publish_after_commit(run.id)
            else:
                run.status, run.completed_at = "completed", timezone.now()
                if run.trigger != "review":
                    # Rows a delta run did not send are unchanged, not gone: only a full read marks absence.
                    if not run.error_count and not delta_run(current, run):
                        if current.source_items.exclude(last_seen_run=run).filter(is_listed=True).update(is_listed=False):
                            changed_for_buyers = True
                    current.last_synced_at = run.completed_at
                    if not run.error_count:
                        current.last_watermark = watermark or current.last_watermark
                    current.next_sync_at = run.completed_at + timedelta(hours=current.sync_interval_hours) if current.schedule_enabled else None
                    current.last_error_code = ""
                    current.save(update_fields=["last_synced_at", "last_watermark", "next_sync_at", "last_error_code", "updated_at"])
                audit("completed", current, actor, run_id=run.id, rows=run.rows_seen, created=run.created_count, updated=run.updated_count, review=run.review_count)
            run.save()
            # One bulk invalidation per page; source Product and completed history are untouched.
            from .catalog_notifications import notify_catalog_review
            notify_catalog_review(current,run,counts.get('review_count',0))
            # Buyer catalogs are rebuilt only when a product changed; stock-only pages leave them.
            if changed_for_buyers:
                from apps.catalog.models import BuyerScopedCompatibilityProjection
                BuyerScopedCompatibilityProjection.objects.exclude(status="review_required").update(status="review_required", review_required_reason="vendor_catalog_sync")
        if deferred_images:
            _process_deferred_images(deferred_images)
    except CatalogTransportError as error:
        _fail(run_id, token, error)
    except ValidationError:
        _fail(run_id, token, CatalogTransportError("CONFIGURATION_REQUIRED"))
    except Exception:
        _fail(run_id, token, CatalogTransportError("PAGE_IMPORT_FAILED", status=503))


def dispatch_due_syncs():
    now = timezone.now()
    queued = 0
    due = VendorCatalogConnection.objects.filter(schedule_enabled=True, is_retired=False, next_sync_at__lte=now).select_related("vendor_company")
    for connection in due.iterator(chunk_size=100):
        if saved_integration_mode(connection.vendor_company) != "api" or connection.sync_runs.filter(status__in=ACTIVE).exists():
            continue
        try:
            request_sync(connection, trigger="scheduled"); queued += 1
        except (ValidationError, ValueError):
            continue
    from django.db.models import Q
    pending = VendorCatalogSyncRun.objects.filter(Q(status="queued") | Q(status="retrying", next_retry_at__lte=now) | Q(status="running", lease_expires_at__lte=now))
    for identifier in pending.values_list("id", flat=True).iterator(chunk_size=100):
        publish_job(identifier)
    return {"queued": queued}
