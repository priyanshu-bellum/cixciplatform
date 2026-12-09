"""Company API keys are stored as a hash: the key works, is shown once and is never listed."""
import pytest
from rest_framework.test import APIClient

from apps.integration.models import CompanyAPIKey

pytestmark = pytest.mark.django_db

KEYS = "/api/v1/integration/api-keys/"


def test_key_is_returned_once_and_only_its_hash_is_stored(admin_client, buyer_company, buyer_user):
    created = admin_client.post(KEYS, {"company_scope_reference": str(buyer_company.id), "label": "Storefront"}, format="json")
    assert created.status_code == 201, created.data
    token = created.data["token"]
    assert token.startswith("cixci_key_") and created.data["token_prefix"] == token[:14]

    stored = CompanyAPIKey.objects.get(pk=created.data["id"])
    assert stored.token is None and stored.token_hash == CompanyAPIKey.hash_token(token)
    assert token not in str(stored.__dict__)

    listed = admin_client.get(KEYS)
    rows = listed.data.get("results", listed.data)
    assert rows[0]["token"] is None and rows[0]["token_prefix"] == token[:14] and token not in str(listed.data)
    assert admin_client.get(f"{KEYS}{stored.pk}/").data["token"] is None

    # The key still authenticates; a wrong or deactivated key does not.
    assert APIClient().get(KEYS, HTTP_X_API_KEY=token).status_code != 401
    assert APIClient().get(KEYS, HTTP_X_API_KEY=token[:-1] + ("0" if token[-1] != "0" else "1")).status_code == 401
    CompanyAPIKey.objects.filter(pk=stored.pk).update(is_active=False)
    assert APIClient().get(KEYS, HTTP_X_API_KEY=token).status_code == 401
