"""CIXCI admin rule, 2026-12-22 (client video: ZIZO Wired Lightning Headphones, HF-LTN-WH, listed for 179 devices
including Type-C phones): a Universal product that states its connector or features in a feature category fits
only the devices matching them; one that states none keeps its whole Universal type scope."""
from datetime import date
from decimal import Decimal
import importlib

import pytest
from django.apps import apps as django_apps
from django.db import connection

from apps.audit.models import AuditRecord
from apps.catalog.models import DynamicDropdownConfig, Product
from apps.devices.models import Device, DeviceType, Manufacturer

pytestmark = pytest.mark.django_db


@pytest.fixture
def phones():
    kind, _ = DeviceType.objects.update_or_create(code='phone', defaults={'name': 'Phone', 'status': 'active', 'is_active': True})
    maker = Manufacturer.objects.create(name='Connector Maker')
    DynamicDropdownConfig.objects.update_or_create(field_name='product_category', value='Headphones', defaults=dict(status='active',
        compatibility_mode='feature_based', match_logic='OR', eligible_device_types=[str(kind.pk)],
        accessory_fields=['headphone_jack_compatibility', 'bluetooth_compatibility'],
        compatibility_rules={'bluetooth_compatibility': {'mode': 'required', 'comparison': 'is_true'},
                             'headphone_jack_compatibility': {'mode': 'required', 'comparison': 'equals'}}))

    def phone(name, jack):
        return Device.objects.create(name=name, manufacturer=maker, device_type=kind, lifecycle_status='available',
                                     launch_date=date(2025, 1, 1), bluetooth_compatibility='Yes', headphone_jack_compatibility=jack)
    return kind, phone('iPhone 13', 'Lightning'), phone('Galaxy S26', 'Type-C')


def headphone(vendor_company, kind, sku, **fields):
    return Product.objects.create(sku=sku, name=f'Headphone {sku}', vendor_company_reference=vendor_company.id,
        company_scope_reference=vendor_company.id, product_type='accessory', product_category='Headphones',
        launch_date='2026-01-01', status='draft', msrp=Decimal('30'), vendor_wholesale_price_amount=Decimal('5'),
        compatibility_mode='universal_device_type', compatible_device_types=[str(kind.pk)], **fields)


def compatible(product):
    return set(product.compatibility_assertions.filter(is_compatible=True, is_excluded=False).values_list('device_reference', flat=True))


def test_a_wired_lightning_headphone_is_never_compatible_with_type_c_even_when_universal(vendor_company, phones):
    kind, iphone, galaxy = phones
    wired = headphone(vendor_company, kind, 'HF-LTN-WH', headphone_jack_compatibility='Lightning', bluetooth_compatibility='No')
    assert compatible(wired) == {iphone.pk}
    bluetooth = headphone(vendor_company, kind, 'HF-BT', bluetooth_compatibility='Yes')
    assert compatible(bluetooth) == {iphone.pk, galaxy.pk}                    # wireless: every Bluetooth phone
    unstated = headphone(vendor_company, kind, 'HF-UNI')
    assert compatible(unstated) == {iphone.pk, galaxy.pk}                     # no connector stated: Universal as before
    reason = wired.compatibility_assertions.get(device_reference=iphone.pk).match_reason
    assert 'connector' in reason


def test_deploy_rematches_universal_products_that_state_a_connector(vendor_company, phones):
    kind, iphone, galaxy = phones
    wired = headphone(vendor_company, kind, 'HF-LTN-WH', headphone_jack_compatibility='Lightning', bluetooth_compatibility='No')
    # As before the rule: matched to every phone of the Universal scope.
    for device in (iphone, galaxy):
        wired.compatibility_assertions.update_or_create(device_reference=device.pk, defaults={
            'is_compatible': True, 'is_excluded': False, 'compatibility_basis': 'universal_device_type', 'match_status': 'Active',
            'match_evidence': {'universal': {'active': True, 'basis': 'universal_device_type', 'reason': 'old'}}})
    assert compatible(wired) == {iphone.pk, galaxy.pk}
    AuditRecord.objects.filter(event_code='catalog.compatibility.universal_connector_rule').delete()   # ran on the empty test DB
    rematch = importlib.import_module('apps.catalog.migrations.0057_universal_connector_rule').rematch
    rematch(django_apps, type('Editor', (), {'connection': connection})())
    assert compatible(wired) == {iphone.pk}
    record = AuditRecord.objects.get(event_code='catalog.compatibility.universal_connector_rule')
    assert '"products": 1' in record.event_description and '"compatible_after": 1' in record.event_description
