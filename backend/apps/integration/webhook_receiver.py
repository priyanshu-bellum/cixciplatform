"""Inbound vendor webhook receiver with signature verification and dedup."""
import hashlib
import hmac
import json
import time
from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from .commerce_models import VendorCommerceProfile, VendorWebhookReceipt
from .catalog_config import path_value


MAX_PAYLOAD = 512 * 1024
TIMESTAMP_TOLERANCE = 300
WEBHOOK_RATE_LIMIT = 120  # max requests per window per receiver
WEBHOOK_RATE_WINDOW = 60  # seconds


def read_webhook_secret(profile):
    raw = profile.encrypted_webhook_secret
    if not raw:
        return None
    try:
        from cryptography.fernet import Fernet, MultiFernet
        parts = raw.split('|')
        if len(parts) >= 2:
            keys = parts[:-1]
            token = parts[-1]
            if len(keys) > 1:
                f = MultiFernet([Fernet(k) for k in keys])
            else:
                f = Fernet(keys[0])
            return f.decrypt(token.encode())
        from django.conf import settings
        env_keys = getattr(settings, 'VENDOR_CATALOG_ENCRYPTION_KEYS', [])
        if isinstance(env_keys, str):
            env_keys = [k.strip() for k in env_keys.split(',') if k.strip()]
        if env_keys:
            f = MultiFernet([Fernet(k.encode() if isinstance(k, str) else k) for k in env_keys])
            return f.decrypt(raw.encode())
        return None
    except Exception:
        return None


def encrypt_webhook_secret(secret_bytes):
    from cryptography.fernet import Fernet, MultiFernet
    from django.conf import settings
    env_keys = getattr(settings, 'VENDOR_CATALOG_ENCRYPTION_KEYS', [])
    if isinstance(env_keys, str):
        env_keys = [k.strip() for k in env_keys.split(',') if k.strip()]
    if env_keys:
        f = MultiFernet([Fernet(k.encode() if isinstance(k, str) else k) for k in env_keys]) if len(env_keys) > 1 else Fernet(env_keys[0].encode() if isinstance(env_keys[0], str) else env_keys[0])
        return f.encrypt(secret_bytes).decode()
    key = Fernet.generate_key()
    f = Fernet(key)
    return key.decode() + '|' + f.encrypt(secret_bytes).decode()


@method_decorator(csrf_exempt, name='dispatch')
class WebhookReceiverView(View):
    http_method_names = ['post']

    def post(self, request, receiver_id):
        """Every delivery to a known receiver is recorded in Vendor Activity, accepted or refused."""
        started = time.monotonic()
        response = self._receive(request, receiver_id)
        if response.status_code != 429:
            try:
                profile = VendorCommerceProfile.objects.filter(receiver_id=receiver_id).first()
            except (ValueError, ValidationError):
                profile = None
            if profile is not None:
                from .vendor_activity import record_inbound
                record_inbound(profile=profile, receiver_id=receiver_id, request=request, response=response,
                               duration_ms=int((time.monotonic() - started) * 1000))
        return response

    def _receive(self, request, receiver_id):
        cache_key = f'webhook_rl:{receiver_id}'
        hits = cache.get(cache_key, 0)
        if hits >= WEBHOOK_RATE_LIMIT:
            return JsonResponse({'error': 'rate_limited'}, status=429)
        cache.set(cache_key, hits + 1, WEBHOOK_RATE_WINDOW)

        try:
            profile = VendorCommerceProfile.objects.select_related(
                'connection__vendor_company'
            ).get(receiver_id=receiver_id, webhook_enabled=True)
        except (VendorCommerceProfile.DoesNotExist, ValueError):
            return JsonResponse({'error': 'not_found'}, status=404)

        if not profile.connection.vendor_company.status == 'active':
            return JsonResponse({'error': 'vendor_inactive'}, status=403)

        body = request.body
        if len(body) > MAX_PAYLOAD:
            return JsonResponse({'error': 'payload_too_large'}, status=413)

        config = profile.config.get('webhook', {})
        scheme = config.get('scheme', 'timestamp_hmac')
        sig_header = request.META.get(
            'HTTP_' + config.get('signature_header', 'X-Signature').upper().replace('-', '_'), ''
        )

        if scheme == 'balaji_v1':
            if not self._verify_balaji(body, sig_header, profile):
                return JsonResponse({'error': 'invalid_signature'}, status=401)
        elif scheme == 'timestamp_hmac':
            ts_header = request.META.get(
                'HTTP_' + config.get('timestamp_header', 'X-Timestamp').upper().replace('-', '_'), ''
            )
            if not self._verify_timestamp(body, sig_header, ts_header, profile, config):
                return JsonResponse({'error': 'invalid_signature'}, status=401)
        else:
            return JsonResponse({'error': 'unsupported_scheme'}, status=400)

        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return JsonResponse({'error': 'invalid_json'}, status=400)

        if not isinstance(payload, dict):
            return JsonResponse({'error': 'invalid_payload'}, status=400)

        event_id = str(path_value(payload, config.get('id_path', 'id')) or '')
        event_type = str(path_value(payload, config.get('type_path', 'type')) or '')
        is_test = bool(path_value(payload, config.get('test_path', 'test')))

        if not event_id or not event_type:
            return JsonResponse({'error': 'missing_event_fields'}, status=400)

        allowed_events = config.get('events', [])
        if event_type not in allowed_events:
            return JsonResponse({'status': 'ignored', 'reason': 'unsubscribed_event'}, status=200)

        payload_hash = hashlib.sha256(body).hexdigest()

        from .catalog_secrets import encrypt_credentials as _enc
        try:
            encrypted_payload = _encrypt_payload(body)
        except Exception:
            encrypted_payload = ''

        try:
            # Own savepoint: a duplicate must not break an enclosing transaction (the
            # delivery is recorded in Vendor Activity right after).
            with transaction.atomic():
                receipt = VendorWebhookReceipt.objects.create(
                    profile=profile,
                    provider_event_id=event_id[:200],
                    event_type=event_type[:100],
                    is_test=is_test,
                    payload_hash=payload_hash,
                    encrypted_payload=encrypted_payload,
                    status='received',
                )
        except IntegrityError:
            receipt = VendorWebhookReceipt.objects.filter(profile=profile, provider_event_id=event_id[:200]).first()
            if receipt is None or receipt.status != 'failed':
                return JsonResponse({'status': 'duplicate', 'event_id': event_id}, status=200)
            # The first delivery of this event failed while being handled: the vendor
            # sending it again is the chance to handle it, not a duplicate to drop.
            receipt.error_code = ''

        route = config.get('event_routes', {}).get(event_type, 'ignore')
        if route == 'ignore' or is_test:
            receipt.status = 'skipped'
            receipt.processed_at = timezone.now()
            receipt.save(update_fields=['status', 'processed_at'])
            return JsonResponse({'status': 'accepted', 'event_id': event_id}, status=200)

        try:
            data = path_value(payload, config.get('data_path', 'data')) or {}
            _dispatch_event(route, event_type, data, profile, config, receipt)
            # A handler that could not match the event records why; it must not
            # be reported as processed.
            receipt.status = 'skipped' if receipt.error_code else 'processed'
            receipt.processed_at = timezone.now()
            receipt.save(update_fields=['status', 'error_code', 'processed_at'])
        except Exception as exc:
            receipt.status = 'failed'
            receipt.error_code = str(exc)[:100]
            receipt.processed_at = timezone.now()
            receipt.save(update_fields=['status', 'error_code', 'processed_at'])

        return JsonResponse({'status': 'accepted', 'event_id': event_id}, status=200)

    def _verify_balaji(self, payload_bytes, signature, profile):
        """Balaji signature format: 't=<unix_ts>,v1=<hmac_hex>' — HMAC of '{ts}.{body}'."""
        key = read_webhook_secret(profile)
        if not key:
            return False
        parts = {}
        for segment in signature.split(','):
            if '=' in segment:
                k, v = segment.split('=', 1)
                parts[k.strip()] = v.strip()
        ts = parts.get('t', '')
        v1 = parts.get('v1', '')
        if not ts or not v1:
            return False
        try:
            if abs(time.time() - int(ts)) > TIMESTAMP_TOLERANCE:
                return False
        except (ValueError, TypeError):
            return False
        message = f'{ts}.'.encode() + payload_bytes
        expected = hmac.new(key, message, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, v1)

    def _verify_timestamp(self, payload_bytes, signature, timestamp, profile, config):
        key = read_webhook_secret(profile)
        if not key:
            return False
        try:
            ts = int(timestamp)
            if abs(time.time() - ts) > TIMESTAMP_TOLERANCE:
                return False
        except (ValueError, TypeError):
            return False
        message = f'{ts}.'.encode() + payload_bytes
        expected = hmac.new(key, message, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)


def _encrypt_payload(payload_bytes):
    """Seal the raw event with the platform key ring so support can read it later.

    The previous version looked for a setting that does not exist and fell back
    to a key generated per call, which made every stored payload unreadable.
    Without a configured key ring nothing is stored rather than something that
    can never be opened.
    """
    from .catalog_secrets import key_ring
    return key_ring().encrypt(payload_bytes).decode()


def decrypt_payload(receipt):
    """Raw JSON text of a stored event, or '' when it was not sealed with the key ring."""
    if not receipt.encrypted_payload:
        return ''
    from cryptography.fernet import InvalidToken
    from django.core.exceptions import ValidationError
    from .catalog_secrets import key_ring
    try:
        return key_ring().decrypt(receipt.encrypted_payload.encode()).decode()
    except (InvalidToken, ValidationError, UnicodeError):
        return ''


def _dispatch_event(route, event_type, data, profile, config, receipt):
    from .webhook_handlers import (
        handle_order_event, handle_shipment_event,
        handle_finance_event, handle_return_event, handle_inventory_event,
    )
    if route == 'order':
        record_path = config.get('order_record_path', 'order')
        record = path_value(data, record_path) if record_path else data
        handle_order_event(event_type, record or data, profile, receipt)
    elif route == 'shipment':
        record_path = config.get('shipment_record_path', 'shipment')
        record = path_value(data, record_path) if record_path else data
        handle_shipment_event(event_type, record or data, profile, receipt)
    elif route == 'finance':
        record_type_map = {
            'invoice.created': 'invoice', 'invoice.paid': 'invoice',
            'credit_memo.created': 'credit_memo', 'payment.applied': 'payment',
        }
        rtype = record_type_map.get(event_type, 'invoice')
        record_path = config.get(f'{rtype}_record_path', rtype)
        record = path_value(data, record_path) if record_path else data
        handle_finance_event(event_type, rtype, record or data, profile, receipt)
    elif route == 'return':
        record_path = config.get('return_record_path', 'return')
        record = path_value(data, record_path) if record_path else data
        handle_return_event(event_type, record or data, profile, receipt)
    elif route == 'inventory':
        record_path = config.get('item_record_path', 'item')
        record = path_value(data, record_path) if record_path else data
        handle_inventory_event(event_type, record or data, profile, receipt)
