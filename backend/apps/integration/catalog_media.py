"""Vendor catalog image processing — downloads vendor images and creates MediaAssets.

Vendor API images bypass the strict PNG-transparency rule (Rule §11) because
vendors control their own image format.  The asset is stored as-is (JPEG/PNG)
and marked vendor_sourced so downstream rules can distinguish the origin.
"""
import hashlib
import os
import uuid
import urllib.request
import urllib.parse
import logging

from django.conf import settings

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB
DOWNLOAD_TIMEOUT = 15
ALLOWED_MIMES = {"image/jpeg", "image/png", "image/webp"}
MIME_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def _sniff_mime(head: bytes) -> str:
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[:4] == b"RIFF" and len(head) >= 12 and head[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def download_vendor_image(url, timeout=DOWNLOAD_TIMEOUT):
    """Download image from vendor URL.

    Returns (data, filename, mime_type) or raises on failure.
    """
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme not in ("https", "http"):
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme}")

    filename = os.path.basename(parsed.path) or "vendor_image"
    if "?" in filename:
        filename = filename.split("?")[0]

    req = urllib.request.Request(url, headers={"User-Agent": "CIXCI-VendorCatalog/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(MAX_IMAGE_BYTES + 1)

    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"Image exceeds {MAX_IMAGE_BYTES // (1024*1024)} MB limit")

    mime = _sniff_mime(data[:16])
    if mime not in ALLOWED_MIMES:
        raise ValueError(f"Unsupported image format: {mime}")

    ext = MIME_EXT.get(mime, os.path.splitext(filename)[1] or ".jpg")
    if not filename.lower().endswith(ext):
        filename = os.path.splitext(filename)[0] + ext

    return data, filename, mime


DOWNLOAD_WORKERS = 8


def image_candidates(image_urls):
    """Every image URL the vendor lists for a product, in feed order, each once."""
    urls = [url.strip() for url in (image_urls or []) if isinstance(url, str) and url.strip()]
    return list(dict.fromkeys(urls))


def stored_source_urls(product_ids):
    """{product id: feed URLs already stored as that product's images}."""
    from apps.media.models import MediaAsset

    stored = {}
    rows = MediaAsset.objects.filter(owner_record_id__in=list(product_ids)).values_list("owner_record_id", "source_urls")
    for product_id, urls in rows:
        stored.setdefault(product_id, set()).update(url for url in (urls or []) if isinstance(url, str))
    return stored


def urls_to_fetch(product, image_urls, stored=None):
    """The feed URLs still to download for this product.

    A product without a primary image (or whose primary file is lost) is tried in
    full; otherwise only the URLs not stored yet, so a later sync adds the images
    the feed gained or that failed to download before.
    """
    urls = image_candidates(image_urls)
    if not product.primary_image_reference or primary_file_missing(product):
        return urls
    if stored is None:
        stored = stored_source_urls([product.id]).get(product.id, set())
    return [url for url in urls if url not in stored]


def prefetch_vendor_images(urls, workers=DOWNLOAD_WORKERS):
    """Download distinct URLs concurrently; network only, no database access.

    Returns {url: (data, filename, mime_type) or the raised Exception}.
    """
    from concurrent.futures import ThreadPoolExecutor

    urls = list(dict.fromkeys(urls))
    if not urls:
        return {}

    def fetch(url):
        try:
            return download_vendor_image(url)
        except Exception as exc:
            return exc

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(urls)))) as pool:
        return dict(zip(urls, pool.map(fetch, urls)))


def _cloud_storage():
    """Same switch the image proxy uses to decide where a stored file is read from."""
    return bool(getattr(settings, "USE_S3", False) or getattr(settings, "USE_GCS", False))


def file_is_stored(storage_key):
    if not storage_key:
        return False
    if _cloud_storage():
        from django.core.files.storage import default_storage
        return default_storage.exists(storage_key)
    return os.path.isfile(os.path.join(getattr(settings, "MEDIA_ROOT", "") or "", storage_key))


def store_file(storage_key, data):
    """Write image bytes where the proxy will read them. Returns the stored key, or '' on failure."""
    try:
        if _cloud_storage():
            from django.core.files.base import ContentFile
            from django.core.files.storage import default_storage
            return default_storage.save(storage_key, ContentFile(data))
        media_root = getattr(settings, "MEDIA_ROOT", "")
        if not media_root:
            return ""
        full_path = os.path.join(media_root, storage_key)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "wb") as dest:
            dest.write(data)
        return storage_key
    except Exception as exc:
        logger.warning("Failed to store vendor image %s: %s", storage_key, exc)
        return ""


def create_vendor_media_asset(product_id, image_url, vendor_company_id, actor_id, fetched=None):
    """Download a vendor image and create a MediaAsset linked to the product.

    ``fetched`` is an optional prefetch_vendor_images result for this URL.
    Returns the asset UUID on success, None on failure.
    """
    from apps.media.models import MediaAsset, AssetType, AssetStatus

    try:
        result = fetched.get(image_url) if fetched else None
        if isinstance(result, Exception):
            raise result
        data, filename, mime_type = result or download_vendor_image(image_url)
    except Exception as exc:
        logger.warning("Vendor image download failed for product %s: %s", product_id, exc)
        return None

    content_hash = hashlib.sha256(data).hexdigest()

    existing = MediaAsset.objects.filter(
        content_hash=content_hash,
        owner_record_id=product_id,
        company_scope_reference=vendor_company_id,
    ).first()
    if existing:
        # A record without its file shows a broken image; put the file back.
        if not file_is_stored(existing.storage_key):
            stored_key = store_file(existing.storage_key, data)
            if not stored_key:
                return None
            if stored_key != existing.storage_key:
                MediaAsset.objects.filter(pk=existing.pk).update(storage_key=stored_key)
        if image_url not in (existing.source_urls or []):
            # The same file under another feed URL: remember it, so it is not downloaded again.
            MediaAsset.objects.filter(pk=existing.pk).update(source_urls=[*(existing.source_urls or []), image_url])
        return existing.id

    asset_id = uuid.uuid4()
    ext = os.path.splitext(filename)[1] or ".jpg"
    storage_key = store_file(f"{vendor_company_id}/product_image/{asset_id}/{filename}", data)
    if not storage_key:
        # No asset is recorded for a file that was not stored; the retry picks it up.
        return None

    try:
        from PIL import Image
        from io import BytesIO
        img = Image.open(BytesIO(data))
        width, height = img.size
    except Exception:
        width, height = None, None

    MediaAsset.objects.create(
        id=asset_id,
        asset_type=AssetType.PRODUCT_IMAGE,
        status=AssetStatus.READY,
        review_status="approved",
        owner_module="catalog",
        owner_record_id=product_id,
        company_scope_reference=vendor_company_id,
        original_filename=filename,
        file_extension=ext,
        mime_type=mime_type,
        file_size_bytes=len(data),
        content_hash=content_hash,
        source_urls=[image_url],
        width=width,
        height=height,
        has_transparency=False,
        storage_key=storage_key,
        is_public=True,
        uploaded_by=actor_id,
    )
    return asset_id


def primary_file_missing(product):
    """True when the product's primary image record has no file (checked on local storage only).

    Cloud storage is not probed per product: that would be one network call for
    every product on every sync.
    """
    if _cloud_storage() or not product.primary_image_reference:
        return False
    from apps.media.models import MediaAsset
    key = MediaAsset.objects.filter(pk=product.primary_image_reference).values_list("storage_key", flat=True).first()
    return key is not None and not file_is_stored(key)


def process_vendor_product_images(product, image_urls, vendor_company_id, actor_id, fetched=None):
    """Store every image the vendor lists for a vendor-sourced product.

    The first stored image becomes the primary image of a product that has none
    (or whose primary file is lost). A product that already has its primary image
    only gains the feed images not stored yet; nothing is removed or reordered.
    Returns True when the product has a primary image afterwards.
    """
    from apps.media.models import MediaAsset
    from apps.media.utils import media_short_url

    if not image_urls or not isinstance(image_urls, list):
        return False

    needs_primary = not product.primary_image_reference or primary_file_missing(product)
    urls = urls_to_fetch(product, image_urls)
    if not urls:
        return bool(product.primary_image_reference)

    # An image the product already owned keeps its place (or its removal by an admin).
    owned_before = set(MediaAsset.objects.filter(owner_record_id=product.id).values_list("id", flat=True))
    references = list(product.media_references) if isinstance(product.media_references, list) else []
    first_id = None

    for url in urls:
        extra = {"fetched": fetched} if fetched else {}
        asset_id = create_vendor_media_asset(
            product.id, url, vendor_company_id, actor_id, **extra,
        )
        if not asset_id:
            continue
        if first_id is None:
            first_id = asset_id
        reference = media_short_url(asset_id)
        if (needs_primary or asset_id not in owned_before) and reference not in references:
            references.append(reference)

    primary_id = first_id if needs_primary else product.primary_image_reference
    if not primary_id:
        return False
    if primary_id != product.primary_image_reference or references != (product.media_references or []):
        product.primary_image_reference = primary_id
        product.media_references = references
        from apps.catalog.models import Product
        Product.objects.filter(pk=product.pk).update(
            primary_image_reference=primary_id,
            media_references=references,
        )
    return True
