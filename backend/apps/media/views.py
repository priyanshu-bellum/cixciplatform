"""
Media proxy view — serves images from local storage or redirects to cloud.

/api/img/<base62_code> → FileResponse (local) or 302 redirect (S3/GCS)
/api/img/<base62_code>?w=200|400|800 → the WebP copy at that width once it exists; the original
until then (the copy is made in the background, see renditions.py)

No authentication required (images load via <img> tags).
Browser caches the response for 1 hour.
"""
import mimetypes
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, HttpResponseRedirect, HttpResponseNotFound
from django.views import View
from django.utils.cache import patch_cache_control

from apps.media.models import MediaAsset
from apps.media.utils import b62_to_uuid


def _is_local_storage():
    return not getattr(settings, "USE_S3", False) and not getattr(settings, "USE_GCS", False)


class MediaProxyView(View):
    # Browser cache: an image for an hour (as before); a WebP copy for a day (it never changes);
    # the original sent while a copy is still being made only for a minute, so the copy shows soon.
    ORIGINAL_SECONDS, COPY_SECONDS, WAITING_SECONDS = 3600, 86400, 60

    def get(self, request, code):
        response, seconds = self._serve(request, code)
        if response.status_code < 400:
            patch_cache_control(response, public=True, max_age=seconds)
        return response

    def _serve(self, request, code):
        try:
            asset_id = b62_to_uuid(code)
        except (ValueError, IndexError):
            return HttpResponseNotFound("Invalid image code"), 0

        try:
            asset = MediaAsset.objects.only(
                "id", "status", "storage_key", "mime_type"
            ).get(id=asset_id)
        except MediaAsset.DoesNotExist:
            return HttpResponseNotFound("Asset not found"), 0

        if asset.status != "ready":
            return HttpResponseNotFound("Asset not available"), 0

        if not asset.storage_key:
            return HttpResponseNotFound("Asset has no storage reference"), 0

        storage_key, mime_type, seconds = asset.storage_key, asset.mime_type, self.ORIGINAL_SECONDS
        width = self._width(request)
        if width:
            from apps.media.renditions import ready_rendition, request_rendition
            rendition = ready_rendition(asset.pk, width)
            if rendition is not None:
                storage_key, mime_type, seconds = rendition.storage_key, rendition.mime_type, self.COPY_SECONDS
            else:
                request_rendition(asset.pk, width)
                seconds = self.WAITING_SECONDS

        if _is_local_storage():
            file_path = Path(settings.MEDIA_ROOT) / storage_key
            if not file_path.is_file():
                if storage_key == asset.storage_key:
                    return HttpResponseNotFound("File not found on disk"), 0
                file_path = Path(settings.MEDIA_ROOT) / asset.storage_key   # copy gone: the original
                mime_type, seconds = asset.mime_type, self.WAITING_SECONDS
                if not file_path.is_file():
                    return HttpResponseNotFound("File not found on disk"), 0
            content_type = mime_type or mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
            return FileResponse(open(file_path, "rb"), content_type=content_type), seconds

        media_url = getattr(settings, "MEDIA_URL", "/media/")
        return HttpResponseRedirect(f"{media_url}{storage_key}"), seconds

    @staticmethod
    def _width(request):
        from apps.media.renditions import WIDTHS
        try:
            width = int(request.GET.get("w", ""))
        except ValueError:
            return None
        return width if width in WIDTHS else None
