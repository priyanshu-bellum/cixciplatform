"""Product facts a post may use (BR-MKT-002, BR-MKT-003).

Only products the buyer entity has added and that are still Active can be promoted. Facts are the
product's name, brand, category, color, description, MSRP and the buyer's devices it was added
for. Vendor names, wholesale prices, commissions and stock are never read here.
"""
from apps.catalog.models import BuyerProductExportDate, Product
from apps.media.readiness import BUYER_IMAGE_MIMES
from apps.media.utils import media_short_url


def added_rows(entity):
    return BuyerProductExportDate.objects.filter(
        company_scope_reference=entity.company_id, buyer_entity_reference=entity.id)


def eligible_products(entity):
    return Product.objects.filter(id__in=added_rows(entity).values_list("product_id", flat=True), status="active")


def product_images(product_ids):
    """{product_id: [asset, ...]} of ready, approved images in a buyer format, primary first."""
    from apps.media.models import MediaAsset
    primary = dict(Product.objects.filter(id__in=product_ids).values_list("id", "primary_image_reference"))
    found = {}
    assets = MediaAsset.objects.filter(owner_record_id__in=product_ids, status="ready", review_status="approved",
                                       mime_type__in=BUYER_IMAGE_MIMES).order_by("display_order", "created_at")
    for asset in assets:
        found.setdefault(asset.owner_record_id, []).append(asset)
    for product_id, rows in found.items():
        rows.sort(key=lambda asset: asset.id != primary.get(product_id))
    return found


def device_names(entity, product_ids):
    """{product_id: [device name, ...]}: the buyer's devices each product was added for."""
    from apps.devices.models import Device
    pairs = list(added_rows(entity).filter(product_id__in=product_ids, device_reference__isnull=False)
                 .values_list("product_id", "device_reference"))
    names = dict(Device.objects.filter(id__in={device for _, device in pairs}).values_list("id", "name"))
    result = {}
    for product_id, device_id in pairs:
        if device_id in names:
            result.setdefault(product_id, []).append(names[device_id])
    return {product_id: sorted(set(values)) for product_id, values in result.items()}


def _money(value):
    return f"{value:.2f}" if value is not None and value > 0 else None


def describe(entity, products):
    """Rows for the studio: public facts and images only."""
    products = list(products)
    ids = [product.id for product in products]
    images, devices = product_images(ids), device_names(entity, ids)
    return [{
        "id": str(product.id), "name": product.name, "sku": product.sku, "brand": product.brand or "",
        "category": product.product_category or "", "color": product.color or "",
        "short_description": (product.short_description or "")[:600],
        "msrp": _money(product.msrp),
        "devices": devices.get(product.id, []),
        "images": [{"asset_id": str(asset.id), "url": media_short_url(asset.id), "width": asset.width, "height": asset.height}
                   for asset in images.get(product.id, [])],
    } for product in products]


def snapshot(entity, product_ids):
    """Facts kept with a post, compared again before it is published."""
    rows = describe(entity, eligible_products(entity).filter(id__in=product_ids).order_by("name"))
    return {"products": [{key: row[key] for key in ("id", "name", "sku", "brand", "category", "color", "msrp", "devices")}
                         for row in rows]}
