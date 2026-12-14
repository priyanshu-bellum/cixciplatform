"""TASK-093: the image proxy serves smaller WebP copies (?w=200|400|800), made once in the background."""
import io
import os
from unittest.mock import patch

import pytest
from django.test import Client
from PIL import Image

from apps.media.models import MediaAsset, Rendition
from apps.media.utils import media_short_url

pytestmark = pytest.mark.django_db


@pytest.fixture
def stored_image(settings, tmp_path, vendor_company):
    from django.core.cache import cache
    settings.MEDIA_ROOT = str(tmp_path)
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "renditions"}}
    cache.clear()
    key = f"{vendor_company.id}/product_image/original.png"
    os.makedirs(os.path.dirname(tmp_path / key), exist_ok=True)
    Image.new("RGBA", (1600, 1200), (11, 106, 176, 200)).save(tmp_path / key, "PNG")
    return MediaAsset.objects.create(asset_type="product_image", status="ready", owner_module="catalog",
        company_scope_reference=vendor_company.id, original_filename="original.png", file_extension=".png",
        mime_type="image/png", content_hash="rendition-test", storage_key=key, is_public=True)


def fetch(asset, width=None):
    url = media_short_url(asset.id) + (f"?w={width}" if width else "")
    response = Client().get(url)
    body = b"".join(response.streaming_content) if response.status_code == 200 else b""
    return response, body


@pytest.fixture
def inline():
    """Run the background copy at once, inside the request."""
    with patch("apps.media.renditions._run_later", side_effect=lambda function, *args: function(*args)):
        yield


def test_first_request_gets_the_original_briefly_cached_then_the_webp_copy(stored_image, inline, settings):
    response, body = fetch(stored_image, 400)
    assert response["Content-Type"] == "image/png" and "max-age=60" in response["Cache-Control"]
    rendition = Rendition.objects.get(asset=stored_image, rendition_type="webp_400")
    assert (rendition.width, rendition.height, rendition.mime_type) == (400, 300, "image/webp")
    response, body = fetch(stored_image, 400)
    assert response["Content-Type"] == "image/webp" and "max-age=86400" in response["Cache-Control"]
    picture = Image.open(io.BytesIO(body))
    assert picture.format == "WEBP" and picture.size == (400, 300) and picture.mode == "RGBA"   # transparency kept
    assert len(body) < os.path.getsize(os.path.join(settings.MEDIA_ROOT, stored_image.storage_key))


def test_original_without_a_width_is_unchanged(stored_image, inline):
    response, _ = fetch(stored_image)
    assert response["Content-Type"] == "image/png" and "max-age=3600" in response["Cache-Control"]
    assert not Rendition.objects.exists()


def test_an_unknown_width_serves_the_original_and_makes_nothing(stored_image, inline):
    response, _ = fetch(stored_image, 123)
    assert response["Content-Type"] == "image/png" and not Rendition.objects.exists()


def test_a_small_image_is_not_enlarged(stored_image, inline, settings):
    Image.new("RGB", (150, 100), "white").save(os.path.join(settings.MEDIA_ROOT, stored_image.storage_key), "PNG")
    fetch(stored_image, 400)
    rendition = Rendition.objects.get(asset=stored_image)
    assert (rendition.width, rendition.height) == (150, 100)


def test_the_copy_is_started_once_while_it_is_being_made(stored_image):
    calls = []
    with patch("apps.media.renditions._run_later", side_effect=lambda function, *args: calls.append(args)):
        fetch(stored_image, 200)
        fetch(stored_image, 200)
    assert len(calls) == 1


def test_an_unreadable_file_keeps_serving_the_original(stored_image, inline, settings):
    with open(os.path.join(settings.MEDIA_ROOT, stored_image.storage_key), "wb") as handle:
        handle.write(b"not an image")
    response, _ = fetch(stored_image, 800)
    assert response.status_code == 200 and not Rendition.objects.exists()
