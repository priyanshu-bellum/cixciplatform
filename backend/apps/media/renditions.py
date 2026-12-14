"""Smaller WebP copies of product images for cards, lists and thumbnails (TASK-093).

The image proxy serves /api/img/<code>?w=200|400|800. A copy is made the first time a size is
asked for, in the background, while that first request gets the original; every later request
gets the WebP copy. The original file is never changed. Copies are Rendition rows, so deleting a
product's images (purge_vendor_products) removes them too.

Copies are made by a small thread pool inside the web process that serves the proxy, not by
Celery: the copy is then written to exactly the storage the proxy reads from.
"""
import io
import logging
from concurrent.futures import ThreadPoolExecutor

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

logger = logging.getLogger(__name__)

WIDTHS = (200, 400, 800)
QUALITY = 80


def rendition_type(width):
    return f"webp_{width}"


def ready_rendition(asset_id, width):
    from .models import Rendition
    return (Rendition.objects.filter(asset_id=asset_id, rendition_type=rendition_type(width), is_ready=True)
            .only("storage_key", "mime_type").first())


_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="rendition")


def _run_later(function, *args):
    _POOL.submit(function, *args)


def _make_in_background(asset_id, width):
    from django.db import connection
    from .models import MediaAsset
    try:
        asset = MediaAsset.objects.filter(pk=asset_id, status="ready").first()
        if asset is not None:
            make(asset, width)
    except Exception:
        # A file that cannot be read or decoded keeps being served as the original.
        logger.warning("Rendition %s/%s failed", asset_id, width, exc_info=True)
    finally:
        connection.close()   # this thread's own database connection


def request_rendition(asset_id, width):
    """Start the copy once (not again while one runs, or for 10 minutes after one failed)."""
    if not cache.add(f"rendition-requested:{asset_id}:{width}", 1, 600):
        return
    _run_later(_make_in_background, asset_id, width)


def make(asset, width):
    """Write the WebP copy of one asset at one width. Returns the Rendition, or None."""
    from PIL import Image, ImageOps
    from .models import Rendition
    if width not in WIDTHS or not asset.storage_key:
        return None
    existing = ready_rendition(asset.pk, width)
    if existing:
        return existing
    with default_storage.open(asset.storage_key, "rb") as handle:
        image = Image.open(handle)
        image.load()
    image = ImageOps.exif_transpose(image)
    if image.width > width:
        image.thumbnail((width, width * 4), Image.LANCZOS)   # width decides; very tall images are capped
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "A" in image.getbands() or image.mode == "P" else "RGB")
    buffer = io.BytesIO()
    image.save(buffer, "WEBP", quality=QUALITY, method=4)
    key = f"renditions/{asset.pk}/{rendition_type(width)}.webp"
    if default_storage.exists(key):
        default_storage.delete(key)
    stored = default_storage.save(key, ContentFile(buffer.getvalue()))
    rendition, _ = Rendition.objects.update_or_create(asset=asset, rendition_type=rendition_type(width), defaults={
        "storage_key": stored, "width": image.width, "height": image.height,
        "file_size_bytes": buffer.tell(), "mime_type": "image/webp", "is_ready": True})
    return rendition
