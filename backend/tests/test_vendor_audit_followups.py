"""TASK-029: required compatibility answers hold a vendor product in Draft instead of
dropping it; Vendor Audit shows rows that never became products, activates Drafts,
keeps admin-corrected names and multi-color mappings; Missing Devices follow the
Device Catalog."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import json
from unittest.mock import patch
import uuid

from django.core.management import call_command
from django.db import transaction
from django.test import TestCase
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.catalog.models import DynamicDropdownConfig, Product, VendorColorMapping, VendorDeviceMapping, VendorSizeMapping
from apps.devices.models import Device, DeviceType, Manufacturer
from apps.integration.catalog_config import BALAJI_CONFIG
from apps.integration.catalog_import import ingest_rows
from apps.integration.models import VendorCatalogConnection, VendorCatalogItem, VendorCatalogSyncRun
from apps.tenant.models import Company, CompanyEntity, User
from tests.assortment import give_ready_image

BASE = '/api/v1/catalog/products/'
MISSING = '/api/v1/catalog/missing-devices/'


class FeedTestCase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email='followup@cixci.test', password='test-only')
        self.vendor = Company.objects.create(name='Feed Vendor', slug='feed-vendor', company_type='vendor',
            status='active', external_id=json.dumps({'integration_mode': 'api'}))
        self.connection = VendorCatalogConnection.objects.create(vendor_company=self.vendor, label='Feed',
            endpoint_url='https://supplier.example/catalog', auth_type='none', config=deepcopy(BALAJI_CONFIG),
            created_by=self.admin, updated_by=self.admin)
        self.phone, _ = DeviceType.objects.update_or_create(code='phone', defaults={'name': 'Phone', 'status': 'active', 'is_active': True})
        self.maker = Manufacturer.objects.create(name='Samsung', is_active=True)
        eligible = [str(self.phone.pk)]
        for category in ('Cases', 'Phone Attachments'):
            DynamicDropdownConfig.objects.update_or_create(field_name='product_category', value=category, defaults={
                'status': 'active', 'compatibility_mode': 'device_specific', 'accessory_fields': [],
                'eligible_device_types': eligible, 'compatibility_rules': {'_eligible_type_ids': eligible}})
        DynamicDropdownConfig.objects.update_or_create(field_name='product_category', value='Speakers', defaults={
            'status': 'active', 'compatibility_mode': 'device_specific', 'eligible_device_types': eligible,
            'accessory_fields': ['compatible_charging_interface', 'bluetooth_compatibility'],
            'compatibility_rules': {'_eligible_type_ids': eligible,
                'compatible_charging_interface': {'mode': 'required', 'comparison': 'informational'},
                'bluetooth_compatibility': {'mode': 'optional', 'comparison': 'informational'}}})
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def row(self, sku, **changes):
        values = {'sku': sku, 'name': 'ZIZO Sonic ' + sku, 'brand': 'ZIZO', 'category': 'Speakers', 'color': 'Black',
            'msrp_cents': 8999, 'unit_price_cents': 3060, 'map_price_cents': 8999, 'launch_date': '2026-01-01',
            'quantity_available': 5, 'image_urls': []}
        values.update(changes)
        return values

    def stored_images(self):
        """Vendor image downloads succeed, so a row that lists an image is not held as a Draft (BR-MED-002)."""
        import contextlib, tempfile
        stack = contextlib.ExitStack()
        stack.enter_context(self.settings(MEDIA_ROOT=tempfile.mkdtemp()))
        stack.enter_context(patch('apps.integration.catalog_media.download_vendor_image',
            side_effect=lambda url, timeout=15: (b'\xff\xd8\xff\xe0' + url.encode(), url.rsplit('/', 1)[-1], 'image/jpeg')))
        return stack

    def ingest(self, rows):
        run = VendorCatalogSyncRun.objects.create(connection=self.connection, requested_by=self.admin,
            trigger='manual', config_version=self.connection.config_version)
        with transaction.atomic():
            counts, _ = ingest_rows(self.connection, run, rows, self.admin)
        VendorCatalogSyncRun.objects.filter(pk=run.pk).update(status='completed')
        return counts

    def source(self, sku):
        return VendorCatalogItem.objects.get(connection=self.connection, external_id=sku)

    def codes(self, sku):
        return {(issue['code'], issue['field']) for issue in self.source(sku).review_errors}


class RequiredAnswerImportTests(FeedTestCase):
    def test_missing_required_answer_creates_a_draft_held_for_review(self):
        counts = self.ingest([self.row('SPK-1')])
        self.assertEqual(counts['created_count'], 1)
        product = Product.objects.get(sku='SPK-1')
        self.assertEqual((product.status, product.selling_status), ('draft', 'not_for_sale'))
        self.assertEqual(product.compatible_charging_interface, '')
        self.assertIn(('COMPATIBILITY_ANSWER_REQUIRED', 'compatible_charging_interface'), self.codes('SPK-1'))

    def test_draft_with_no_stock_is_not_moved_out_of_draft(self):
        self.ingest([self.row('SPK-0', quantity_available=0)])
        self.assertEqual(Product.objects.get(sku='SPK-0').status, 'draft')

    def test_admin_answers_then_activates_from_vendor_audit(self):
        self.ingest([self.row('SPK-2')])
        product = Product.objects.get(sku='SPK-2')
        give_ready_image(product)
        blocked = self.client.post(BASE + 'bulk-activate/', {'product_ids': [str(product.pk)]}, format='json')
        self.assertEqual(blocked.status_code, 200, blocked.data)
        self.assertEqual(blocked.data['updated'], 0)
        self.assertIn('compatible_charging_interface', ' '.join(blocked.data['failures'][0]['errors']))
        answered = self.client.post(BASE + 'bulk-set-compatibility/', {'product_ids': [str(product.pk)],
            'values': {'compatible_charging_interface': 'Type-C'}}, format='json')
        self.assertEqual(answered.data['updated'], 1, answered.data)
        self.assertNotIn(('COMPATIBILITY_ANSWER_REQUIRED', 'compatible_charging_interface'), self.codes('SPK-2'))
        activated = self.client.post(BASE + 'bulk-activate/', {'product_ids': [str(product.pk)]}, format='json')
        self.assertEqual(activated.data['updated'], 1, activated.data)
        product.refresh_from_db()
        self.assertEqual((product.status, product.selling_status), ('active', 'for_sale'))
        self.assertTrue(AuditRecord.objects.filter(event_code='catalog.vendor_audit.activated', source_record_id=product.pk).exists())
        # A later sync keeps the admin's answer: the feed never sends one.
        self.ingest([self.row('SPK-2', quantity_available=9)])
        product.refresh_from_db()
        self.assertEqual((product.compatible_charging_interface, product.status), ('Type-C', 'active'))

    def test_only_drafts_can_be_activated_and_only_by_admins(self):
        self.ingest([self.row('SPK-3', category='Phone Cases')])
        product = Product.objects.get(sku='SPK-3')
        Product.objects.filter(pk=product.pk).update(status='inactive')
        response = self.client.post(BASE + 'bulk-activate/', {'product_ids': [str(product.pk)]}, format='json')
        self.assertIn('Only Draft', response.data['failures'][0]['errors'][0])
        other = User.objects.create_user(email='plain@cixci.test', password='test-only',
            entity=CompanyEntity.objects.filter(company=self.vendor).first())
        self.client.force_authenticate(other)
        for method, url in (('post', BASE + 'bulk-activate/'), ('get', BASE + 'vendor-audit-unimported/'),
                            ('post', BASE + 'vendor-audit-retry-import/'), ('post', BASE + str(product.pk) + '/audit-set-name/'),
                            ('post', BASE + str(product.pk) + '/audit-set-colors/')):
            self.assertIn(getattr(self.client, method)(url, {}, format='json').status_code, (403, 404), url)

    def test_row_without_product_is_listed_with_its_reason_and_can_be_retried(self):
        self.ingest([self.row('CCK-1', category='Other Accessories', unit_price_cents=17000, msrp_cents=17000, map_price_cents=17000)])
        self.assertFalse(Product.objects.filter(sku='CCK-1').exists())
        listing = self.client.get(BASE + 'vendor-audit-unimported/', {'vendor': str(self.vendor.pk)})
        self.assertEqual(listing.status_code, 200, listing.data)
        self.assertEqual(listing.data['count'], 1)
        reasons = listing.data['results'][0]['review_errors']
        wholesale = [issue for issue in reasons if issue['field'] == 'vendor_wholesale_price_amount']
        self.assertTrue(wholesale and 'lower than MSRP' in wholesale[0]['message'], reasons)
        stats = self.client.get(BASE + 'vendor-audit-stats/', {'vendor': str(self.vendor.pk)})
        self.assertEqual(stats.data['not_imported'], 1)
        # The vendor corrects the price; a retry runs the normal importer on the saved row.
        source = self.source('CCK-1')
        source.payload = {**source.payload, 'unit_price_cents': 9000}
        source.save(update_fields=['payload'])
        retried = self.client.post(BASE + 'vendor-audit-retry-import/', {'source_id': str(source.pk)}, format='json')
        self.assertEqual(retried.status_code, 200, retried.data)
        self.assertTrue(retried.data['product_id'])
        self.assertEqual(self.client.get(BASE + 'vendor-audit-unimported/', {'vendor': str(self.vendor.pk)}).data['count'], 0)

    def held_price_row(self, sku='CCK-9'):
        self.ingest([self.row(sku, category='Other Accessories', unit_price_cents=17000, msrp_cents=17000, map_price_cents=17000,
                              image_urls=['https://supplier.example/' + sku + '.jpg'])])
        return self.source(sku)

    def test_import_check_is_a_step_by_step_dry_run(self):
        source = self.held_price_row()
        response = self.client.post(BASE + 'vendor-audit-import-check/', {'source_id': str(source.pk)}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        steps = {step['key']: step for step in response.data['steps']}
        self.assertFalse(response.data['would_create'])
        self.assertEqual(steps['prices']['status'], 'blocked')
        self.assertEqual((steps['identity']['status'], steps['category']['status']), ('ok', 'ok'))
        self.assertEqual(response.data['vendor_values']['vendor_wholesale_price_amount'], '170.00')
        corrected = self.client.post(BASE + 'vendor-audit-import-check/', {'source_id': str(source.pk),
            'corrections': {'vendor_wholesale_price_amount': '90.00'}}, format='json')
        self.assertTrue(corrected.data['would_create'], corrected.data)
        # A correction is a note, not a hold: every rule passes, so it imports Active.
        self.assertEqual(corrected.data['status_after_import'], 'active')
        # Nothing from either dry run is kept.
        self.assertFalse(Product.objects.filter(sku='CCK-9').exists())
        self.assertEqual(VendorCatalogSyncRun.objects.filter(trigger='import_check').count(), 0)

    def test_answers_given_at_import_create_an_active_product(self):
        self.ingest([self.row('SPK-7', unit_price_cents=17000, msrp_cents=17000, map_price_cents=17000,
                              image_urls=['https://supplier.example/spk-7.jpg'])])
        source = self.source('SPK-7')
        check = self.client.post(BASE + 'vendor-audit-import-check/', {'source_id': str(source.pk)}, format='json')
        steps = {step['key']: step for step in check.data['steps']}
        self.assertEqual((steps['prices']['status'], steps['compatibility']['status']), ('blocked', 'draft'))
        bad = self.client.post(BASE + 'vendor-audit-import-check/', {'source_id': str(source.pk),
            'corrections': {'compatible_charging_interface': 'Banana'}}, format='json')
        self.assertEqual(bad.status_code, 400, bad.data)
        corrections = {'compatible_charging_interface': 'type-c', 'bluetooth_compatibility': 'Yes', 'vendor_wholesale_price_amount': '30.60'}
        ready = self.client.post(BASE + 'vendor-audit-import-check/', {'source_id': str(source.pk), 'corrections': corrections}, format='json')
        self.assertEqual((ready.data['would_create'], ready.data['status_after_import']), (True, 'active'), ready.data)
        with self.stored_images():
            imported = self.client.post(BASE + 'vendor-audit-retry-import/', {'source_id': str(source.pk), 'corrections': corrections}, format='json')
        self.assertEqual(imported.data['status'], 'active', imported.data)
        product = Product.objects.get(sku='SPK-7')
        self.assertEqual((product.compatible_charging_interface, product.bluetooth_compatibility, product.selling_status),
            ('Type-C', 'Yes', 'for_sale'))
        # Answers are product data, not overrides of a vendor value.
        self.assertEqual(product.field_overrides, {'vendor_wholesale_price_amount': '30.60'})

    def test_import_with_corrections_creates_a_draft_and_later_syncs_keep_the_correction(self):
        source = self.held_price_row()
        # A queued full sync must not block a one-row import (catalog_one_active_run).
        queued = VendorCatalogSyncRun.objects.create(connection=self.connection, requested_by=self.admin, trigger='manual',
            status='queued', config_version=self.connection.config_version)
        with self.stored_images():
            response = self.client.post(BASE + 'vendor-audit-retry-import/', {'source_id': str(source.pk),
                'corrections': {'vendor_wholesale_price_amount': '90.00', 'product_category': 'Cases', 'map_price': ''}}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        VendorCatalogSyncRun.objects.filter(pk=queued.pk).update(status='completed')
        product = Product.objects.get(sku='CCK-9')
        self.assertEqual((product.status, product.vendor_wholesale_price_amount), ('active', Decimal('90.0000')))
        self.assertEqual(product.field_overrides, {'vendor_wholesale_price_amount': '90.00'})
        self.assertEqual((product.product_category, product.product_category_override), ('Cases', 'Cases'))
        self.assertIn('ADMIN_CORRECTION_APPLIED', {issue['code'] for issue in self.source('CCK-9').review_errors})
        self.assertTrue(AuditRecord.objects.filter(event_code='catalog.vendor_audit.imported_from_audit', source_record_id=product.pk).exists())
        # The feed keeps sending the wrong price; the admin value stays.
        self.ingest([self.row('CCK-9', category='Other Accessories', unit_price_cents=17000, msrp_cents=17000,
            map_price_cents=17000, quantity_available=7)])
        product.refresh_from_db()
        self.assertEqual((product.vendor_wholesale_price_amount, product.inventory_level, product.product_category),
            (Decimal('90.0000'), 7, 'Cases'))
        cleared = self.client.post(BASE + str(product.pk) + '/audit-clear-overrides/', {}, format='json')
        self.assertEqual(cleared.data['cleared'], {'vendor_wholesale_price_amount': '90.00'})
        product.refresh_from_db()
        self.assertEqual(product.field_overrides, {})

    def test_corrections_are_validated(self):
        source = self.held_price_row()
        for corrections in ({'product_category': 'Nope'}, {'msrp': '-1'}, {'launch_date': 'soon'}):
            response = self.client.post(BASE + 'vendor-audit-import-check/', {'source_id': str(source.pk), 'corrections': corrections}, format='json')
            self.assertEqual(response.status_code, 400, (corrections, response.data))
        again = self.client.post(BASE + 'vendor-audit-retry-import/', {'source_id': str(source.pk),
            'corrections': {'vendor_wholesale_price_amount': '90'}}, format='json')
        self.assertEqual(again.status_code, 200, again.data)
        repeat = self.client.post(BASE + 'vendor-audit-retry-import/', {'source_id': str(source.pk)}, format='json')
        self.assertEqual(repeat.status_code, 400, repeat.data)

    def test_live_search_counts_a_row_without_product_as_not_in_system(self):
        self.ingest([self.row('CCK-2', category='Other Accessories', unit_price_cents=17000, msrp_cents=17000, map_price_cents=17000)])
        feed = {'success': True, 'data': {'items': [self.source('CCK-2').payload], 'next_cursor': None}}
        with patch('apps.integration.catalog_transport.fetch_json', return_value=feed):
            response = self.client.get(BASE + 'vendor-live-search/', {'vendor': str(self.vendor.pk), 'q': 'CCK-2'})
        self.assertEqual(response.status_code, 200, response.data)
        result = response.data['results'][0]
        self.assertFalse(result['in_system'])
        self.assertTrue(result['not_imported_reasons'])


class NameAndColorTests(FeedTestCase):
    def setUp(self):
        super().setUp()
        Device.objects.create(name='Galaxy S25+', manufacturer=self.maker, device_type=self.phone, lifecycle_status='available', launch_date=date(2025, 2, 1))
        apple = Manufacturer.objects.create(name='Apple', is_active=True)
        Device.objects.create(name='iPhone 16 Plus', manufacturer=apple, device_type=self.phone, lifecycle_status='available', launch_date=date(2024, 9, 1))
        for color in ('Gray', 'Black', 'Silver'):
            DynamicDropdownConfig.objects.update_or_create(field_name='system_color', value=color, defaults={'status': 'active'})

    def case(self, sku, name, **changes):
        return self.row(sku, name=name, category='Phone Cases', **changes)

    def test_plus_is_spelled_the_way_the_device_catalog_names_the_model(self):
        self.ingest([self.case('C-1', 'ZIZO Case for Galaxy S25 Plus - Black'), self.case('C-2', 'ZIZO Case for iPhone 16 Plus - Black')])
        self.assertEqual(Product.objects.get(sku='C-1').name, 'ZIZO Case for Galaxy S25+ - Black')
        self.assertEqual(Product.objects.get(sku='C-2').name, 'ZIZO Case for iPhone 16 Plus - Black')

    def test_admin_name_is_kept_by_later_syncs_until_reverted(self):
        self.ingest([self.case('C-3', 'ZIZO Case Galaxy S25 Plus Clear')])
        product = Product.objects.get(sku='C-3')
        response = self.client.post(BASE + str(product.pk) + '/audit-set-name/', {'name': 'ZIZO Bolt Case for Galaxy S25+ - Clear'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.ingest([self.case('C-3', 'ZIZO Case Galaxy S25 Plus Clear', msrp_cents=9999)])
        product.refresh_from_db()
        self.assertEqual((product.name, product.name_override), ('ZIZO Bolt Case for Galaxy S25+ - Clear', 'ZIZO Bolt Case for Galaxy S25+ - Clear'))
        self.assertEqual(product.msrp, Decimal('99.99'))
        reverted = self.client.post(BASE + str(product.pk) + '/audit-set-name/', {'use_vendor_name': True}, format='json')
        self.assertEqual(reverted.status_code, 200, reverted.data)
        product.refresh_from_db()
        self.assertIsNone(product.name_override)
        self.assertEqual(product.name, 'ZIZO Case Galaxy S25+ Clear')
        self.assertTrue(AuditRecord.objects.filter(event_code='catalog.vendor_audit.name_set', source_record_id=product.pk).count() == 2)

    def test_fix_device_spelling_command_is_a_dry_run_unless_committed(self):
        self.ingest([self.case('C-4', 'Case S'), self.case('C-5', 'Case T')])
        Product.objects.filter(sku='C-4').update(name='Case for Galaxy S25 Plus')
        Product.objects.filter(sku='C-5').update(name='Case for Galaxy S25 Plus', name_override='Case for Galaxy S25 Plus')
        call_command('fix_device_spelling', vendor=str(self.vendor.pk), stdout=open('/dev/null', 'w'))
        self.assertEqual(Product.objects.get(sku='C-4').name, 'Case for Galaxy S25 Plus')
        call_command('fix_device_spelling', vendor=str(self.vendor.pk), commit=True, stdout=open('/dev/null', 'w'))
        self.assertEqual(Product.objects.get(sku='C-4').name, 'Case for Galaxy S25+')
        self.assertEqual(Product.objects.get(sku='C-5').name, 'Case for Galaxy S25 Plus')

    def test_one_vendor_color_maps_to_several_system_colors(self):
        self.ingest([self.case('G-1', 'Case G1', color='Gunmetal'), self.case('G-2', 'Case G2', color='Gunmetal')])
        first = Product.objects.get(sku='G-1')
        response = self.client.post(BASE + str(first.pk) + '/audit-set-colors/', {'system_colors': ['Gray', 'Black']}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        for sku in ('G-1', 'G-2'):
            product = Product.objects.get(sku=sku)
            self.assertEqual((product.system_color, product.system_colors), ('Gray', ['Gray', 'Black']), sku)
        mapping = VendorColorMapping.objects.get(vendor_company_reference=self.vendor.pk, vendor_color='Gunmetal')
        self.assertEqual(mapping.colors(), ['Gray', 'Black'])
        self.ingest([self.case('G-3', 'Case G3', color='Gunmetal')])
        self.assertEqual(Product.objects.get(sku='G-3').system_colors, ['Gray', 'Black'])
        bad = self.client.post(BASE + str(first.pk) + '/audit-set-colors/', {'system_colors': ['Teal']}, format='json')
        self.assertEqual(bad.status_code, 400, bad.data)

    def test_product_only_color_change_leaves_the_vendor_mapping_alone(self):
        self.ingest([self.case('G-4', 'Case G4', color='Smoke')])
        product = Product.objects.get(sku='G-4')
        response = self.client.post(BASE + str(product.pk) + '/audit-set-colors/',
            {'system_colors': ['Silver', 'Black'], 'apply_to_vendor_color': False}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        product.refresh_from_db()
        self.assertEqual(product.system_colors, ['Silver', 'Black'])
        self.assertFalse(VendorColorMapping.objects.filter(vendor_company_reference=self.vendor.pk, vendor_color__iexact='Smoke').exists())

    def test_color_mapping_api_accepts_several_colors(self):
        response = self.client.post('/api/v1/catalog/vendor-color-mappings/', {'vendor_company_reference': str(self.vendor.pk),
            'vendor_color': 'Gunmetal', 'system_colors': ['Gray', 'Black'], 'status': 'active'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual((response.data['system_color'], response.data['system_colors']), ('Gray', ['Gray', 'Black']))
        single = self.client.post('/api/v1/catalog/vendor-color-mappings/', {'vendor_company_reference': str(self.vendor.pk),
            'vendor_color': 'Mint', 'system_color': 'Silver', 'status': 'active'}, format='json')
        self.assertEqual(single.data['system_colors'], ['Silver'])


class ConfigurationFollowupTests(FeedTestCase):
    def test_added_system_color_is_active_and_usable_in_vendor_audit(self):
        response = self.client.post('/api/v1/catalog/dropdown-configs/', {'field_name': 'system_color', 'value': 'Espresso'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(DynamicDropdownConfig.objects.get(field_name='system_color', value='Espresso').status, 'active')
        self.ingest([self.row('BR-1', category='Phone Cases', color='Mocha')])
        product = Product.objects.get(sku='BR-1')
        saved = self.client.post(BASE + str(product.pk) + '/audit-set-colors/', {'system_colors': ['Espresso']}, format='json')
        self.assertEqual(saved.status_code, 200, saved.data)

    def test_migration_activates_colors_left_in_setup(self):
        from importlib import import_module
        from django.apps import apps as django_apps
        DynamicDropdownConfig.objects.update_or_create(field_name='system_color', value='Tan', defaults={'status': 'setup_required'})
        DynamicDropdownConfig.objects.update_or_create(field_name='system_color', value='Rust', defaults={'status': 'retired'})
        import_module('apps.catalog.migrations.0050_activate_added_system_colors').activate(django_apps, None)
        self.assertEqual(DynamicDropdownConfig.objects.get(value='Tan').status, 'active')
        self.assertEqual(DynamicDropdownConfig.objects.get(value='Rust').status, 'retired')

    def test_admin_work_counts_feed_the_tab_markers(self):
        empty = self.client.get(BASE + 'admin-work-counts/')
        self.assertEqual(empty.status_code, 200, empty.data)
        self.assertEqual((empty.data['vendor_audit']['total'], empty.data['missing_devices']['total']), (0, 0))
        self.ingest([self.row('SPK-W1'), self.row('CCK-W1', category='Other Accessories', unit_price_cents=17000, msrp_cents=17000, map_price_cents=17000),
                     self.row('CASE-W1', category='Phone Cases', compatible_devices=[{'name': 'Unknown Phone Z'}])])
        counts = self.client.get(BASE + 'admin-work-counts/').data
        # SPK-W1: Draft with review; CCK-W1: not imported; CASE-W1: review (media + missing device) and,
        # as its row lists no image, a Draft too (BR-MED-002).
        self.assertEqual(counts['vendor_audit'], {'not_imported': 1, 'review': 2, 'draft': 2, 'total': 5})
        self.assertEqual(counts['missing_devices'], {'missing': 1, 'total': 1})
        other = User.objects.create_user(email='counts@cixci.test', password='test-only', entity=CompanyEntity.objects.filter(company=self.vendor).first())
        self.client.force_authenticate(other)
        self.assertIn(self.client.get(BASE + 'admin-work-counts/').status_code, (403, 404))

    def test_inactive_eligible_type_error_names_the_type(self):
        laptop = DeviceType.objects.create(code='laptop', name='Laptop', status='setup_required', is_active=True)
        config = DynamicDropdownConfig.objects.get(field_name='product_category', value='Cases')
        response = self.client.patch(f'/api/v1/catalog/dropdown-configs/{config.pk}/',
            {'eligible_device_types': [str(self.phone.pk), str(laptop.pk)]}, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('Laptop (setup required)', json.dumps(response.data))

    def test_category_rule_change_refreshes_vendor_audit_review_notes(self):
        self.ingest([self.row('SPK-R1')])
        self.assertIn(('COMPATIBILITY_ANSWER_REQUIRED', 'compatible_charging_interface'), self.codes('SPK-R1'))
        config = DynamicDropdownConfig.objects.get(field_name='product_category', value='Speakers')
        rules = deepcopy(config.compatibility_rules)
        rules['compatible_charging_interface']['mode'] = 'optional'
        response = self.client.patch(f'/api/v1/catalog/dropdown-configs/{config.pk}/', {'compatibility_rules': rules}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertNotIn(('COMPATIBILITY_ANSWER_REQUIRED', 'compatible_charging_interface'), self.codes('SPK-R1'))
        # Product status is left to the admin, as on import.
        self.assertEqual(Product.objects.get(sku='SPK-R1').status, 'draft')
        rules['compatible_charging_interface']['mode'] = 'required'
        rules['bluetooth_compatibility']['mode'] = 'required'
        response = self.client.patch(f'/api/v1/catalog/dropdown-configs/{config.pk}/', {'compatibility_rules': rules}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue({('COMPATIBILITY_ANSWER_REQUIRED', 'compatible_charging_interface'),
                         ('COMPATIBILITY_ANSWER_REQUIRED', 'bluetooth_compatibility')} <= self.codes('SPK-R1'))
        self.assertTrue(self.source('SPK-R1').review_required)

    def test_product_detail_names_saved_universal_types(self):
        from apps.catalog.models import ProductUniversalDeviceTypeScope
        self.ingest([self.row('UNI-1', category='Phone Cases')])
        product = Product.objects.get(sku='UNI-1')
        tablet = DeviceType.objects.create(code='tablet-old', name='Tablet', status='inactive', is_active=False)
        Product.objects.filter(pk=product.pk).update(compatibility_mode='universal_device_type')
        ProductUniversalDeviceTypeScope.objects.create(product=product, device_type=tablet)
        data = self.client.get(BASE + str(product.pk) + '/').data
        self.assertEqual(data['universal_device_types'], [{'id': str(tablet.pk), 'name': 'Tablet', 'status': 'inactive'}])


class WatchBandTests(FeedTestCase):
    """Watch bands: series → Wearable Tech, size text in the name → approved case sizes."""
    def setUp(self):
        super().setUp()
        self.watch_type, _ = DeviceType.objects.update_or_create(code='smartwatch', defaults={'name': 'Smartwatch', 'status': 'active', 'is_active': True})
        apple = Manufacturer.objects.create(name='Apple', is_active=True)
        self.watch41 = Device.objects.create(name='Watch Series 9 41mm', manufacturer=apple, device_type=self.watch_type,
            lifecycle_status='available', launch_date=date(2025, 1, 1), compatible_watch_case_size='41mm')
        self.watch45 = Device.objects.create(name='Watch Series 9 45mm', manufacturer=apple, device_type=self.watch_type,
            lifecycle_status='available', launch_date=date(2025, 1, 1), compatible_watch_case_size='45mm')
        eligible = [str(self.watch_type.pk)]
        DynamicDropdownConfig.objects.update_or_create(field_name='product_category', value='Wearable Tech', defaults={
            'status': 'active', 'compatibility_mode': 'feature_based', 'eligible_device_types': eligible,
            'accessory_fields': ['compatible_watch_case_size'],
            'compatibility_rules': {'_eligible_type_ids': eligible, 'compatible_watch_case_size': {'mode': 'optional', 'comparison': 'equals'}}})
        self.connection.config = {**self.connection.config, 'series_category_map': {'Watch Bands': 'Wearable Tech'}}
        self.connection.save()

    def band(self, sku, name='Nimbus9 Woven Loop Band for Apple Watch 38/40/41/42mm', series='Watch Bands'):
        return self.row(sku, name=name, series=series, category='Other Accessories', brand='Nimbus9',
                        image_urls=['https://supplier.example/' + sku + '.jpg'])

    def matched(self, product):
        return set(product.compatibility_assertions.filter(is_compatible=True, is_excluded=False).values_list('device_reference', flat=True))

    def test_series_sends_band_to_wearable_tech_and_size_text_waits_for_approval(self):
        self.ingest([self.band('BAND-1')])
        product = Product.objects.get(sku='BAND-1')
        self.assertEqual((product.product_category, product.status, product.compatible_watch_case_size), ('Wearable Tech', 'active', ''))
        self.assertIn(('WATCH_SIZE_MAPPING_REQUIRED', 'compatible_watch_case_size'), self.codes('BAND-1'))
        mapping = VendorSizeMapping.objects.get(vendor_company_reference=self.vendor.pk)
        self.assertEqual((mapping.size_text, mapping.status, mapping.suggested_sizes), ('38/40/41/42mm', 'review_required', ['38mm', '40mm', '41mm', '42mm']))
        self.assertEqual(self.matched(product), set())

    def test_approved_size_mapping_maps_only_watches_of_those_sizes_and_survives_sync(self):
        self.ingest([self.band('BAND-2')])
        mapping = VendorSizeMapping.objects.get(vendor_company_reference=self.vendor.pk)
        response = self.client.patch(f'/api/v1/catalog/vendor-size-mappings/{mapping.pk}/',
            {'sizes': ['42mm', '38mm', '41mm', '40mm'], 'status': 'active'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['products_updated'], 1)
        product = Product.objects.get(sku='BAND-2')
        self.assertEqual(product.compatible_watch_case_size, '38mm+40mm+41mm+42mm')
        self.assertEqual(self.matched(product), {self.watch41.pk})
        self.ingest([self.band('BAND-2', name='Nimbus9 Woven Loop Band for Apple Watch 38/40/41/42mm v2')])
        product.refresh_from_db()
        self.assertEqual((product.compatible_watch_case_size, self.matched(product)), ('38mm+40mm+41mm+42mm', {self.watch41.pk}))
        self.assertNotIn(('WATCH_SIZE_MAPPING_REQUIRED', 'compatible_watch_case_size'), self.codes('BAND-2'))

    def test_vendor_audit_sets_sizes_for_every_band_with_the_same_text(self):
        self.ingest([self.band('BAND-3'), self.band('BAND-4', name='Nimbus9 Sport Band for Apple Watch 38/40/41/42mm')])
        product = Product.objects.get(sku='BAND-3')
        bad = self.client.post(BASE + str(product.pk) + '/audit-set-watch-sizes/', {'sizes': ['39mm']}, format='json')
        self.assertEqual(bad.status_code, 400, bad.data)
        response = self.client.post(BASE + str(product.pk) + '/audit-set-watch-sizes/', {'sizes': ['41mm', '45mm']}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['products_updated'], 1)
        for sku in ('BAND-3', 'BAND-4'):
            band = Product.objects.get(sku=sku)
            self.assertEqual((band.compatible_watch_case_size, self.matched(band)), ('41mm+45mm', {self.watch41.pk, self.watch45.pk}), sku)
        self.assertEqual(VendorSizeMapping.objects.get(vendor_company_reference=self.vendor.pk).status, 'active')

    def test_unmapped_series_keeps_the_vendor_category_mapping_and_override_wins(self):
        self.ingest([self.band('BAND-5', series='Apple Watch Straps')])
        self.assertEqual(Product.objects.get(sku='BAND-5').product_category, 'Phone Attachments')
        Product.objects.filter(sku='BAND-5').update(product_category_override='Phone Attachments')
        self.connection.config = {**self.connection.config, 'series_category_map': {'Apple Watch Straps': 'Wearable Tech'}}
        self.connection.save()
        self.ingest([self.band('BAND-5', series='Apple Watch Straps', name='Strap 41mm')])
        self.assertEqual(Product.objects.get(sku='BAND-5').product_category, 'Phone Attachments')

    def test_series_map_is_validated_and_devices_keep_one_size(self):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from apps.integration.catalog_config import validate_config
        config = deepcopy(BALAJI_CONFIG)
        validate_config({**config, 'series_category_map': {'Watch Bands': 'Wearable Tech'}})
        without_series = deepcopy(config); del without_series['fields']['series']
        with self.assertRaises(DjangoValidationError):
            validate_config({**without_series, 'series_category_map': {'Watch Bands': 'Wearable Tech'}})
        self.watch41.compatible_watch_case_size = '41mm+45mm'
        with self.assertRaises(DjangoValidationError):
            self.watch41.save()


class MissingDeviceFollowupTests(FeedTestCase):
    def declare(self, sku, *names):
        self.ingest([self.row(sku, name='Case ' + sku, category='Phone Cases', compatible_devices=[{'name': name} for name in names])])
        return Product.objects.get(sku=sku)

    def compatible(self, product):
        return set(product.compatibility_assertions.filter(is_compatible=True, is_excluded=False).values_list('device_reference', flat=True))

    def test_add_device_stores_the_launch_date_and_reports_bad_values(self):
        self.declare('M-1', 'Samsung Galaxy Fold Z')
        mapping = VendorDeviceMapping.objects.get(name_key='samsung galaxy fold z')
        body = {'mapping_id': str(mapping.pk), 'manufacturer_id': str(self.maker.pk), 'device_name': 'Galaxy Fold Z', 'device_type_code': 'phone'}
        bad_date = self.client.post(MISSING + 'add_device/', {**body, 'launch_date': '31/31/2026'}, format='json')
        self.assertEqual(bad_date.status_code, 400, bad_date.data)
        self.phone.compatibility_rules = {'compatible_charging_interface': {'mode': 'optional'}}
        self.phone.save()
        bad_value = self.client.post(MISSING + 'add_device/', {**body, 'launch_date': '2026-03-01',
            'compatible_charging_interface': 'Banana'}, format='json')
        self.assertEqual(bad_value.status_code, 400, bad_value.data)
        self.assertFalse(Device.objects.filter(name='Galaxy Fold Z').exists())
        created = self.client.post(MISSING + 'add_device/', {**body, 'launch_date': '2026-03-01',
            'compatible_charging_interface': 'Type-C'}, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        device = Device.objects.get(name='Galaxy Fold Z')
        self.assertEqual((device.launch_date, device.compatible_charging_interface), (date(2026, 3, 1), 'Type-C'))

    def test_creating_the_device_in_the_device_catalog_resolves_the_missing_name(self):
        product = self.declare('M-2', 'Samsung Galaxy A99')
        response = self.client.post('/api/v1/devices/devices/', {'name': 'Galaxy A99', 'manufacturer': str(self.maker.pk),
            'device_type': str(self.phone.pk), 'launch_date': '01/01/2026', 'lifecycle_status': 'available'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        mapping = VendorDeviceMapping.objects.get(name_key='samsung galaxy a99')
        self.assertEqual((mapping.status, str(mapping.device_id)), ('mapped', str(response.data['id'])))
        self.assertIn(uuid.UUID(str(response.data['id'])), self.compatible(product))

    def test_existing_exact_matches_resolve_in_one_click_and_ambiguous_names_wait(self):
        product = self.declare('M-3', 'Galaxy Tab Q', 'Pixel Z')
        Device.objects.create(name='Galaxy Tab Q', manufacturer=self.maker, device_type=self.phone, lifecycle_status='available', launch_date=date(2026, 1, 1))
        for maker in ('Acme', 'Beta'):
            Device.objects.create(name='Pixel Z', manufacturer=Manufacturer.objects.create(name=maker, is_active=True),
                device_type=self.phone, lifecycle_status='available', launch_date=date(2026, 1, 1))
        listing = self.client.get(MISSING).data['devices']
        rows = {row['vendor_device_name']: row for row in listing}
        self.assertEqual(rows['Galaxy Tab Q']['already_exists']['name'], 'Samsung Galaxy Tab Q')
        self.assertFalse(rows['Pixel Z']['already_exists'])
        response = self.client.post(MISSING + 'resolve_catalog_matches/', {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['resolved'], 1)
        remaining = [row['vendor_device_name'] for row in self.client.get(MISSING).data['devices']]
        self.assertEqual(remaining, ['Pixel Z'])
        tab = Device.objects.get(name='Galaxy Tab Q')
        self.assertIn(tab.pk, self.compatible(product))
