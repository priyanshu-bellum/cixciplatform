"""TASK-068 (BR-MED-002): a product without an image starts as a Draft, a CIXCI admin may
activate it anyway, and Vendor Audit lists it under both Draft and No Image."""
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command

from apps.audit.models import AuditRecord
from apps.catalog.api import ProductDetailSerializer
from apps.catalog.models import Product
from apps.catalog.vendor_audit import sync_single_product
from apps.tenant.models import CompanyEntity, User
from tests.assortment import give_ready_image
from tests.test_vendor_audit_followups import BASE, FeedTestCase as FeedBase

IMAGE = ['https://supplier.example/case.jpg']


class ProductsWithoutImageTests(FeedBase):
    def case(self, sku, **changes):
        return self.row(sku, category='Phone Cases', **changes)

    def listed(self, audit_status):
        response = self.client.get(BASE + 'vendor-audit/', {'vendor': str(self.vendor.pk), 'audit_status': audit_status})
        self.assertEqual(response.status_code, 200, response.data)
        return {row['sku']: row for row in response.data['results']}

    def test_row_without_an_image_creates_a_draft_listed_under_draft_and_no_image(self):
        self.ingest([self.case('NOIMG-1'), self.case('IMG-1', image_urls=IMAGE)])
        product = Product.objects.get(sku='NOIMG-1')
        self.assertEqual((product.status, product.selling_status), ('draft', 'not_for_sale'))
        self.assertIn(('NO_VENDOR_IMAGE', 'images'), self.codes('NOIMG-1'))
        # A row that lists an image is not held; its images are stored after the product is created.
        self.assertEqual(Product.objects.get(sku='IMG-1').status, 'active')
        self.assertNotIn(('NO_VENDOR_IMAGE', 'images'), self.codes('IMG-1'))
        self.assertEqual(set(self.listed('draft')), {'NOIMG-1'})
        no_image = self.listed('no_image')
        self.assertEqual(set(no_image), {'NOIMG-1', 'IMG-1'})
        self.assertEqual((no_image['NOIMG-1']['status'], no_image['NOIMG-1']['has_image']), ('draft', False))

    def test_new_product_whose_images_cannot_be_stored_becomes_a_draft(self):
        with self.stored_images(), patch('apps.integration.catalog_media.download_vendor_image', side_effect=ValueError('unreachable')):
            sync_single_product(self.connection, self.case('FAIL-1', image_urls=IMAGE), self.admin)
        failed = Product.objects.get(sku='FAIL-1')
        self.assertEqual((failed.status, failed.selling_status, failed.primary_image_reference), ('draft', 'not_for_sale', None))
        self.assertTrue(AuditRecord.objects.filter(event_code='catalog.product.drafted_without_image', source_record_id=failed.pk,
                                                   company_scope_reference=self.vendor.pk).exists())
        with self.stored_images():
            sync_single_product(self.connection, self.case('OK-1', image_urls=IMAGE), self.admin)
        stored = Product.objects.get(sku='OK-1')
        self.assertEqual(stored.status, 'active')
        self.assertIsNotNone(stored.primary_image_reference)
        self.assertFalse(AuditRecord.objects.filter(event_code='catalog.product.drafted_without_image', source_record_id=stored.pk).exists())

    def test_admin_may_activate_without_an_image_and_later_syncs_keep_it_active(self):
        self.ingest([self.case('NOIMG-2')])
        product = Product.objects.get(sku='NOIMG-2')
        activated = self.client.post(BASE + 'bulk-activate/', {'product_ids': [str(product.pk)]}, format='json')
        self.assertEqual((activated.status_code, activated.data['updated']), (200, 1), activated.data)
        product.refresh_from_db()
        self.assertEqual((product.status, product.selling_status, product.primary_image_reference), ('active', 'for_sale', None))
        self.assertTrue(AuditRecord.objects.filter(event_code='catalog.product.activated_without_image', source_record_id=product.pk,
                                                   actor_reference=self.admin.pk).exists())
        # The same row again, and a changed one, on a failing image host: the admin's decision stands.
        with patch('apps.integration.catalog_media.download_vendor_image', side_effect=ValueError('unreachable')):
            sync_single_product(self.connection, self.case('NOIMG-2', quantity_available=9, image_urls=IMAGE), self.admin)
        product.refresh_from_db()
        self.assertEqual((product.status, product.inventory_level), ('active', 9))
        # It is still listed under No Image, no longer under Draft.
        self.assertIn('NOIMG-2', self.listed('no_image'))
        self.assertNotIn('NOIMG-2', self.listed('draft'))

    def test_draft_held_only_for_its_image_activates_when_the_image_is_stored(self):
        from apps.integration.catalog_sync import _process_deferred_images
        self.ingest([self.case('LATE-1')])
        with patch('apps.integration.catalog_media.download_vendor_image', side_effect=ValueError('unreachable')):
            sync_single_product(self.connection, self.case('LATE-2', image_urls=IMAGE), self.admin)
        self.assertEqual(set(Product.objects.filter(sku__startswith='LATE-').values_list('status', flat=True)), {'draft'})
        with self.stored_images():
            # The vendor adds an image to the first row; the hourly retry stores the second one's.
            sync_single_product(self.connection, self.case('LATE-1', image_urls=IMAGE), self.admin)
            late = Product.objects.get(sku='LATE-2')
            _process_deferred_images([(late.pk, IMAGE, self.vendor.pk, None)], top_up=True)
        for sku in ('LATE-1', 'LATE-2'):
            product = Product.objects.get(sku=sku)
            self.assertEqual((sku, product.status, product.selling_status), (sku, 'active', 'for_sale'))
            self.assertIsNotNone(product.primary_image_reference)
            self.assertTrue(AuditRecord.objects.filter(event_code='catalog.product.activated_with_image', source_record_id=product.pk).exists())
            self.assertFalse({'NO_VENDOR_IMAGE', 'MEDIA_REVIEW_REQUIRED'} & {code for code, _ in self.codes(sku)})

    def test_draft_with_another_hold_or_an_admin_decision_is_not_activated_by_an_image(self):
        # SPK needs a compatibility answer as well: the image alone does not activate it.
        self.ingest([self.row('HOLD-1')])
        with self.stored_images():
            sync_single_product(self.connection, self.row('HOLD-1', image_urls=IMAGE), self.admin)
        held = Product.objects.get(sku='HOLD-1')
        self.assertEqual(held.status, 'draft')
        self.assertIsNotNone(held.primary_image_reference)
        # An admin activated the product and later made it a Draft again: an image does not undo that.
        self.ingest([self.case('ADMIN-1')])
        product = Product.objects.get(sku='ADMIN-1')
        self.client.post(BASE + 'bulk-activate/', {'product_ids': [str(product.pk)]}, format='json')
        Product.objects.filter(pk=product.pk).update(status='draft', selling_status='not_for_sale')
        with self.stored_images():
            sync_single_product(self.connection, self.case('ADMIN-1', image_urls=IMAGE), self.admin)
        product.refresh_from_db()
        self.assertEqual(product.status, 'draft')
        self.assertIsNotNone(product.primary_image_reference)

    def test_activation_with_an_image_is_not_recorded_as_an_exception(self):
        self.ingest([self.case('NOIMG-3')])
        product = Product.objects.get(sku='NOIMG-3')
        give_ready_image(product)
        self.client.post(BASE + 'bulk-activate/', {'product_ids': [str(product.pk)]}, format='json')
        product.refresh_from_db()
        self.assertEqual(product.status, 'active')
        self.assertFalse(AuditRecord.objects.filter(event_code='catalog.product.activated_without_image', source_record_id=product.pk).exists())

    def test_vendor_user_still_cannot_activate_without_an_image(self):
        self.ingest([self.case('NOIMG-4')])
        product = Product.objects.get(sku='NOIMG-4')
        vendor_user = User.objects.create_user(email='vendor-noimg@cixci.test', password='test-only',
                                               entity=CompanyEntity.objects.filter(company=self.vendor).first())
        serializer = ProductDetailSerializer(product, data={'status': 'active'}, partial=True,
                                             context={'request': SimpleNamespace(user=vendor_user)})
        self.assertFalse(serializer.is_valid())
        self.assertIn('status', serializer.errors)

    def test_backfill_command_lists_by_default_and_skips_admin_activated_products(self):
        self.ingest([self.case('OLD-1', image_urls=IMAGE), self.case('OLD-2'), self.case('OLD-3', image_urls=IMAGE)])
        kept = Product.objects.get(sku='OLD-2')
        self.client.post(BASE + 'bulk-activate/', {'product_ids': [str(kept.pk)]}, format='json')
        give_ready_image(Product.objects.get(sku='OLD-3'))
        out = StringIO()
        call_command('draft_products_without_image', stdout=out)
        self.assertIn('1 Active product(s) without an image. Dry run', out.getvalue())
        self.assertEqual(Product.objects.get(sku='OLD-1').status, 'active')
        call_command('draft_products_without_image', '--apply', stdout=StringIO())
        self.assertEqual({row.sku: row.status for row in Product.objects.filter(sku__startswith='OLD-')},
                         {'OLD-1': 'draft', 'OLD-2': 'active', 'OLD-3': 'active'})
        self.assertTrue(AuditRecord.objects.filter(event_code='catalog.product.drafted_without_image',
                                                   source_record_id=Product.objects.get(sku='OLD-1').pk).exists())
