"""TASK-102 (user, 2026-12-18): what an admin fixes in Vendor Audit (device mapping, name, review resolved,
activated) stays fixed: the next syncs, with the same feed, a stock change or a price change, do not put the
product back under review or out of Active (BR-INT-010, BR-INT-011)."""
from decimal import Decimal

from django.db import transaction
from django.test import TestCase

from apps.catalog.models import Brand, Product, VendorBrandRelationship, VendorCategoryMapping
from apps.integration.catalog_import import ingest_rows
from apps.integration.models import VendorCatalogItem, VendorCatalogSyncRun
from tests import test_missing_device_flow as flow

BASE = '/api/v1/catalog/products/'


class VendorAuditFixSurvivesSyncTests(TestCase):
    compatible = flow.MissingDeviceFlowTests.compatible

    def setUp(self):
        flow.MissingDeviceFlowTests.setUp(self)
        brand = Brand.objects.create(name='Feed Brand')
        VendorBrandRelationship.objects.create(vendor_company=self.vendor, brand=brand, relationship_type='owned',
                                               approved_by=self.admin)
        VendorCategoryMapping.objects.create(vendor_company_reference=self.vendor.pk, company_scope_reference=self.vendor.pk, vendor_category='Phone Cases',
                                             cixci_category='Cases', status='active')

    def sync(self, trigger='scheduled', **changes):
        row = {'sku': 'FIX-1', 'name': 'sleeve fix-1 for acme', 'brand': 'Feed Brand', 'category': 'Phone Cases',
               'msrp_cents': 3000, 'unit_price_cents': 500, 'launch_date': '2026-01-01', 'quantity_available': 10,
               'updated_at': '2026-12-17T00:00:00Z',
               'compatible_devices': [{'name': 'Known Phone'}, {'name': 'Acme ProBook 14'}], **changes}
        run = VendorCatalogSyncRun.objects.create(connection=self.connection, requested_by=self.admin, trigger=trigger,
                                                  config_version=self.connection.config_version)
        with transaction.atomic():
            ingest_rows(self.connection, run, [row], self.admin)
        VendorCatalogSyncRun.objects.filter(pk=run.pk).update(status='completed')
        return VendorCatalogItem.objects.get(product__sku='FIX-1'), Product.objects.get(sku='FIX-1')

    def post(self, path, body):
        response = self.client.post(path, body, format='json')
        self.assertIn(response.status_code, (200, 201), response.data)
        return response.data

    def test_an_admin_fix_in_vendor_audit_survives_the_next_syncs(self):
        source, product = self.sync(trigger='manual')
        self.assertTrue(source.review_required, 'the unknown device name holds the row for review')

        # The admin's Vendor Audit work: map the devices, correct the name, resolve the review, activate.
        self.post(f'{BASE}{product.pk}/map-devices/', {'device_ids': [str(self.known.pk)]})
        self.post(f'{BASE}{product.pk}/audit-set-name/', {'name': 'Fix Sleeve for Known Phone'})
        self.post(f'{BASE}{product.pk}/resolve-review/', {})
        if Product.objects.get(pk=product.pk).status == 'draft':
            self.post(f'{BASE}bulk-activate/', {'product_ids': [str(product.pk)]})
        source.refresh_from_db(); product.refresh_from_db()
        self.assertFalse(source.review_required, source.review_errors)
        self.assertEqual(product.status, 'active')
        fixed_devices = self.compatible(product)
        # A live product has its image (without one, Out of Stock never returns to Active by itself).
        from tests.assortment import give_ready_image
        give_ready_image(product)

        for label, changes in (('same feed', {}),
                               ('stock change', {'quantity_available': 4, 'updated_at': '2026-12-18T00:00:00Z'}),
                               ('price change', {'unit_price_cents': 550, 'quantity_available': 6}),
                               ('out of stock and back', {'quantity_available': 0}),
                               ('back in stock', {'quantity_available': 8})):
            with self.subTest(label):
                source, product = self.sync(**changes)
                self.assertFalse(source.review_required, f'{label}: {source.review_errors}')
                self.assertEqual(product.name, 'Fix Sleeve for Known Phone')
                self.assertEqual(self.compatible(product), fixed_devices)
                expected = 'out_of_stock' if changes.get('quantity_available') == 0 else 'active'
                self.assertEqual(product.status, expected, label)
                if 'quantity_available' in changes:
                    self.assertEqual(product.inventory_level, changes['quantity_available'])
                self.assertEqual(product.vendor_wholesale_price_amount, Decimal(changes.get('unit_price_cents', 500)) / 100)
