"""TASK-091: an admin links one vendor device name to several catalog devices at once."""
from datetime import date

from django.test import TestCase

from apps.audit.models import AuditRecord
from apps.catalog.missing_devices import vendor_names
from apps.catalog.models import VendorDeviceMapping
from apps.devices.models import Device
from tests import test_missing_device_flow as flow

URL = '/api/v1/catalog/missing-devices/'


class MissingDeviceMultiLinkTests(TestCase):
    # The Missing Devices flow setup and helpers, without running that module's tests again here.
    ingest = flow.MissingDeviceFlowTests.ingest
    compatible = flow.MissingDeviceFlowTests.compatible
    source = flow.MissingDeviceFlowTests.source

    def setUp(self):
        flow.MissingDeviceFlowTests.setUp(self)
        self.second = Device.objects.create(name='Known Phone Plus', manufacturer=self.maker, device_type=self.phone,
            lifecycle_status='available', launch_date=date(2026, 1, 1))

    def link(self, *devices):
        row = next(item for item in self.client.get(URL).data['devices'] if item['vendor_device_name'] == 'Acme Phones 1 and 2')
        return row, self.client.post(URL + 'link_device/', {'mapping_id': row['id'],
            'device_ids': [str(device.pk) for device in devices]}, format='json')

    def test_one_name_maps_its_products_to_every_chosen_device(self):
        product = self.ingest(['Acme Phones 1 and 2'])
        row, response = self.link(self.known, self.second)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['products_matched'], 1)
        self.assertEqual(response.data['device_ids'], [str(self.known.pk), str(self.second.pk)])
        self.assertEqual(self.compatible(product), {self.known.pk, self.second.pk})
        mapping = VendorDeviceMapping.objects.get(pk=row['id'])
        self.assertEqual((mapping.device_id, mapping.additional_device_ids), (self.known.pk, [str(self.second.pk)]))
        mapped = self.client.get(URL, {'status': 'mapped'}).data['devices'][0]
        self.assertEqual([item['id'] for item in mapped['devices']], [str(self.known.pk), str(self.second.pk)])
        audit = AuditRecord.objects.filter(event_code='catalog.missing_device.resolved').latest('created_at')
        self.assertIn(str(self.second.pk), audit.event_description)

    def test_later_syncs_map_the_name_to_all_linked_devices(self):
        self.ingest(['Acme Phones 1 and 2'])
        self.link(self.known, self.second)
        self.assertEqual(vendor_names(self.vendor.pk)[0], {'acme phones 1 and 2': [str(self.known.pk), str(self.second.pk)]})
        later = self.ingest(['Acme Phones 1 and 2'], sku='MISS-9')
        self.assertEqual(self.compatible(later), {self.known.pk, self.second.pk})
        self.assertNotIn('MISSING_DEVICE_REVIEW', {error['code'] for error in self.source(later).review_errors})

    def test_undo_forgets_every_linked_device(self):
        self.ingest(['Acme Phones 1 and 2'])
        row, _ = self.link(self.known, self.second)
        self.client.post(URL + 'restore_device/', {'mapping_id': row['id']}, format='json')
        mapping = VendorDeviceMapping.objects.get(pk=row['id'])
        self.assertEqual((mapping.status, mapping.device_id, mapping.additional_device_ids), ('missing', None, []))

    def test_an_unknown_device_in_the_list_links_nothing(self):
        self.ingest(['Acme Phones 1 and 2'])
        row = self.client.get(URL).data['devices'][0]
        response = self.client.post(URL + 'link_device/', {'mapping_id': row['id'],
            'device_ids': [str(self.known.pk), '00000000-0000-0000-0000-000000000000']}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(VendorDeviceMapping.objects.get(pk=row['id']).status, 'missing')

    def test_a_removed_extra_device_is_left_out_of_later_syncs(self):
        self.ingest(['Acme Phones 1 and 2'])
        row, _ = self.link(self.known, self.second)
        VendorDeviceMapping.objects.filter(pk=row['id']).update(additional_device_ids=[str(self.second.pk), '00000000-0000-0000-0000-000000000001'])
        self.assertEqual(vendor_names(self.vendor.pk)[0]['acme phones 1 and 2'], [str(self.known.pk), str(self.second.pk)])
