"""TASK-095 / BR-INT-010: an issue an admin resolved does not come back on the next sync while the
vendor's value is the same; it comes back when the vendor changes that value."""
from copy import deepcopy

from django.db import transaction
from django.test import TestCase

from apps.integration.catalog_import import apply_resolutions, ingest_rows
from apps.integration.models import VendorCatalogItem, VendorCatalogSyncRun
from tests import test_missing_device_flow as flow


class ReviewResolutionSticksTests(TestCase):
    compatible = flow.MissingDeviceFlowTests.compatible

    def setUp(self):
        flow.MissingDeviceFlowTests.setUp(self)

    def sync(self, devices, stock=10, sku='STICK-1'):
        run = VendorCatalogSyncRun.objects.create(connection=self.connection, requested_by=self.admin,
            trigger='manual', config_version=self.connection.config_version)
        with transaction.atomic():
            ingest_rows(self.connection, run, [{'sku': sku, 'name': 'Sleeve ' + sku, 'brand': 'Feed Brand',
                'category': 'Phone Cases', 'msrp_cents': 3000, 'unit_price_cents': 500, 'launch_date': '2026-01-01',
                'stock': stock, 'compatible_devices': [{'name': name} for name in devices]}], self.admin)
        VendorCatalogSyncRun.objects.filter(pk=run.pk).update(status='completed')
        return VendorCatalogItem.objects.get(external_id__isnull=False, product__sku=sku)

    def codes(self, item):
        return {issue['code'] for issue in item.review_errors}

    def resolve(self, item):
        response = self.client.post(f'/api/v1/catalog/products/{item.product_id}/resolve-review/', {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        item.refresh_from_db()
        return item

    def test_a_resolved_issue_stays_resolved_while_the_vendor_value_is_the_same(self):
        item = self.sync(['Known Phone', 'Acme ProBook 14'])
        self.assertTrue(item.review_required)
        self.assertIn('MISSING_DEVICE_REVIEW', self.codes(item))
        item = self.resolve(item)
        self.assertFalse(item.review_required)
        self.assertIn('MISSING_DEVICE_REVIEW|compatibility_declaration', item.resolved_review)
        later = self.sync(['Known Phone', 'Acme ProBook 14'], stock=3)      # stock changed: the row is processed again
        self.assertFalse(later.review_required, later.review_errors)

    def test_the_issue_returns_when_the_vendor_changes_that_value(self):
        self.resolve(self.sync(['Known Phone', 'Acme ProBook 14']))
        changed = self.sync(['Known Phone', 'Acme ProBook 15'])
        self.assertTrue(changed.review_required)
        self.assertIn('MISSING_DEVICE_REVIEW', self.codes(changed))
        self.assertNotIn('MISSING_DEVICE_REVIEW|compatibility_declaration', changed.resolved_review)

    def test_identity_problems_are_never_hidden_by_a_resolution(self):
        issue = {'code': 'SKU_CHANGE_REQUIRES_REVIEW', 'field': 'sku'}
        held, _ = apply_resolutions([issue], {'SKU_CHANGE_REQUIRES_REVIEW|sku': None}, {'sku': 'X'}, 'id-1')
        self.assertEqual([row['code'] for row in held], ['SKU_CHANGE_REQUIRES_REVIEW'])

    def test_a_resolution_from_before_this_change_is_accepted_once(self):
        issue = {'code': 'MISSING_DEVICE_REVIEW', 'field': 'compatibility_declaration'}
        held, resolved = apply_resolutions([deepcopy(issue)], {'MISSING_DEVICE_REVIEW|compatibility_declaration': None},
                                           {'compatibility_declaration': 'Acme ProBook 14'}, 'id-1')
        self.assertEqual(held, [])
        self.assertIsNotNone(resolved['MISSING_DEVICE_REVIEW|compatibility_declaration'])   # now bound to the value

    def test_backfill_reads_earlier_resolutions_from_the_audit_log(self):
        import importlib
        from django.apps import apps
        item = self.resolve(self.sync(['Known Phone', 'Acme ProBook 14']))
        VendorCatalogItem.objects.filter(pk=item.pk).update(resolved_review={})
        importlib.import_module('apps.integration.migrations.0017_vendor_item_resolved_review').backfill(apps, None)
        item.refresh_from_db()
        self.assertIn('MISSING_DEVICE_REVIEW|compatibility_declaration', item.resolved_review)
        self.assertFalse(self.sync(['Known Phone', 'Acme ProBook 14'], stock=1).review_required)
