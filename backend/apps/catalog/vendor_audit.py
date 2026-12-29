"""Admin audit queries and mutations; canonical commands own compatibility rules."""
import json
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils import timezone as tz

from django.db import transaction
from django.db.models import Case, CharField, Exists, OuterRef, Q, Value, When
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from apps.audit.models import AuditRecord
from apps.devices.models import Device
from apps.integration.catalog_config import path_value
from apps.integration.catalog_secrets import redact
from apps.integration.models import VendorCatalogItem
from apps.tenant.models import Company
from .models import Product, ProductCompatibilityAssertion

NEW_PRODUCT_DAYS = 7

AUDIT_ORDERINGS = {'updated_at', '-updated_at', 'name', '-name', 'sku', '-sku', 'product_category', '-product_category', 'created_at', '-created_at'}

class AuditQuerySerializer(serializers.Serializer):
    vendor = serializers.UUIDField()
    brand = serializers.UUIDField(required=False)
    product_category = serializers.CharField(required=False, allow_blank=True, max_length=200)
    search = serializers.CharField(required=False, allow_blank=True, max_length=300)
    audit_status = serializers.ChoiceField(choices=['review','no_devices','no_image','ok','new','draft'], required=False)
    ordering = serializers.CharField(required=False, max_length=50)
    # One product of the vendor, whatever the filters: the open product stays open after a save
    # moves it to another page or out of the current filter.
    product = serializers.UUIDField(required=False)


class DeviceMappingSerializer(serializers.Serializer):
    device_ids = serializers.ListField(child=serializers.UUIDField(), max_length=500)
    update_type = serializers.ChoiceField(choices=['replace','add','remove'], default='replace')
    exclusion_reason = serializers.CharField(required=False, max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class BulkDeviceMappingSerializer(DeviceMappingSerializer):
    product_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=50)
    update_type = serializers.ChoiceField(choices=['replace','add'], default='add')


class BulkReviewSerializer(serializers.Serializer):
    product_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=200)


class BulkCompatibilitySerializer(serializers.Serializer):
    """Declared compatibility answers an admin sets on many products at once.

    Vendor feeds such as Balaji carry no structured charging, wireless or
    Bluetooth attributes, so these are declared by a person, never inferred
    from product names.
    """
    product_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=200)
    values = serializers.DictField(child=serializers.CharField(allow_blank=False, max_length=200), allow_empty=False)

    def validate_values(self, value):
        from .compatibility_contract import COMPATIBILITY_FIELDS
        unknown = sorted(set(value) - set(COMPATIBILITY_FIELDS))
        if unknown:
            raise serializers.ValidationError('Unknown compatibility fields: ' + ', '.join(unknown))
        return value


class BulkActivateSerializer(serializers.Serializer):
    product_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=200)


class SetNameSerializer(serializers.Serializer):
    name = serializers.CharField(required=False, max_length=300, trim_whitespace=True)
    use_vendor_name = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if not attrs['use_vendor_name'] and not attrs.get('name'):
            raise serializers.ValidationError({'name': 'Enter the product name.'})
        return attrs


class SetColorsSerializer(serializers.Serializer):
    system_colors = serializers.ListField(child=serializers.CharField(max_length=100), min_length=1, max_length=10)
    apply_to_vendor_color = serializers.BooleanField(default=True)

    def validate_system_colors(self, value):
        from .models import DynamicDropdownConfig
        approved = {row.casefold(): row for row in DynamicDropdownConfig.objects.filter(
            field_name='system_color', status='active').values_list('value', flat=True)}
        result, unknown = [], []
        for color in value:
            match = approved.get(color.strip().casefold())
            if match is None:
                unknown.append(color)
            elif match not in result:
                result.append(match)
        if unknown:
            raise serializers.ValidationError('Not an active system color: ' + ', '.join(unknown))
        return result


def is_uuid(value):
    import uuid
    try:
        uuid.UUID(str(value))
        return True
    except (TypeError, ValueError):
        return False


def validated(serializer_class, data):
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def audit_products(params):
    query = validated(AuditQuerySerializer, params)
    vendor = Company.objects.filter(pk=query['vendor'], company_type='vendor').first()
    if vendor is None:
        raise NotFound('Vendor not found.')
    qs = Product.objects.filter(vendor_company_reference=vendor.pk)
    if query.get('product'):
        # A single product ignores the list filters.
        qs = qs.filter(pk=query['product'])
        query = {key: value for key, value in query.items() if key in ('vendor', 'product', 'ordering')}
    if query.get('brand'):
        qs = qs.filter(brand_reference_id=query['brand'])
    if query.get('product_category'):
        qs = qs.filter(product_category=query['product_category'])
    if query.get('search'):
        text = query['search'].strip()
        qs = qs.filter(Q(name__icontains=text) | Q(sku__icontains=text) | Q(upc__icontains=text))
    reviewed = VendorCatalogItem.objects.filter(product_id=OuterRef('pk'),
        connection__vendor_company_id=vendor.pk, review_required=True)
    matches = ProductCompatibilityAssertion.objects.filter(product_id=OuterRef('pk'),
        is_compatible=True, is_excluded=False, device_reference__in=Device.objects.values('pk'))
    from apps.media.models import MediaAsset
    # An image counts only when buyers can be shown it: stored, ready, approved and in a buyer image format.
    # Anything else reads as "no image", so the No Image filter lists every product buyers cannot see for
    # its image (TASK-074; a Ready WebP read as fine here while buyers could not see it, 2026-12-29).
    from apps.media.readiness import BUYER_IMAGE_MIMES
    shown_image = MediaAsset.objects.filter(pk=OuterRef('primary_image_reference'), status='ready',
                                            review_status='approved', mime_type__in=BUYER_IMAGE_MIMES)
    qs = qs.annotate(_audit_review=Exists(reviewed), _audit_has_device=Exists(matches),
                     _audit_has_image=Exists(shown_image)).annotate(
        _audit_status=Case(
            When(_audit_review=True, then=Value('review')),
            When(compatibility_mode='direct_device', _audit_has_device=False, then=Value('no_devices')),
            When(_audit_has_image=False, then=Value('no_image')),
            default=Value('ok'), output_field=CharField()))
    if query.get('audit_status'):
        if query['audit_status'] == 'new':
            qs = qs.filter(created_at__gte=tz.now() - timedelta(days=NEW_PRODUCT_DAYS))
        elif query['audit_status'] == 'draft':
            qs = qs.filter(status='draft')
        elif query['audit_status'] == 'no_image':
            # Every product without an image, whatever its row status, so a Draft
            # held for its image is listed under both filters (BR-MED-002).
            qs = qs.filter(_audit_has_image=False)
        elif query['audit_status'] == 'no_devices':
            # Same for devices: a product under review is still listed when it has no device (TASK-074).
            qs = qs.filter(compatibility_mode='direct_device', _audit_has_device=False)
        else:
            qs = qs.filter(_audit_status=query['audit_status'])
    ordering = query.get('ordering', '-updated_at')
    if ordering not in AUDIT_ORDERINGS:
        ordering = '-updated_at'
    return vendor, qs.order_by(ordering, 'id')


def source_context(products):
    from apps.integration.catalog_import import mapped_values
    ids = [product.pk for product in products]
    owners = {product.pk:product.vendor_company_reference for product in products}
    result = {}
    for source in VendorCatalogItem.objects.filter(product_id__in=ids).select_related('connection'):
        if source.connection.vendor_company_id != owners[source.product_id]:
            continue
        payload = redact(source.payload)
        fields, _ = mapped_values(payload, source.connection.config)
        result[source.product_id] = {'payload':payload, 'review_required':source.review_required,
            'review_errors':redact(source.review_errors), 'mapped_fields':fields,
            'compatibility_config':source.connection.config.get('compatibility',{})}
    return result


DERIVED_BASES = {'feature_evidence', 'universal_device_type', 'review_required'}


def explicit_selections(products):
    """(product, device) pairs that were selected model by model.

    Feature and Universal matches are results of rules, not selections; an
    editor must not send them back as explicit choices.
    """
    result = set()
    rows = ProductCompatibilityAssertion.objects.filter(product_id__in=[product.pk for product in products],
        is_compatible=True, is_excluded=False).values_list('product_id', 'device_reference', 'match_evidence', 'compatibility_basis')
    for product_id, device, evidence, basis in rows.iterator():
        explicit = evidence.get('explicit') if isinstance(evidence, dict) else None
        if (explicit.get('active') if isinstance(explicit, dict) else not evidence and basis not in DERIVED_BASES):
            result.add((product_id, str(device)))
    return result


def declared_devices(source):
    raw = source.get('mapped_fields',{}).get('compatibility_declaration',
        source.get('payload',{}).get('compatible_devices',[]))
    if isinstance(raw, str):
        return [{'name':part.strip()} for part in raw.replace(',',';').split(';') if part.strip()]
    if not isinstance(raw, list):
        return []
    config = source.get('compatibility_config',{})
    return [{'name':path_value(item,config.get('name_path','name'),''),
        'id':path_value(item,config.get('id_path','id')),
        'slug':path_value(item,config.get('slug_path','slug'))} if isinstance(item,dict)
        else {'name':item} for item in raw if isinstance(item,(dict,str))]


def record_action(product, actor, action, **details):
    return AuditRecord.objects.create(event_code='catalog.vendor_audit.'+action,
        event_description=json.dumps(redact(details),default=str), status='success',
        actor_reference=actor.pk, company_scope_reference=product.vendor_company_reference,
        source_module='catalog', source_record_type='Product', source_record_id=product.pk)


@transaction.atomic
def map_product_devices(product, actor, data):
    from .compatibility_commands import update_explicit_selections
    product = Product.objects.select_for_update().get(pk=product.pk)
    before = list(product.compatibility_assertions.filter(is_compatible=True,is_excluded=False).values_list('device_reference',flat=True))
    items = [str(identifier) for identifier in dict.fromkeys(data['device_ids'])]
    if data['update_type'] == 'remove':
        items = [{'device_id':identifier,'exclusion_reason':data.get('exclusion_reason'),
            'notes':data.get('notes','')} for identifier in items]
    update_explicit_selections(product, items, actor, update_type=data['update_type'],
        vendor_import=False, change_source='Vendor Audit')
    assertions = list(product.compatibility_assertions.all())
    after = [row.device_reference for row in assertions if row.is_compatible and not row.is_excluded]
    pending = [row.device_reference for row in assertions if row.device_reference in data['device_ids']
        and row.match_status == 'Pending' and not row.is_excluded and not row.is_locked]
    protected = [row.device_reference for row in assertions if row.device_reference in data['device_ids']
        and row.device_reference not in after and (row.is_excluded or row.is_locked)]
    if data['update_type']=='remove':
        pending, protected = [], []
    unapplied = [str(value) for value in data['device_ids'] if value not in after] if data['update_type']!='remove' else []
    if data['update_type']!='remove' and any(value not in after+pending+protected for value in data['device_ids']):
        raise ValidationError({'device_ids':'A selected model is not eligible under the current category or device lifecycle. Review its Device Catalog setup.'})
    record_action(product,actor,'devices_mapped',update_type=data['update_type'],before=before,after=after,
        requested_device_ids=data['device_ids'])
    return {'status':'ok','device_count':len(after),'requested_count':len(data['device_ids']),
        'unapplied_device_ids':unapplied,'pending_device_ids':[str(value) for value in pending],
        'protected_device_ids':[str(value) for value in protected]}


def refresh_answer_issues(category):
    """Re-check required-answer review issues after a category rule change, as the next sync would.

    A field that is no longer required stops holding its products; a newly required, unanswered field
    is flagged. Product status is not changed here (same as the importer for existing products).
    """
    from .compatibility_values import COMPATIBILITY_FIELDS, missing_required_answers
    from .models import DynamicDropdownConfig
    config = DynamicDropdownConfig.objects.filter(field_name='product_category', value=category).first()
    code = 'COMPATIBILITY_ANSWER_REQUIRED'
    changed = 0
    sources = VendorCatalogItem.objects.select_related('product').select_for_update(of=('self',)).filter(product__product_category=category)
    for source in sources.order_by('pk').iterator():
        product = source.product
        missing = []
        if config and config.status == 'active':
            values = {field: getattr(product, field, '') for field in COMPATIBILITY_FIELDS}
            missing = missing_required_answers(values, config.compatibility_rules, config.accessory_fields)
        current = list(source.review_errors or [])
        old = {issue.get('field'): issue for issue in current if isinstance(issue, dict) and issue.get('code') == code}
        issues = [issue for issue in current if not (isinstance(issue, dict) and issue.get('code') == code)]
        issues += [old.get(field) or {'code': code, 'field': field,
            'message': f"Category {category} requires {field.replace('_', ' ')}; the vendor feed does not supply it."} for field in missing]
        if issues != current:
            source.review_errors, source.review_required = issues, bool(issues)
            source.save(update_fields=['review_errors', 'review_required'])
            changed += 1
    return changed


def clear_answered_issues(product):
    """A declared answer removes its COMPATIBILITY_ANSWER_REQUIRED hold from the vendor source."""
    cleared = 0
    for source in VendorCatalogItem.objects.select_for_update(of=('self',)).filter(product_id=product.pk, review_required=True):
        kept = [issue for issue in source.review_errors or [] if not (isinstance(issue, dict)
            and issue.get('code') == 'COMPATIBILITY_ANSWER_REQUIRED' and getattr(product, issue.get('field') or '', '') not in (None, ''))]
        if kept != (source.review_errors or []):
            source.review_errors, source.review_required = kept, bool(kept)
            source.save(update_fields=['review_errors', 'review_required'])
            cleared += 1
    return cleared


@transaction.atomic
def resolve_product_review(product, actor):
    # Match importer lock order (Source -> Product); do not also lock the joined
    # connection, which the synchronizer acquires before either of these rows.
    sources = list(VendorCatalogItem.objects.select_for_update(of=('self',)).filter(product_id=product.pk,
        connection__vendor_company_id=product.vendor_company_reference, review_required=True).order_by('pk'))
    Product.objects.select_for_update().get(pk=product.pk)
    from apps.integration.catalog_import import IDENTITY_FATAL, issue_key
    before = [{'source_id':source.pk,'review_errors':source.review_errors} for source in sources]
    for source in sources:
        # Remembered with the value each issue was about, so the next sync does not raise it
        # again unless the vendor changes that value (BR-INT-010).
        accepted = {issue_key(issue): issue.get('evidence') for issue in source.review_errors or []
                    if isinstance(issue, dict) and issue.get('code') not in IDENTITY_FATAL}
        source.resolved_review = {**(source.resolved_review or {}), **accepted}
        source.review_required, source.review_errors = False, []
        source.save(update_fields=['review_required','review_errors','resolved_review'])
    if sources:
        record_action(product,actor,'review_resolved',before=before,after={'review_required':False,'review_errors':[]})
    return len(sources)


def unimported_sources(vendor_id, limit=500):
    """Rows the vendor's current catalog lists that never became a Product, with the reasons."""
    from apps.integration.catalog_import import mapped_values
    rows = VendorCatalogItem.objects.filter(connection__vendor_company_id=vendor_id, connection__is_retired=False,
        product__isnull=True, is_listed=True).select_related('connection').order_by('-last_seen_at', 'external_id')
    total = rows.count()
    result = []
    for source in rows[:limit]:
        payload = redact(source.payload)
        try:
            fields, _ = mapped_values(payload, source.connection.config)
        except (KeyError, TypeError):
            fields = {}
        images = fields.get('images')
        result.append({'id': str(source.pk), 'external_id': source.external_id,
            'sku': str(fields.get('sku') or source.external_id), 'name': str(fields.get('name') or ''),
            'brand': str(fields.get('brand') or ''), 'vendor_category': str(fields.get('vendor_category') or ''),
            'image': images[0] if isinstance(images, list) and images and isinstance(images[0], str) else '',
            'review_errors': redact(source.review_errors), 'last_seen_at': source.last_seen_at})
    return total, result


class ImportCorrectionsSerializer(serializers.Serializer):
    """Admin values used instead of the feed's when a held row is imported."""
    product_category = serializers.CharField(required=False, max_length=100)
    launch_date = serializers.DateField(required=False)
    msrp = serializers.DecimalField(required=False, max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    vendor_wholesale_price_amount = serializers.DecimalField(required=False, max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    map_price = serializers.DecimalField(required=False, max_digits=12, decimal_places=2, min_value=Decimal('0.01'))

    def get_fields(self):
        # Compatibility answers (Charging Interface, Bluetooth, ...) the admin declares at import.
        from .compatibility_contract import COMPATIBILITY_FIELDS
        fields = super().get_fields()
        for name in COMPATIBILITY_FIELDS:
            fields[name] = serializers.CharField(required=False, max_length=200)
        return fields

    def validate_product_category(self, value):
        from .models import DynamicDropdownConfig
        if not DynamicDropdownConfig.objects.filter(field_name='product_category', value=value, status='active').exists():
            raise serializers.ValidationError('Choose an active CIXCI category.')
        return value

    def validate(self, attrs):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from .compatibility_contract import COMPATIBILITY_FIELDS
        from .compatibility_values import normalized_value, normalized_wireless, value_catalog
        catalog = None
        for name in COMPATIBILITY_FIELDS:
            if name in attrs:
                catalog = catalog or value_catalog()
                try:
                    attrs[name] = normalized_wireless(attrs[name], catalog) if name == 'wireless_charging_compatibility' \
                        else normalized_value(name, attrs[name], catalog)
                except DjangoValidationError as error:
                    raise serializers.ValidationError({name: error.messages}) from error
        return attrs

    def to_internal_value(self, data):
        # Blank form fields mean "use the vendor's value".
        data = {key: value for key, value in (data or {}).items() if value not in (None, '')}
        values = super().to_internal_value(data)
        return {key: value.isoformat() if hasattr(value, 'isoformat') else str(value) for key, value in values.items()}


class ImportRequestSerializer(serializers.Serializer):
    source_id = serializers.UUIDField()
    corrections = serializers.DictField(required=False, default=dict)

    def validate_corrections(self, value):
        serializer = ImportCorrectionsSerializer(data=value)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data


# Import steps in the order the importer applies its rules; codes come from catalog_import.
IMPORT_STEPS = [
    ('identity', 'Vendor identity (SKU and name)', {'REQUIRED_FIELD', 'REMOTE_ID_REQUIRED', 'CONFLICTING_DUPLICATE',
        'CONFLICTING_SKU_IDENTITY', 'OFFER_ALREADY_MANAGED', 'SKU_CHANGE_REQUIRES_REVIEW', 'REMOTE_ID_CHANGED_REQUIRES_REVIEW'}, set()),
    ('brand', 'Brand approved for this vendor', {'BRAND_RELATIONSHIP_REQUIRED', 'BRAND_CHANGE_REQUIRES_REVIEW'}, {'brand', 'brand_reference'}),
    ('category', 'Category mapped to an active CIXCI category', {'CATEGORY_MAPPING_REQUIRED', 'CATEGORY_MAPPING_CONFLICT'},
        {'product_category', 'compatibility_mode', 'compatible_device_types'}),
    ('launch_date', 'Launch date', set(), {'launch_date'}),
    ('prices', 'Prices (MSRP, wholesale lower than MSRP, MAP)', {'MSRP_REQUIRED'},
        {'msrp', 'vendor_wholesale_price_amount', 'map_price', 'sale_price'}),
    ('compatibility', 'Compatibility answers and devices', {'COMPATIBILITY_ANSWER_REQUIRED', 'COMPATIBILITY_REVIEW_REQUIRED',
        'MISSING_DEVICE_REVIEW', 'WATCH_SIZE_MAPPING_REQUIRED'}, set()),
    ('images', 'Images', {'MEDIA_REVIEW_REQUIRED', 'NO_VENDOR_IMAGE'}, set()),
]
BLOCKING_CODES = {'REQUIRED_FIELD', 'REMOTE_ID_REQUIRED', 'CONFLICTING_DUPLICATE', 'CONFLICTING_SKU_IDENTITY', 'OFFER_ALREADY_MANAGED',
    'SKU_CHANGE_REQUIRES_REVIEW', 'BRAND_CHANGE_REQUIRES_REVIEW', 'CATEGORY_MAPPING_CONFLICT', 'PRODUCT_VALIDATION_REQUIRED'}
INFO_CODES = {'MEDIA_REVIEW_REQUIRED', 'SENSITIVE_DATA_REMOVED', 'SEO_PRODUCT_FACT_CONFLICT', 'MISSING_DEVICE_REVIEW', 'ADMIN_CORRECTION_APPLIED',
    'WATCH_SIZE_MAPPING_REQUIRED'}
STEP_HELP = {
    'identity': 'Only the vendor can fix its SKU or identity; ask them to correct the feed.',
    'brand': 'Approve the brand for this vendor in its integration settings, then check again.',
    'category': 'Choose the CIXCI category for this product, or map the vendor category in Category Governance.',
    'launch_date': 'Enter the launch date the vendor feed is missing.',
    'prices': 'Enter correct prices. Vendor wholesale must be lower than MSRP.',
    'compatibility': 'Answer them now to import the product as Active, or import it as a Draft and answer later.',
    'images': 'Images are downloaded after the product is created. A product without an image is saved as a Draft; an admin can activate it.',
}


def _import_steps(errors, created):
    """Each importer rule with its outcome: ok, info, draft (imports but waits) or blocked."""
    remaining = [issue for issue in errors if isinstance(issue, dict)]
    steps = []
    for key, label, codes, fields in IMPORT_STEPS:
        mine = [issue for issue in remaining if issue.get('code') in codes
                or (issue.get('code') == 'PRODUCT_VALIDATION_REQUIRED' and issue.get('field') in fields)]
        remaining = [issue for issue in remaining if issue not in mine]
        steps.append((key, label, mine))
    other = [issue for issue in remaining if issue.get('code') not in INFO_CODES]
    steps.append(('other', 'Other product checks', other))
    result = []
    for key, label, issues in steps:
        severities = {'blocked' if issue.get('code') in BLOCKING_CODES and not created else
                      'info' if issue.get('code') in INFO_CODES else 'draft' for issue in issues}
        status = next((level for level in ('blocked', 'draft', 'info') if level in severities), 'ok')
        result.append({'key': key, 'label': label, 'status': status, 'issues': redact(issues),
                       'help': STEP_HELP.get(key, '') if status != 'ok' else ''})
    return result


def import_check(source, actor, corrections=None):
    """Dry run of the real importer on the saved row (optionally with corrections); nothing is kept."""
    from apps.integration.catalog_import import ingest_rows, mapped_values
    from apps.integration.models import VendorCatalogSyncRun
    from .models import DynamicDropdownConfig
    from .services import defer_buyer_projection_refresh
    with transaction.atomic(), defer_buyer_projection_refresh():
        run = VendorCatalogSyncRun.objects.create(connection=source.connection, requested_by=actor, status='completed',
            trigger='import_check', config_version=source.connection.config_version, started_at=tz.now(), completed_at=tz.now())
        ingest_rows(source.connection, run, [source.payload], actor,
                    corrections={source.external_id: corrections} if corrections else None, notify=False)
        after = VendorCatalogItem.objects.select_related('product').get(pk=source.pk)
        created = after.product_id is not None
        product_status = after.product.status if created else None
        errors = list(after.review_errors or [])
        transaction.set_rollback(True)
    try:
        fields, _ = mapped_values(redact(source.payload), source.connection.config)
    except (KeyError, TypeError):
        fields = {}
    images = fields.get('images')
    vendor = {key: (str(fields[key]) if fields.get(key) is not None else None) for key in
              ('sku', 'name', 'brand', 'vendor_category', 'msrp', 'vendor_wholesale_price_amount', 'map_price', 'launch_date', 'inventory_level', 'color')}
    for key in ('msrp', 'vendor_wholesale_price_amount', 'map_price'):
        try:
            vendor[key] = f"{Decimal(vendor[key]):.2f}" if vendor[key] is not None else None
        except (ArithmeticError, ValueError):
            pass
    vendor['image_count'] = len(images) if isinstance(images, list) else 0
    vendor['image'] = images[0] if isinstance(images, list) and images and isinstance(images[0], str) else ''
    return {'source_id': str(source.pk), 'would_create': created, 'status_after_import': product_status,
            'steps': _import_steps(errors, created), 'vendor_values': vendor,
            'categories': list(DynamicDropdownConfig.objects.filter(field_name='product_category', status='active')
                               .order_by('value').values_list('value', flat=True))}


@transaction.atomic
def import_source(source, actor, corrections=None):
    """Import one held row with the normal rules; admin corrections are kept for later syncs."""
    from apps.integration.catalog_import import CORRECTABLE_FIELDS
    corrections = corrections or {}
    result = sync_single_product(source.connection, source.payload, actor, corrections={source.external_id: corrections} if corrections else None,
                                 trigger='audit_import')
    source.refresh_from_db(fields=['product', 'review_errors', 'review_required'])
    product = source.product
    if product is not None and corrections:
        updates = {'field_overrides': {**(product.field_overrides or {}),
                                       **{key: value for key, value in corrections.items() if key in CORRECTABLE_FIELDS}}}
        if corrections.get('product_category'):
            updates.update(product_category_override=corrections['product_category'], product_category_override_by=actor.pk,
                           product_category_override_at=tz.now())
        Product.objects.filter(pk=product.pk).update(**updates)
        product.refresh_from_db()
    if product is not None:
        record_action(product, actor, 'imported_from_audit', corrections=corrections, source_id=str(source.pk),
                      review_errors=source.review_errors)
    return {**result, 'product_id': str(product.pk) if product else None, 'status': product.status if product else None,
            'review_errors': redact(source.review_errors)}


def clear_field_overrides(product, actor):
    """Go back to the vendor feed's values; the next sync applies them."""
    before = dict(product.field_overrides or {})
    Product.objects.filter(pk=product.pk).update(field_overrides={})
    record_action(product, actor, 'overrides_cleared', before=before, after={})
    return before


def vendor_name_for(product):
    """The feed's name for a product, spelled and cleaned the way the importer does."""
    from apps.devices.models import Device
    from apps.integration.catalog_import import mapped_values
    from .normalization import canonical_device_spelling, normalize_name, plus_spelling_patterns
    source = VendorCatalogItem.objects.filter(product_id=product.pk,
        connection__vendor_company_id=product.vendor_company_reference).select_related('connection').first()
    if source is None:
        return None
    try:
        fields, _ = mapped_values(source.payload, source.connection.config)
    except (KeyError, TypeError):
        return None
    name = fields.get('name')
    if not isinstance(name, str) or not name.strip():
        return None
    patterns = plus_spelling_patterns(Device.objects.filter(name__contains='+').values_list('name', flat=True))
    return normalize_name(canonical_device_spelling(name, patterns), product.brand or '')[0] or None


@transaction.atomic
def set_product_name(product, actor, data):
    """Save an admin-corrected name that later syncs keep, or go back to the feed's name.

    The model save runs the same normalization and validation as any edit; it is
    not a status change, so the activation media gate does not apply.
    """
    product = Product.objects.select_for_update().get(pk=product.pk)
    before = {'name': product.name, 'name_override': product.name_override}
    name = vendor_name_for(product) if data['use_vendor_name'] else data['name']
    if name and name != product.name:
        product.name = name
        product.save(actor_id=actor.pk)
    override = None if data['use_vendor_name'] else product.name
    Product.objects.filter(pk=product.pk).update(name_override=override,
        name_override_by=None if override is None else actor.pk, name_override_at=None if override is None else tz.now())
    product.refresh_from_db()
    record_action(product, actor, 'name_set', before=before, after={'name': product.name, 'name_override': product.name_override})
    return product


class SetWatchSizesSerializer(serializers.Serializer):
    sizes = serializers.ListField(child=serializers.CharField(max_length=20), min_length=1, max_length=12)
    apply_to_size_text = serializers.BooleanField(default=True)

    def validate_sizes(self, value):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from .compatibility_values import normalized_watch_sizes
        try:
            return [size for size in normalized_watch_sizes(value).split('+') if size]
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error


@transaction.atomic
def set_product_watch_sizes(product, actor, data):
    """Case sizes a band fits; optionally the mapping of its name's size text for every product and later syncs."""
    from .mapping_api import apply_size_mapping_to_products
    from .models import VendorSizeMapping
    from .normalization import watch_size_text
    product = Product.objects.select_for_update().get(pk=product.pk)
    before = product.compatible_watch_case_size
    product.compatible_watch_case_size = '+'.join(data['sizes'])
    product.save(actor_id=actor.pk)
    text, suggested = watch_size_text(product.name)
    updated = 0
    if data['apply_to_size_text'] and text:
        mapping = VendorSizeMapping.objects.select_for_update().filter(
            vendor_company_reference=product.vendor_company_reference, size_text__iexact=text).first() or VendorSizeMapping(
            vendor_company_reference=product.vendor_company_reference, size_text=text, suggested_sizes=suggested)
        mapping.sizes, mapping.status, mapping.approved_by = data['sizes'], 'active', actor.pk
        mapping.save()
        updated, _ = apply_size_mapping_to_products(mapping, actor.pk)
    record_action(product, actor, 'watch_sizes_set', before=before, after=product.compatible_watch_case_size,
                  size_text=text, mapping_applied=bool(data['apply_to_size_text'] and text), products_updated=updated)
    return {'status': 'ok', 'sizes': data['sizes'], 'size_text': text, 'products_updated': updated}


@transaction.atomic
def set_product_colors(product, actor, data):
    """System colors for one product; optionally the vendor color mapping that later syncs use."""
    from .mapping_api import apply_color_mapping_to_products
    from .models import VendorColorMapping
    colors = data['system_colors']
    product = Product.objects.select_for_update().get(pk=product.pk)
    before = {'system_color': product.system_color, 'system_colors': product.system_colors}
    product.system_color, product.system_colors = colors[0], colors
    product.save(actor_id=actor.pk)
    mapped = 0
    vendor_color = (product.color or '').strip()
    if data['apply_to_vendor_color'] and vendor_color:
        mapping = VendorColorMapping.objects.select_for_update().filter(
            vendor_company_reference=product.vendor_company_reference, vendor_color__iexact=vendor_color).first()
        if mapping is None:
            mapping = VendorColorMapping(vendor_company_reference=product.vendor_company_reference,
                vendor_color=vendor_color, created_by=actor.pk)
        mapping.system_color, mapping.system_colors, mapping.status = colors[0], colors, 'active'
        mapping.save()
        mapped = apply_color_mapping_to_products(mapping)
    record_action(product, actor, 'colors_set', before=before, after={'system_colors': colors},
        vendor_color=vendor_color, mapping_applied=bool(data['apply_to_vendor_color'] and vendor_color), products_updated=mapped)
    return {'status': 'ok', 'system_colors': colors, 'products_updated': mapped}


def live_api_search(connection, query, actor):
    from apps.integration.catalog_config import validate_config, path_value
    from apps.integration.catalog_transport import fetch_json
    from apps.integration.catalog_import import mapped_values
    from apps.integration.catalog_secrets import redact, decrypt_credentials
    from apps.integration.catalog_sync import catalog_request_params, _reserve_request

    config = validate_config(connection.config)
    if 'search_param' not in config:
        from apps.integration.catalog_config import BALAJI_CONFIG
        from urllib.parse import urlsplit
        if urlsplit(connection.endpoint_url).hostname == 'shop.balajibrands.com':
            config['search_param'] = BALAJI_CONFIG.get('search_param', 'sku')
    search_param = config.get('search_param', 'search')
    params = catalog_request_params(config, limit=min(25, config['page_size']))
    params[search_param] = query
    _reserve_request(connection)
    from apps.integration.vendor_activity import vendor_activity
    with vendor_activity('catalog_lookup', vendor_company_id=connection.vendor_company_id, connection_id=connection.pk, bodies=False):
        payload = fetch_json(connection, params)
    if config.get('success_path') and path_value(payload, config['success_path']) is not True:
        return {'results': [], 'error': 'Provider reported failure'}
    items = path_value(payload, config['items_path'])
    if not isinstance(items, list):
        return {'results': [], 'error': 'Invalid response shape'}

    credential = decrypt_credentials(connection) if connection.encrypted_credentials else {}
    secrets = [str(v) for v in credential.values() if v]
    results = []
    existing_skus = set(Product.objects.filter(
        vendor_company_reference=connection.vendor_company_id
    ).values_list('sku', flat=True))
    # A saved source row without a Product is not "in the system".
    existing_sources = set(VendorCatalogItem.objects.filter(
        connection=connection, product__isnull=False
    ).values_list('external_id', flat=True))
    held_sources = {row.external_id: row.review_errors for row in VendorCatalogItem.objects.filter(
        connection=connection, product__isnull=True).only('external_id', 'review_errors')}

    for item in items[:25]:
        safe = redact(item, secrets)
        fields, _ = mapped_values(safe, config)
        sku = str(fields.get('sku', ''))
        ext_id = str(fields.get('external_id', ''))
        in_system = sku in existing_skus or ext_id in existing_sources
        results.append({
            'sku': sku,
            'external_id': ext_id,
            'name': str(fields.get('name', '')),
            'brand': str(fields.get('brand', '')),
            'category': str(fields.get('vendor_category', '')),
            'in_system': in_system,
            'not_imported_reasons': [] if in_system else redact(held_sources.get(ext_id, [])),
            'payload': safe,
        })
    return {'results': results, 'query': query, 'total_returned': len(items)}


def sync_single_product(connection, payload, actor, corrections=None, trigger='live_search'):
    from apps.integration.catalog_import import ingest_rows
    from apps.integration.models import VendorCatalogSyncRun

    # A one-row import is not a paged sync: it is recorded as completed from the
    # start, so it never collides with a queued/running sync of the connection.
    now = tz.now()
    run = VendorCatalogSyncRun.objects.create(
        connection=connection, requested_by=actor, status='completed', started_at=now,
        trigger=trigger, config_version=connection.config_version)
    from apps.catalog.services import defer_buyer_projection_refresh
    with transaction.atomic(), defer_buyer_projection_refresh():
        counts, deferred = ingest_rows(connection, run, [payload], actor, corrections=corrections)
    run.rows_seen = 1
    for name, value in counts.items():
        setattr(run, name, value)
    run.completed_at = tz.now()
    run.save()
    if deferred:
        from apps.integration.catalog_sync import _process_deferred_images
        _process_deferred_images(deferred)
    return {'status': 'ok', 'created': counts.get('created_count', 0),
            'updated': counts.get('updated_count', 0),
            'review': counts.get('review_count', 0)}
