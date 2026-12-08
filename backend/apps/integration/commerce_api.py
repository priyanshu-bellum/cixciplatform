"""Vendor Commerce Profile management API — generic for any vendor adapter."""
from copy import deepcopy
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.tenant.mixins import CheckAccessMixin
from .commerce_models import (
    VendorCommerceProfile, SupplierOrderDispatch,
    VendorWebhookReceipt, VendorCommercePollRun, VendorFinanceRecordVersion,
    VendorOutboundDelivery, VendorFinanceRecord, VendorReturnRecord,
    OUTBOUND_EVENTS, OUTBOUND_EVENT_KEYS,
)
from .commerce_config import (
    GENERIC_COMMERCE_CONFIG, BALAJI_COMMERCE_CONFIG,
    validate_commerce_config,
)
from .catalog_sync import audit
from .webhook_receiver import encrypt_webhook_secret
import secrets


class CommerceProfileSerializer(serializers.ModelSerializer):
    webhook_secret = serializers.CharField(write_only=True, required=False, allow_blank=True)
    # Where the vendor ships: {"mode": unconfigured|address|address_id|store_id, "address_id", "store_id"}.
    ship_to = serializers.DictField(write_only=True, required=False)
    has_webhook_secret = serializers.SerializerMethodField()
    has_outbound_secret = serializers.SerializerMethodField()
    webhook_url = serializers.SerializerMethodField()
    connection_label = serializers.CharField(source='connection.label', read_only=True)
    vendor_name = serializers.CharField(source='vendor_company.name', read_only=True)
    available_outbound_events = serializers.SerializerMethodField()

    class Meta:
        model = VendorCommerceProfile
        fields = (
            'id', 'connection', 'vendor_company', 'adapter', 'mode',
            'order_enabled', 'webhook_enabled', 'polling_enabled', 'finance_sync_enabled',
            'outbound_enabled', 'outbound_url', 'outbound_events',
            'config', 'config_version', 'receiver_id',
            'webhook_secret', 'ship_to', 'has_webhook_secret', 'has_outbound_secret', 'webhook_url', 'provider_webhook_id',
            'available_outbound_events',
            'next_poll_at', 'connection_label', 'vendor_name',
            'created_at', 'updated_at',
        )
        read_only_fields = (
            'id', 'config_version', 'receiver_id', 'provider_webhook_id',
            'connection_label', 'vendor_name',
            'created_at', 'updated_at',
        )

    def get_has_webhook_secret(self, obj):
        return bool(obj.encrypted_webhook_secret)

    def get_has_outbound_secret(self, obj):
        return bool(obj.encrypted_outbound_secret)

    def get_webhook_url(self, obj):
        # Shown before webhooks are enabled: the vendor needs this URL to register the
        # webhook and return its signing secret. The receiver refuses events until the
        # profile has webhooks enabled with that secret.
        if obj.receiver_id:
            return f'/api/v1/integration/webhooks/{obj.receiver_id}/'
        return None

    def get_available_outbound_events(self, obj):
        return [{'key': k, 'label': v} for k, v in OUTBOUND_EVENTS]

    def validate_outbound_events(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError('Must be a list of event keys.')
        invalid = set(value) - OUTBOUND_EVENT_KEYS
        if invalid:
            raise serializers.ValidationError(
                f'Unsupported events: {", ".join(sorted(invalid))}')
        return list(set(value))

    def validate(self, data):
        connection = data.get('connection') or getattr(self.instance, 'connection', None)
        vendor = data.get('vendor_company') or getattr(self.instance, 'vendor_company', None)
        if connection and vendor and connection.vendor_company_id != vendor.pk:
            raise serializers.ValidationError({'connection': 'Choose an API connection of this vendor.'})
        # Without an explicit config the profile takes its adapter's verified template
        # (the model default is the generic one, which the Balaji adapter refuses).
        adapter = data.get('adapter') or getattr(self.instance, 'adapter', 'generic_json')
        if data.get('finance_sync_enabled', getattr(self.instance, 'finance_sync_enabled', False)) and adapter != 'balaji':
            raise serializers.ValidationError({'finance_sync_enabled': 'Finance sync is only available for the Balaji adapter.'})
        if 'config' not in data and (self.instance is None or adapter != self.instance.adapter):
            data['config'] = deepcopy(BALAJI_COMMERCE_CONFIG if adapter == 'balaji' else GENERIC_COMMERCE_CONFIG)
        ship_to = data.pop('ship_to', None)
        if ship_to is not None:
            config = deepcopy(data.get('config') or self.instance.config)
            address_id = ship_to.get('address_id')
            config['ship_to'] = {
                'mode': ship_to.get('mode') or 'unconfigured',
                'address_id': int(address_id) if str(address_id or '').strip().isdigit() else None,
                'store_id': str(ship_to.get('store_id') or '').strip(),
            }
            data['config'] = config
        webhook_secret = data.pop('webhook_secret', None)
        if webhook_secret:
            data['encrypted_webhook_secret'] = encrypt_webhook_secret(
                webhook_secret.encode())
        return data

    def create(self, validated_data):
        validated_data['updated_by'] = self.context['request'].user
        return super().create(validated_data)

    def update(self, instance, validated_data):
        validated_data['updated_by'] = self.context['request'].user
        return super().update(instance, validated_data)


class DispatchSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierOrderDispatch
        exclude = ['lease_token', 'encrypted_transport_credentials']
        read_only_fields = [f.name for f in SupplierOrderDispatch._meta.fields]


class WebhookReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorWebhookReceipt
        exclude = ['encrypted_payload']
        read_only_fields = [f.name for f in VendorWebhookReceipt._meta.fields]


class OutboundDeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorOutboundDelivery
        fields = (
            'id', 'event_type', 'status', 'attempt_count',
            'last_response_code', 'last_error', 'delivered_at', 'created_at',
        )
        read_only_fields = fields


class FinanceRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorFinanceRecord
        fields = (
            'id', 'record_type', 'external_id', 'external_number',
            'status', 'issued_on', 'due_on', 'total_cents',
            'amount_due_cents', 'currency', 'po_number', 'pdf_url',
            'source', 'created_at', 'updated_at',
        )
        read_only_fields = fields


class FinanceRecordVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorFinanceRecordVersion
        fields = ('id', 'record_kind', 'external_id', 'source', 'provider_updated_at', 'applied', 'received_at', 'raw_data')
        read_only_fields = fields


class ReturnRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorReturnRecord
        fields = (
            'id', 'external_id', 'status', 'source_order_number',
            'po_number', 'total_cents', 'currency', 'credit_memo_id',
            'source', 'created_at', 'updated_at',
        )
        read_only_fields = fields


class PollRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorCommercePollRun
        exclude = ['lease_token', 'cursor_hashes']
        read_only_fields = [f.name for f in VendorCommercePollRun._meta.fields]


class VendorCommerceProfileViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    serializer_class = CommerceProfileSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']
    action_capability_map = {
        'list': 'integration.connection.read',
        'retrieve': 'integration.connection.read',
        'dispatches': 'integration.connection.read',
        'webhooks': 'integration.connection.read',
        'polls': 'integration.connection.read',
        'outbound_log': 'integration.connection.read',
        'finance_records': 'integration.connection.read',
        'finance_record_history': 'integration.connection.read',
        'return_records': 'integration.connection.read',
        'generate_outbound_secret': 'integration.connection.write',
        'rotate_outbound_secret': 'integration.connection.write',
        'cancel_order': 'integration.connection.write',
        'register_webhook': 'integration.connection.write',
        'rotate_webhook_secret': 'integration.connection.write',
        'test_webhook': 'integration.connection.write',
        'sync_finance': 'integration.connection.write',
    }

    def check_permissions(self, request):
        super().check_permissions(request)
        if not request.user.is_cixci_admin and (
            request.method not in ('GET', 'HEAD', 'OPTIONS')
            or not request.user.company
            or request.user.company.company_type != 'vendor'
        ):
            raise PermissionDenied(
                'Only System Admins may configure Vendor commerce profiles.')

    def get_queryset(self):
        qs = VendorCommerceProfile.objects.select_related(
            'connection', 'vendor_company', 'updated_by'
        ).order_by('-updated_at')
        if not self.request.user.is_cixci_admin:
            qs = qs.filter(vendor_company=self.request.user.company)
        vendor = self.request.query_params.get('vendor_company')
        if vendor:
            qs = qs.filter(vendor_company_id=vendor)
        return qs

    @transaction.atomic
    def perform_create(self, serializer):
        profile = serializer.save()
        audit('commerce_profile_created', profile.connection,
              self.request.user, profile_id=str(profile.pk),
              adapter=profile.adapter, mode=profile.mode)

    @transaction.atomic
    def perform_update(self, serializer):
        before = {
            'adapter': serializer.instance.adapter,
            'mode': serializer.instance.mode,
            'order_enabled': serializer.instance.order_enabled,
            'webhook_enabled': serializer.instance.webhook_enabled,
            'polling_enabled': serializer.instance.polling_enabled,
            'finance_sync_enabled': serializer.instance.finance_sync_enabled,
        }
        profile = serializer.save()
        after = {
            'adapter': profile.adapter,
            'mode': profile.mode,
            'order_enabled': profile.order_enabled,
            'webhook_enabled': profile.webhook_enabled,
            'polling_enabled': profile.polling_enabled,
            'finance_sync_enabled': profile.finance_sync_enabled,
        }
        changed = [k for k in before if before[k] != after[k]]
        audit('commerce_profile_updated', profile.connection,
              self.request.user, profile_id=str(profile.pk),
              changed_fields=changed)

    @action(detail=False, methods=['get'])
    def template(self, request):
        if not request.user.is_cixci_admin:
            raise PermissionDenied('Only System Admins may configure commerce profiles.')
        adapter = request.query_params.get('adapter', 'generic_json')
        if adapter not in ('generic_json', 'balaji'):
            raise serializers.ValidationError(
                {'adapter': 'Choose generic_json or balaji.'})
        config = deepcopy(
            BALAJI_COMMERCE_CONFIG if adapter == 'balaji'
            else GENERIC_COMMERCE_CONFIG)
        return Response({
            'adapter': adapter,
            'mode': 'preview',
            'config': config,
            'supported_adapters': [
                {'key': 'generic_json', 'label': 'Generic REST/JSON'},
                {'key': 'balaji', 'label': 'Balaji Wireless'},
            ],
            'supported_modes': [
                {'key': 'preview', 'label': 'Preview (dry-run only)'},
                {'key': 'test', 'label': 'Test (sandbox orders)'},
                {'key': 'live', 'label': 'Live (production orders)'},
            ],
        })

    @action(detail=True, methods=['get'])
    def dispatches(self, request, pk=None):
        profile = self.get_object()
        qs = profile.dispatches.order_by('-created_at')
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(
            DispatchSerializer(page, many=True).data)

    @action(detail=True, methods=['get'])
    def webhooks(self, request, pk=None):
        profile = self.get_object()
        qs = profile.webhook_receipts.order_by('-received_at')
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(
            WebhookReceiptSerializer(page, many=True).data)

    @action(detail=True, methods=['get'])
    def polls(self, request, pk=None):
        profile = self.get_object()
        qs = profile.poll_runs.order_by('-created_at')
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(
            PollRunSerializer(page, many=True).data)

    @action(detail=True, methods=['get'], url_path='outbound-log')
    def outbound_log(self, request, pk=None):
        profile = self.get_object()
        qs = profile.outbound_deliveries.filter(
            vendor_company=profile.vendor_company
        ).order_by('-created_at')
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(
            OutboundDeliverySerializer(page, many=True).data)

    # Vendor-side webhook endpoint (Balaji: POST /api/v1/webhooks, scope webhooks:manage).

    def _vendor_webhook_call(self, profile, path, body):
        """One call to the vendor's webhook API with the profile connection's credentials."""
        from .catalog_config import path_value
        from .catalog_sync import _reserve_request
        from .catalog_transport import CatalogTransportError, request_json
        from .order_dispatch import profile_transport
        transport = profile_transport(profile, path)
        try:
            with transaction.atomic():
                _reserve_request(profile.connection, catalog_rows=False)
            from .vendor_activity import vendor_activity
            kind = 'webhook_test' if path.endswith('/test') else 'webhook_rotate' if 'rotate' in path or 'new-key' in path else 'webhook_register'
            with vendor_activity(kind, vendor_company_id=profile.vendor_company_id, connection_id=profile.connection_id, profile_id=profile.pk):
                _http, response = request_json(transport, method='POST', body=body, accepted_statuses=(200, 201))
        except CatalogTransportError as error:
            raise serializers.ValidationError({'detail': f'The vendor refused the request ({error.provider_code or error.code}).'})
        # Not passed through redact(): it would blank the signing secret this call exists
        # to read. Only chosen fields of the answer are kept or returned.
        if not isinstance(response, dict) or response.get('success') is False:
            raise serializers.ValidationError({'detail': 'The vendor answered without success.'})
        return response, path_value

    def _vendor_route(self, hook, key, suffix, profile):
        """The vendor's rotate/test route for the registered endpoint (Balaji style when not configured)."""
        route = hook.get(key)
        if route == '':
            raise serializers.ValidationError({'detail': 'This vendor has no API for that action.'})
        route = route or f"{hook['registration_path']}/{{id}}/{suffix}"
        return route.replace('{id}', profile.provider_webhook_id)

    def _store_vendor_secret(self, profile, response, path_value, request, event, **extra):
        hook = profile.config.get('webhook', {})
        secret = path_value(response, hook.get('registration_secret_path') or 'data.secret') or path_value(response, 'data.secret')
        if not isinstance(secret, str) or not secret or len(secret) > 500:
            raise serializers.ValidationError({'detail': 'The vendor did not return a signing secret.'})
        profile.encrypted_webhook_secret = encrypt_webhook_secret(secret.encode())
        profile.webhook_enabled = True
        profile.updated_by = request.user
        for field, value in extra.items():
            setattr(profile, field, value)
        profile.save()
        # The secret itself is never returned, logged or audited.
        audit(event, profile.connection, request.user, profile_id=str(profile.pk),
              endpoint_id=profile.provider_webhook_id, secret_prefix=secret[:10])
        return secret[:10]

    @action(detail=True, methods=['post'], url_path='register-webhook')
    def register_webhook(self, request, pk=None):
        """Register this profile's receiver URL with the vendor and keep the signing secret it returns."""
        profile = self.get_object()
        hook = profile.config.get('webhook', {})
        if not hook.get('registration_path'):
            raise serializers.ValidationError({'detail': 'This adapter has no webhook registration API; give the vendor the URL and paste its secret.'})
        if profile.provider_webhook_id:
            raise serializers.ValidationError({'detail': 'A webhook is already registered with the vendor. Rotate its secret instead.'})
        origin = str(request.data.get('origin') or '').rstrip('/')
        if not origin.startswith('https://'):
            raise serializers.ValidationError({'detail': 'The vendor only delivers to a public https address.'})
        url = f'{origin}/api/v1/integration/webhooks/{profile.receiver_id}/'
        response, path_value = self._vendor_webhook_call(profile, hook['registration_path'], {
            'url': url, 'events': hook.get('events', []), 'description': 'CIXCI order and shipment updates'})
        endpoint_id = path_value(response, hook.get('registration_id_path') or 'data.endpoint.id') or path_value(response, 'data.id')
        if not isinstance(endpoint_id, str) or not endpoint_id or len(endpoint_id) > 200:
            raise serializers.ValidationError({'detail': 'The vendor did not return the webhook endpoint id.'})
        prefix = self._store_vendor_secret(profile, response, path_value, request, 'commerce_webhook_registered',
                                           provider_webhook_id=endpoint_id)
        return Response({'endpoint_id': endpoint_id, 'url': url, 'secret_prefix': prefix,
                         'mode': path_value(response, 'data.endpoint.mode'), 'webhook_enabled': True})

    @action(detail=True, methods=['post'], url_path='rotate-webhook-secret')
    def rotate_webhook_secret(self, request, pk=None):
        """Ask the vendor for a new signing secret; the old one stops working at once."""
        profile = self.get_object()
        hook = profile.config.get('webhook', {})
        if not profile.provider_webhook_id or not hook.get('registration_path'):
            raise serializers.ValidationError({'detail': 'Register the webhook with the vendor first.'})
        response, path_value = self._vendor_webhook_call(profile, self._vendor_route(hook, 'rotate_secret_route', 'rotate-secret', profile), {})
        prefix = self._store_vendor_secret(profile, response, path_value, request, 'commerce_webhook_secret_rotated')
        return Response({'endpoint_id': profile.provider_webhook_id, 'secret_prefix': prefix})

    @action(detail=True, methods=['post'], url_path='test-webhook')
    def test_webhook(self, request, pk=None):
        """Ask the vendor to send one test event to the registered URL."""
        profile = self.get_object()
        hook = profile.config.get('webhook', {})
        if not profile.provider_webhook_id or not hook.get('registration_path'):
            raise serializers.ValidationError({'detail': 'Register the webhook with the vendor first.'})
        event_type = str(request.data.get('type') or 'shipment.created')
        if event_type not in hook.get('events', []):
            raise serializers.ValidationError({'type': 'Choose one of the registered events.'})
        response, path_value = self._vendor_webhook_call(profile, self._vendor_route(hook, 'test_event_route', 'test', profile), {'type': event_type})
        audit('commerce_webhook_test_requested', profile.connection, request.user, profile_id=str(profile.pk), event_type=event_type)
        return Response({'delivered': path_value(response, 'data.delivered'), 'status_code': path_value(response, 'data.status_code'),
                         'error': path_value(response, 'data.error'), 'event_id': path_value(response, 'data.event_id')})

    @action(detail=True, methods=['post'], url_path='generate-outbound-secret')
    def generate_outbound_secret(self, request, pk=None):
        profile = self.get_object()
        if profile.encrypted_outbound_secret:
            raise serializers.ValidationError(
                {'detail': 'An outbound signing secret already exists. Use rotate to replace it.'})
        raw_secret = 'whsec_' + secrets.token_hex(32)
        profile.encrypted_outbound_secret = encrypt_webhook_secret(raw_secret.encode())
        profile.updated_by = request.user
        profile.save(update_fields=['encrypted_outbound_secret', 'updated_by', 'updated_at'])
        audit('outbound_secret_generated', profile.connection, request.user,
              profile_id=str(profile.pk))
        return Response({'secret': raw_secret})

    @action(detail=True, methods=['post'], url_path='rotate-outbound-secret')
    def rotate_outbound_secret(self, request, pk=None):
        profile = self.get_object()
        if not profile.encrypted_outbound_secret:
            raise serializers.ValidationError(
                {'detail': 'No outbound secret to rotate. Generate one first.'})
        raw_secret = 'whsec_' + secrets.token_hex(32)
        profile.encrypted_outbound_secret = encrypt_webhook_secret(raw_secret.encode())
        profile.updated_by = request.user
        profile.save(update_fields=['encrypted_outbound_secret', 'updated_by', 'updated_at'])
        audit('outbound_secret_rotated', profile.connection, request.user,
              profile_id=str(profile.pk))
        return Response({'secret': raw_secret})

    @action(detail=True, methods=['post'])
    def poll_now(self, request, pk=None):
        profile = self.get_object()
        if not profile.polling_enabled:
            raise serializers.ValidationError(
                {'polling_enabled': 'Enable polling before requesting a poll.'})
        from .shipment_poll import request_shipment_poll
        run = request_shipment_poll(profile.pk, actor=request.user)
        return Response(PollRunSerializer(run).data, status=202)

    @action(detail=True, methods=['get'], url_path='finance-records')
    def finance_records(self, request, pk=None):
        profile = self.get_object()
        qs = profile.finance_records.filter(
            vendor_company=profile.vendor_company,
        ).order_by('-created_at')
        record_type = request.query_params.get('type')
        if record_type in ('invoice', 'credit_memo', 'payment'):
            qs = qs.filter(record_type=record_type)
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(
            FinanceRecordSerializer(page, many=True).data)

    @action(detail=True, methods=['get'], url_path='finance-record-history')
    def finance_record_history(self, request, pk=None):
        """Every payload received for one record (kind + external_id), newest first."""
        profile = self.get_object()
        kind = request.query_params.get('kind')
        external_id = request.query_params.get('external_id')
        if kind not in ('invoice', 'credit_memo', 'payment', 'return') or not external_id:
            raise serializers.ValidationError({'detail': 'Give kind (invoice, credit_memo, payment or return) and external_id.'})
        qs = profile.finance_versions.filter(vendor_company=profile.vendor_company, record_kind=kind,
                                             external_id=external_id).order_by('-received_at')
        # One record has few versions; the newest 200 are returned as a plain list.
        return Response(FinanceRecordVersionSerializer(qs[:200], many=True).data)

    @action(detail=True, methods=['get'], url_path='return-records')
    def return_records(self, request, pk=None):
        profile = self.get_object()
        qs = profile.return_records.filter(
            vendor_company=profile.vendor_company,
        ).order_by('-created_at')
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(
            ReturnRecordSerializer(page, many=True).data)

    @action(detail=True, methods=['post'], url_path='cancel-order')
    def cancel_order(self, request, pk=None):
        profile = self.get_object()
        dispatch_id = request.data.get('dispatch_id')
        if not dispatch_id:
            raise serializers.ValidationError(
                {'dispatch_id': 'Provide the dispatch ID to cancel.'})
        dispatch = SupplierOrderDispatch.objects.filter(
            pk=dispatch_id, profile=profile,
            vendor_company=profile.vendor_company,
        ).first()
        if not dispatch:
            raise serializers.ValidationError(
                {'dispatch_id': 'Dispatch not found for this profile.'})
        from .order_dispatch import cancel_supplier_order
        result = cancel_supplier_order(dispatch.pk, actor=request.user)
        return Response(DispatchSerializer(result).data)

    @action(detail=True, methods=['post'], url_path='sync-finance')
    def sync_finance(self, request, pk=None):
        profile = self.get_object()
        if profile.adapter != 'balaji':
            raise serializers.ValidationError(
                {'adapter': 'Finance sync is only available for the Balaji adapter.'})
        kind = request.data.get('kind', 'invoice')
        if kind not in ('invoice', 'credit_memo', 'payment', 'return'):
            raise serializers.ValidationError(
                {'kind': 'Choose invoice, credit_memo, payment, or return.'})
        from .finance_sync import request_finance_sync
        run = request_finance_sync(profile.pk, kind=kind, actor=request.user)
        if not run:
            raise serializers.ValidationError(
                {'detail': 'Finance sync could not be started.'})
        return Response(PollRunSerializer(run).data, status=202)
