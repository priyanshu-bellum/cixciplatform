"""What a buyer may see of the vendors behind its orders (TASK-052).

User decision 2026-12-08: a buyer user (panel or API key) must never see a vendor's
name. Buyers also never see vendor wholesale prices (catalog rule). Vendor IDs stay,
so a multi-vendor order's lines can still be matched to its shipments.
"""
import re
from decimal import Decimal, InvalidOperation

# Keys that carry vendor identity or vendor cost inside order lines, shipments and answers.
VENDOR_ONLY_KEYS = ('vendor_name', 'vendor_unit_price_snapshot', 'vendor_unit_price')
# Keys that carry the buyer's price inside order lines; a vendor never receives them.
BUYER_PRICE_KEYS = ('unit_price_snapshot', 'buyer_wholesale_price')
GENERIC_VENDOR = 'the vendor'


def hides_vendor_identity(user):
    """True for buyer-side callers; CIXCI admins and vendors see vendor names."""
    if user is None or getattr(user, 'is_cixci_admin', False):
        return False
    company = getattr(user, 'company', None) or getattr(getattr(user, 'entity', None), 'company', None)
    if company is None:
        return True
    return company.company_type not in ('vendor', 'cixci_internal')


def strip_vendor_keys(rows):
    """Remove vendor-only keys from a list of dicts (in place) and return it."""
    for row in rows or []:
        if isinstance(row, dict):
            for key in VENDOR_ONLY_KEYS:
                row.pop(key, None)
    return rows


def hides_buyer_price(user):
    """True for vendor callers.

    Client decision 2026-12-09: a vendor sees only its own Vendor Wholesale price on an
    order. The Buyer Wholesale price would show CIXCI's commission.
    """
    if user is None or getattr(user, 'is_cixci_admin', False):
        return False
    company = getattr(user, 'company', None) or getattr(getattr(user, 'entity', None), 'company', None)
    return company is not None and company.company_type == 'vendor'


def strip_buyer_price_keys(rows):
    """Copies of order-line dicts without the buyer's price; the line total becomes the vendor's own.

    A line with no vendor price recorded keeps no total at all.
    """
    cleaned = []
    for row in rows or []:
        if not isinstance(row, dict):
            cleaned.append(row)
            continue
        row = {key: value for key, value in row.items() if key not in BUYER_PRICE_KEYS}
        vendor_price = row.get('vendor_unit_price_snapshot')
        if vendor_price is None:
            vendor_price = row.get('vendor_wholesale_price')
        try:
            row['line_total'] = str((Decimal(str(vendor_price)) * int(row.get('quantity'))).quantize(Decimal('0.0001')))
        except (InvalidOperation, TypeError, ValueError):
            row.pop('line_total', None)
        cleaned.append(row)
    return cleaned


def scrub_vendor_name(text, name):
    """Replace a vendor's name inside free text (e.g. the vendor's own error message)."""
    if not text or not name or len(name.strip()) < 2:
        return text or ''
    return re.sub(re.escape(name.strip()), GENERIC_VENDOR, text, flags=re.IGNORECASE)
