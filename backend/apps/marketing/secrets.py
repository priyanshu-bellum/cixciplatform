"""Encrypted values of the studio: provider keys and each buyer's publishing profile key.
Uses the platform key ring (VENDOR_CATALOG_ENCRYPTION_KEYS), as the other integrations do."""


def seal(value):
    from apps.integration.catalog_secrets import key_ring
    return key_ring().encrypt(value.encode()).decode()


def unseal(value):
    if not value:
        return ""
    from apps.integration.catalog_secrets import key_ring
    from cryptography.fernet import InvalidToken
    from django.core.exceptions import ValidationError
    try:
        return key_ring().decrypt(value.encode()).decode()
    except (InvalidToken, ValidationError, UnicodeError):
        return ""


def stored_settings():
    from .models import StudioSettings
    return StudioSettings.objects.filter(pk=1).first()


def hint(value):
    """Last four characters, so an admin can tell which key is saved."""
    return value[-4:] if len(value) >= 12 else ""
