"""TASK-074: Vendor Audit filters list every product that reads as having no image or no
device, also while the product is under review or its image is still processing."""
from apps.catalog.models import Product
from apps.integration.models import VendorCatalogItem
from apps.media.models import MediaAsset
from tests.assortment import give_ready_image
from tests.test_products_without_image_draft import IMAGE
from tests.test_vendor_audit_followups import BASE, FeedTestCase


class VendorAuditFilterGapTests(FeedTestCase):
    def case(self, sku, **changes):
        return self.row(sku, category='Phone Cases', **changes)

    def listed(self, audit_status):
        response = self.client.get(BASE + 'vendor-audit/', {'vendor': str(self.vendor.pk), 'audit_status': audit_status})
        self.assertEqual(response.status_code, 200, response.data)
        return {row['sku']: row for row in response.data['results']}

    def test_image_still_processing_is_listed_under_no_image(self):
        self.ingest([self.case('PROC-1', image_urls=IMAGE), self.case('READY-1', image_urls=IMAGE)])
        give_ready_image(Product.objects.get(sku='READY-1'))
        asset = give_ready_image(Product.objects.get(sku='PROC-1'))
        MediaAsset.objects.filter(pk=asset.pk).update(status='processing')
        no_image = self.listed('no_image')
        self.assertIn('PROC-1', no_image)
        self.assertNotIn('READY-1', no_image)
        self.assertFalse(no_image['PROC-1']['has_image'])

    def test_product_under_review_without_devices_is_listed_under_no_devices(self):
        self.ingest([self.case('REV-1', image_urls=IMAGE)])
        product = Product.objects.get(sku='REV-1')
        Product.objects.filter(pk=product.pk).update(compatibility_mode='direct_device')
        VendorCatalogItem.objects.filter(product=product).update(review_required=True)
        self.assertEqual(self.listed('review')['REV-1']['audit_status'], 'review')
        self.assertIn('REV-1', self.listed('no_devices'))
