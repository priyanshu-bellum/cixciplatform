"""TASK-048: an order whose ZIP belongs to another state is refused at intake, not by the vendor later."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.routing.models import Order
from apps.routing.us_zip import state_zip_errors, zip_states
from tests.test_accepted_order_purchase_lines import exported_product

pytestmark = pytest.mark.django_db


def test_zip_prefixes_and_shared_zips():
    assert zip_states('20176') == {'VA'} and zip_states('20176-1234') == {'VA'}
    assert zip_states('05401') == {'VT'} and zip_states('78701') == {'TX'} and zip_states('00901') == {'PR'}
    assert zip_states('42223') == {'KY', 'TN'} and zip_states('06390') == {'CT', 'NY'}
    assert zip_states('abcde') == set()
    assert state_zip_errors('Vermont', '20176') == {'zip_code': ['Zip code 20176 is in VA, not VT.']}
    assert state_zip_errors('virginia', '20176') == {} and state_zip_errors('VA', '20176') == {}
    assert state_zip_errors('TN', '42223') == {} and state_zip_errors('AE', '09012') == {}
    assert 'Unknown US state' in state_zip_errors('Texs', '78701')['state'][0]


def order_body(sku, number, **shipping):
    return {"first_name": "Richard", "last_name": "Houston", "address1": "585 Kalmia Sq", "city": "Leesburg",
            "state": "Virginia", "zip_code": "20176", "buyer_order_number": number,
            "order_date_time": (timezone.now() - timedelta(days=3)).isoformat(),
            "order_lines": [{"sku": sku, "quantity": 1}], **shipping}


def test_intake_refuses_a_zip_from_another_state(settings, buyer_client, buyer_user, buyer_company, vendor_company):
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    product = exported_product(buyer_user, buyer_company, vendor_company, "ZIP-SKU-1", "810000000077")
    refused = buyer_client.post("/api/v1/routing/orders/", order_body(product.sku, "ZIP-1", state="Vermont"), format="json")
    assert refused.status_code == 400 and "20176 is in VA, not VT" in str(refused.data)
    assert not Order.objects.filter(buyer_order_number_reference="ZIP-1").exists()
    unknown = buyer_client.post("/api/v1/routing/orders/", order_body(product.sku, "ZIP-2", state="Vermontt"), format="json")
    assert unknown.status_code == 400 and "Unknown US state" in str(unknown.data)
    accepted = buyer_client.post("/api/v1/routing/orders/", order_body(product.sku, "ZIP-3"), format="json")
    assert accepted.status_code == 201, accepted.data
