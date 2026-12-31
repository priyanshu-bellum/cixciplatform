"""Marketing Studio API (/api/v1/marketing/). Every buyer call passes access.studio_entity."""
import io
import json
import struct
import uuid
from datetime import timedelta

from django.db import transaction
from django.http import HttpResponse
from django.urls import path
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView

from . import access, captions, facts, publishing
from .http import ProviderError
from .models import (
    BrandProfile, GenerationRecord, Post, PostStatus, SocialAccount, SocialProfile, StudioAsset,
    StudioEntitlement, StudioSettings,
)

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_SIDE = 6000
IMAGE_FORMATS = {"JPEG": ("image/jpeg", ".jpg"), "PNG": ("image/png", ".png"), "WEBP": ("image/webp", ".webp")}
# Videos are made in the studio editor (H.264 MP4, no sound, up to 15 seconds). The limits leave
# room above that and stay inside what the networks take (developer assumption, ISSUE-027).
MAX_VIDEO_BYTES = 40 * 1024 * 1024
MAX_VIDEO_SECONDS = 60
MAX_VIDEO_SIDE = 1920
MAX_POST_IMAGES = 10
MAX_POST_PRODUCTS = 6


def _uuid(value, field):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({field: "Supply a valid ID."})


def _uuid_list(value, field, limit):
    if isinstance(value, str):
        try:
            value = json.loads(value or "[]")
        except ValueError:
            raise ValidationError({field: "Supply a list of IDs."})
    if not isinstance(value, list) or len(value) > limit:
        raise ValidationError({field: f"Supply up to {limit} IDs."})
    result = []
    for item in value:
        parsed = _uuid(item, field)
        if parsed not in result:
            result.append(parsed)
    return result


def _is_admin(user):
    from apps.tenant.maintenance import is_platform_admin
    return is_platform_admin(user)


def _brand(entity):
    brand, _ = BrandProfile.objects.get_or_create(
        buyer_entity_reference=entity.id,
        defaults={"company_scope_reference": entity.company_id, "brand_name": entity.company.display_name or entity.company.name})
    return brand


def _names(user_ids):
    from apps.tenant.models import User
    return {user.id: user.full_name for user in User.objects.filter(id__in={value for value in user_ids if value})}


# ── Status and CIXCI admin switches ───────────────────────────────────────────

class StatusView(APIView):
    """What the caller can do in the studio. Never 403, so the menu can decide what to show."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if _is_admin(user):
            return Response({"role": "admin", "available": False, "platform_enabled": access.platform_enabled()})
        entity = access.buyer_entity(user)
        if entity is None:
            return Response({"role": "other", "available": False, "reason": "Marketing Studio is for buyer accounts."})
        reason = access.closed_reason(entity)
        can = {code.rsplit(".", 1)[-1]: not reason and access.granted(user, code) for code in access.CAPABILITIES}
        if not reason and not can["view"]:
            reason = "You do not have permission to open Marketing Studio."
        return Response({
            "role": "buyer", "available": not reason, "reason": reason, "can": can,
            "ai_available": captions.ai_available(), "publishing_configured": publishing.provider.configured(),
            "networks": list(publishing.provider.NETWORKS),
            "company_name": entity.company.display_name or entity.company.name, "entity_name": entity.name,
        })


class AdminView(APIView):
    """CIXCI admin: the platform switch and each buyer company's entitlement."""
    permission_classes = [IsAuthenticated]

    def check_permissions(self, request):
        super().check_permissions(request)
        if not _is_admin(request.user):
            raise PermissionDenied("Marketing Studio access is managed by CIXCI System Admins.")

    def get(self, request):
        from apps.tenant.models import Company
        enabled = {row.company_reference: row for row in StudioEntitlement.objects.all()}
        buyers = []
        for company in Company.objects.filter(company_type="buyer").exclude(status__in=["archived", "retired"]).order_by("name"):
            row = enabled.get(company.id)
            buyers.append({"company_id": str(company.id), "name": company.name, "status": company.status,
                           "enabled": bool(row and row.is_enabled), "changed_at": row.changed_at if row else None})
        from django.conf import settings as django_settings
        from .secrets import stored_settings
        saved, active = stored_settings(), captions.config() or {}
        return Response({
            "platform_enabled": access.platform_enabled(), "buyers": buyers,
            "ai": {
                "available": bool(active), "provider": active.get("provider", ""), "model": active.get("model", ""),
                # What is saved here; the environment is the fallback and is never shown.
                "saved_provider": saved.llm_provider if saved else "", "saved_model": saved.llm_model if saved else "",
                "has_saved_key": bool(saved and saved.encrypted_llm_api_key), "key_hint": saved.llm_key_hint if saved else "",
                "environment_key": bool(getattr(django_settings, "MARKETING_LLM_API_KEY", "")),
                "providers": [{"value": name, "default_model": values["model"]} for name, values in captions.PROVIDERS.items()],
            },
            "publishing": {
                "provider": publishing.provider.NAME, "configured": publishing.provider.configured(),
                "has_saved_key": bool(saved and saved.encrypted_ayrshare_api_key), "key_hint": saved.ayrshare_key_hint if saved else "",
                "environment_key": bool(getattr(django_settings, "AYRSHARE_API_KEY", "")),
                "profiles": SocialProfile.objects.exclude(encrypted_profile_key="").count(),
            },
        })

    def put(self, request):
        """Save the caption model and the provider keys. A key is write-only: it is stored encrypted
        and never sent back; only its last four characters are kept to tell keys apart."""
        from django.core.exceptions import ValidationError as DjangoValidationError
        from .secrets import hint, seal
        data = request.data
        row, _ = StudioSettings.objects.get_or_create(pk=1)
        changed = []
        if "llm_provider" in data:
            provider = str(data["llm_provider"] or "").strip().lower()
            if provider and provider not in captions.PROVIDERS:
                raise ValidationError({"llm_provider": "Choose one of the listed providers."})
            if provider != row.llm_provider:
                row.llm_provider = provider
                changed.append("llm_provider")
        if "llm_model" in data:
            model = str(data["llm_model"] or "").strip()
            if len(model) > 80 or any(ord(char) <= 32 for char in model):
                raise ValidationError({"llm_model": "Enter the model name without spaces."})
            if model != row.llm_model:
                row.llm_model = model
                changed.append("llm_model")
        for field, stored, kept in (("llm_api_key", "encrypted_llm_api_key", "llm_key_hint"),
                                    ("ayrshare_api_key", "encrypted_ayrshare_api_key", "ayrshare_key_hint")):
            if data.get("clear_" + field) is True:
                if getattr(row, stored):
                    setattr(row, stored, "")
                    setattr(row, kept, "")
                    changed.append(field + ":removed")
                continue
            value = data.get(field)
            if value in (None, ""):
                continue
            value = str(value).strip()
            if not 12 <= len(value) <= 400 or any(ord(char) <= 32 for char in value):
                raise ValidationError({field: "This does not look like an API key."})
            try:
                setattr(row, stored, seal(value))
            except DjangoValidationError:
                raise ValidationError({field: "Keys cannot be stored on this environment: its encryption key is not set (VENDOR_CATALOG_ENCRYPTION_KEYS)."})
            setattr(row, kept, hint(value))
            changed.append(field + ":set")
        if changed:
            row.updated_by = request.user.id
            row.save()
            # What changed, never the values.
            access.audit("settings.updated", None, request.user.id, "StudioSettings", changed=changed,
                         llm_provider=row.llm_provider, llm_model=row.llm_model)
        return self.get(request)

    def patch(self, request):
        """Try the saved connection: {"target": "ai"} or {"target": "publishing"}."""
        target = request.data.get("target")
        try:
            if target == "ai":
                cfg = captions.config()
                if cfg is None:
                    return Response({"ok": False, "message": "No API key is set for the chosen provider."})
                captions._ask(cfg, {"goal": "Connection test.", "products": [{"name": "Test Case"}]})
                return Response({"ok": True, "message": f"{cfg['provider']} answered with model {cfg['model']}."})
            if target == "publishing":
                if not publishing.provider.configured():
                    return Response({"ok": False, "message": "No publishing API key is set."})
                publishing.provider.verify()
                return Response({"ok": True, "message": "The publishing service accepted the key."})
        except ProviderError as error:
            reason = {"AUTHENTICATION_FAILED": "The key was refused.", "ACCESS_DENIED": "The key is not allowed to do this.",
                      "RATE_LIMITED": "The service is busy; the key may still be fine. Try again in a minute.",
                      "NOT_FOUND": "The service did not know this model or address.",
                      "NETWORK_UNAVAILABLE": "The service could not be reached from this server."}.get(error.code, "The service refused the request.")
            return Response({"ok": False, "message": f"{reason} {error.message}".strip()})
        raise ValidationError({"target": "Choose ai or publishing."})

    def post(self, request):
        enabled = request.data.get("enabled")
        if not isinstance(enabled, bool):
            raise ValidationError({"enabled": "Supply true or false."})
        company_id = request.data.get("company_id")
        if company_id in (None, ""):
            settings_row, _ = StudioSettings.objects.get_or_create(pk=1)
            settings_row.is_enabled, settings_row.updated_by = enabled, request.user.id
            settings_row.save()
            access.audit("platform." + ("enabled" if enabled else "disabled"), None, request.user.id, "StudioSettings")
        else:
            from apps.tenant.models import Company
            company = Company.objects.filter(pk=_uuid(company_id, "company_id"), company_type="buyer").first()
            if company is None:
                raise ValidationError({"company_id": "Choose a buyer company."})
            row, _ = StudioEntitlement.objects.get_or_create(company_reference=company.id)
            row.is_enabled, row.changed_by = enabled, request.user.id
            row.save()
            from apps.audit.models import AuditRecord
            AuditRecord.objects.create(
                event_code="marketing.entitlement." + ("enabled" if enabled else "disabled"), status="success",
                actor_reference=request.user.id, company_scope_reference=company.id, source_module="marketing",
                source_record_type="StudioEntitlement", source_record_id=row.pk,
                event_description=json.dumps({"company": company.name, "enabled": enabled}))
        return self.get(request)


# ── Products and images ───────────────────────────────────────────────────────

class ProductViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    def list(self, request):
        entity = access.studio_entity(request)
        products = facts.eligible_products(entity).order_by("name")
        search = (request.query_params.get("search") or "").strip()
        if search:
            from django.db.models import Q
            products = products.filter(Q(name__icontains=search) | Q(sku__icontains=search) | Q(brand__icontains=search))
        ids = request.query_params.get("ids")
        if ids:
            products = products.filter(id__in=_uuid_list(ids.split(","), "ids", 50))
        try:
            page = max(1, int(request.query_params.get("page") or 1))
        except ValueError:
            page = 1
        size = 24
        return Response({"count": products.count(), "page": page, "page_size": size,
                         "results": facts.describe(entity, products[(page - 1) * size:page * size])})


class MediaView(APIView):
    """Image bytes for the editor canvas: a product image of an added product, or a studio image
    of this entity. Sent with the caller's login so the canvas can read the pixels."""
    permission_classes = [IsAuthenticated]

    def get(self, request, asset_id):
        from apps.media.models import MediaAsset
        from apps.shared_api import _read_stored_file
        entity = access.studio_entity(request)
        asset = MediaAsset.objects.filter(pk=asset_id, status="ready").first()
        if asset is None:
            raise NotFound("Image not found.")
        if asset.owner_module == "marketing":
            from django.db.models import Q
            allowed = StudioAsset.objects.filter(Q(media_asset=asset.pk) | Q(poster_asset=asset.pk), buyer_entity_reference=entity.id).exists()
        else:
            allowed = (asset.review_status == "approved" and asset.owner_record_id is not None
                       and facts.eligible_products(entity).filter(pk=asset.owner_record_id).exists())
        if not allowed:
            raise NotFound("Image not found.")
        data = _read_stored_file(asset.storage_key)
        if data is None:
            raise NotFound("The image file is missing.")
        response = HttpResponse(data, content_type=asset.mime_type or "application/octet-stream")
        response["Cache-Control"] = "private, max-age=3600"
        return response


def _read_image(upload):
    """(bytes, mime, extension, width, height) of an uploaded JPEG, PNG or WebP."""
    from PIL import Image
    if upload is None:
        raise ValidationError({"file": "Attach an image."})
    if upload.size > MAX_IMAGE_BYTES:
        raise ValidationError({"file": "The image is larger than 10 MB."})
    data = upload.read()
    try:
        Image.open(io.BytesIO(data)).verify()
        image = Image.open(io.BytesIO(data))
        kind, (width, height) = image.format, image.size
    except Exception:
        raise ValidationError({"file": "This file is not a readable image."})
    if kind not in IMAGE_FORMATS:
        raise ValidationError({"file": "Use a JPEG, PNG or WebP image."})
    if not (16 <= width <= MAX_SIDE and 16 <= height <= MAX_SIDE):
        raise ValidationError({"file": f"Images can be up to {MAX_SIDE} pixels on a side."})
    mime, extension = IMAGE_FORMATS[kind]
    return data, mime, extension, width, height


def _boxes(data, start, end):
    """(type, first byte, end) of each MP4 box between two offsets."""
    while start + 8 <= end:
        size, kind = struct.unpack(">I4s", data[start:start + 8])
        header = 8
        if size == 1:
            if start + 16 > end:
                raise ValueError("box")
            size, header = struct.unpack(">Q", data[start + 8:start + 16])[0], 16
        elif size == 0:
            size = end - start
        if size < header or start + size > end:
            raise ValueError("box")
        yield kind, start + header, start + size
        start += size


def _box(data, start, end, *path):
    """Bounds of the first box at a path such as (b"moov", b"mvhd"); None when it is not there."""
    for wanted in path:
        for kind, first, last in _boxes(data, start, end):
            if kind == wanted:
                start, end = first, last
                break
        else:
            return None
    return start, end


def _read_video(upload):
    """(bytes, width, height, milliseconds) of an uploaded MP4 with one H.264 picture track.
    Read from the file's own index; nothing the browser says about it is trusted."""
    problem = ValidationError({"file": "This file is not a video the studio can use. Make the video in the editor."})
    if upload is None:
        raise ValidationError({"file": "Attach a video."})
    if upload.size > MAX_VIDEO_BYTES:
        raise ValidationError({"file": "The video is larger than 40 MB."})
    data = upload.read()
    try:
        if data[4:8] != b"ftyp":
            raise problem
        movie = _box(data, 0, len(data), b"moov", b"mvhd")
        if movie is None:
            raise problem
        long_form = data[movie[0]] == 1
        timescale, length = struct.unpack(">IQ" if long_form else ">II", data[movie[0] + (20 if long_form else 12):movie[0] + (32 if long_form else 20)])
        picture = None
        for kind, first, last in _boxes(data, *_box(data, 0, len(data), b"moov")):
            if kind != b"trak":
                continue
            handler = _box(data, first, last, b"mdia", b"hdlr")
            entry = _box(data, first, last, b"mdia", b"minf", b"stbl", b"stsd")
            head = _box(data, first, last, b"tkhd")
            if not handler or not entry or not head or data[handler[0] + 8:handler[0] + 12] != b"vide":
                continue
            width, height = (value >> 16 for value in struct.unpack(">II", data[head[1] - 8:head[1]]))
            picture = (data[entry[0] + 12:entry[0] + 16], width, height)
            break
    except (ValueError, struct.error, IndexError, TypeError):
        raise problem
    if picture is None or picture[0] != b"avc1" or not timescale:
        raise problem
    _codec, width, height = picture
    millis = round(length * 1000 / timescale)
    if not 1000 <= millis <= MAX_VIDEO_SECONDS * 1000:
        raise ValidationError({"file": f"Videos can be from 1 to {MAX_VIDEO_SECONDS} seconds long."})
    if not (16 <= width <= MAX_VIDEO_SIDE and 16 <= height <= MAX_VIDEO_SIDE):
        raise ValidationError({"file": f"Videos can be up to {MAX_VIDEO_SIDE} pixels on a side."})
    return data, width, height, millis


def _store_video(entity, user, upload, owner_id):
    from apps.integration.catalog_media import store_file
    from apps.media.models import MediaAsset
    data, width, height, millis = _read_video(upload)
    media_id = uuid.uuid4()
    key = store_file(f"{entity.company_id}/marketing/{media_id}/video.mp4", data)
    if not key:
        raise ValidationError({"file": "The video could not be saved. Try again."})
    MediaAsset.objects.create(
        id=media_id, asset_type="video", status="ready", review_status="approved", owner_module="marketing",
        owner_record_id=owner_id, company_scope_reference=entity.company_id, original_filename="video.mp4",
        file_extension=".mp4", mime_type="video/mp4", file_size_bytes=len(data), width=width, height=height,
        storage_key=key, storage_provider="configured", is_public=True, uploaded_by=user.id)
    return media_id, width, height, millis


def _store_image(entity, user, upload, owner_id):
    from apps.integration.catalog_media import store_file
    from apps.media.models import MediaAsset
    data, mime, extension, width, height = _read_image(upload)
    media_id = uuid.uuid4()
    key = store_file(f"{entity.company_id}/marketing/{media_id}/image{extension}", data)
    if not key:
        raise ValidationError({"file": "The image could not be saved. Try again."})
    MediaAsset.objects.create(
        id=media_id, asset_type="other", status="ready", review_status="approved", owner_module="marketing",
        owner_record_id=owner_id, company_scope_reference=entity.company_id, original_filename=f"image{extension}",
        file_extension=extension, mime_type=mime, file_size_bytes=len(data), width=width, height=height,
        storage_key=key, storage_provider="configured", is_public=True, uploaded_by=user.id)
    return media_id, width, height


def _retire_media(media_id):
    from apps.media.models import MediaAsset
    MediaAsset.objects.filter(pk=media_id, owner_module="marketing").update(status="archived")


def _asset_row(asset, names=None):
    from apps.media.utils import media_short_url
    # A video is shown by its still picture; media_asset stays the file that is posted.
    return {"id": str(asset.id), "kind": asset.kind, "name": asset.name, "media_asset": str(asset.media_asset),
            "url": media_short_url(asset.poster_asset or asset.media_asset), "is_video": asset.kind == "video",
            "duration_ms": asset.duration_ms, "width": asset.width, "height": asset.height,
            "product_ids": asset.product_ids, "has_design": asset.design is not None,
            "updated_at": asset.updated_at, "updated_by": (names or {}).get(asset.updated_by, "")}


class AssetViewSet(viewsets.ViewSet):
    """Images and videos of the entity: creatives and videos made in the editor, uploads and the logo."""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _rows(self, entity):
        return StudioAsset.objects.filter(company_scope_reference=entity.company_id, buyer_entity_reference=entity.id)

    def _get(self, entity, pk):
        asset = self._rows(entity).filter(pk=_uuid(pk, "id")).first()
        if asset is None:
            raise NotFound("Image not found.")
        return asset

    def _design(self, request):
        raw = request.data.get("design")
        if raw in (None, ""):
            return None
        try:
            design = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            raise ValidationError({"design": "The design could not be read."})
        if not isinstance(design, dict) or len(json.dumps(design)) > 200_000:
            raise ValidationError({"design": "The design is too large."})
        return design

    def list(self, request):
        entity = access.studio_entity(request)
        rows = self._rows(entity)
        kind = request.query_params.get("kind")
        if kind:
            rows = rows.filter(kind=kind)
        rows = list(rows[:300])
        names = _names(row.updated_by for row in rows)
        return Response({"results": [_asset_row(row, names) for row in rows]})

    def retrieve(self, request, pk=None):
        entity = access.studio_entity(request)
        asset = self._get(entity, pk)
        drafts, held = self._use(entity, asset)
        return Response({**_asset_row(asset, _names([asset.updated_by])), "design": asset.design,
                         "used_in": {"drafts": len(drafts), "held": [{"id": str(post.id), "status": post.status} for post in held]}})

    @staticmethod
    def _use(entity, asset):
        """Posts that carry this image: (drafts, held). A draft can let go of it; a post that is
        approved, scheduled, being sent or already out cannot. Cancelled posts do not count."""
        drafts, held = [], []
        for post in Post.objects.filter(buyer_entity_reference=entity.id).exclude(status=PostStatus.CANCELLED):
            if str(asset.pk) in [str(value) for value in post.asset_ids]:
                (drafts if post.status in (PostStatus.DRAFT, PostStatus.REVIEW_REQUIRED) else held).append(post)
        return drafts, held

    def create(self, request):
        entity = access.studio_entity(request, access.CREATE)
        kind = request.data.get("kind") or "creative"
        if kind not in dict(StudioAsset.KINDS):
            raise ValidationError({"kind": "Unknown image kind."})
        products = _uuid_list(request.data.get("product_ids") or [], "product_ids", MAX_POST_PRODUCTS)
        if products and facts.eligible_products(entity).filter(id__in=products).count() != len(products):
            raise ValidationError({"product_ids": "Choose products you have added."})
        design = self._design(request)
        with transaction.atomic():
            asset_id = uuid.uuid4()
            poster_id, millis = None, 0
            if kind == "video":
                if request.FILES.get("poster") is None:
                    raise ValidationError({"poster": "Attach the video's still picture."})
                media_id, width, height, millis = _store_video(entity, request.user, request.FILES.get("file"), asset_id)
                poster_id = _store_image(entity, request.user, request.FILES.get("poster"), asset_id)[0]
            else:
                media_id, width, height = _store_image(entity, request.user, request.FILES.get("file"), asset_id)
            asset = StudioAsset.objects.create(
                id=asset_id, company_scope_reference=entity.company_id, buyer_entity_reference=entity.id, kind=kind,
                name=str(request.data.get("name") or "")[:160], media_asset=media_id, poster_asset=poster_id,
                duration_ms=millis, width=width, height=height,
                design=design, product_ids=[str(value) for value in products],
                created_by=request.user.id, updated_by=request.user.id)
            access.audit("asset.created", entity, request.user.id, "StudioAsset", asset.pk, kind=kind, media=media_id,
                         **({"duration_ms": millis} if millis else {}))
        return Response({**_asset_row(asset), "design": asset.design}, status=201)

    @action(detail=True, methods=["post"])
    def replace(self, request, pk=None):
        """Save an edited creative again. Posts using it lose their approval (the image changed)."""
        entity = access.studio_entity(request, access.CREATE)
        with transaction.atomic():
            asset = self._get(entity, pk)
            if asset.kind == "video":
                raise ValidationError({"detail": "A video is not edited in place. Make a new one from its design."})
            old = asset.media_asset
            asset.media_asset, asset.width, asset.height = _store_image(entity, request.user, request.FILES.get("file"), asset.pk)
            asset.design = self._design(request)
            if request.data.get("name") is not None:
                asset.name = str(request.data.get("name"))[:160]
            asset.updated_by = request.user.id
            asset.save()
            _retire_media(old)
            for post in Post.objects.filter(buyer_entity_reference=entity.id, status__in=publishing.EDITABLE):
                if str(asset.pk) in post.asset_ids:
                    _changed(post, request.user, "An image of this post was edited.")
            access.audit("asset.replaced", entity, request.user.id, "StudioAsset", asset.pk, media=asset.media_asset)
        return Response({**_asset_row(asset), "design": asset.design})

    def destroy(self, request, pk=None):
        entity = access.studio_entity(request, access.CREATE)
        asset = self._get(entity, pk)
        drafts, held = self._use(entity, asset)
        if held:
            kinds = sorted({post.get_status_display().lower() for post in held})
            raise ValidationError({"detail": (
                f"This is used by {len(held)} post{'s' if len(held) != 1 else ''} that {'are' if len(held) != 1 else 'is'} "
                f"{' or '.join(kinds)}. A post that was approved or sent keeps its picture; cancel the post first if it has not gone out.")})
        with transaction.atomic():
            # Drafts let go of the picture; nobody approved them, so nothing approved changes.
            for post in drafts:
                post.asset_ids = [value for value in post.asset_ids if str(value) != str(asset.pk)]
                _changed(post, request.user)
            _retire_media(asset.media_asset)
            if asset.poster_asset:
                _retire_media(asset.poster_asset)
            BrandProfile.objects.filter(buyer_entity_reference=entity.id, logo_asset=asset.pk).update(logo_asset=None)
            access.audit("asset.deleted", entity, request.user.id, "StudioAsset", asset.pk,
                         removed_from_drafts=[str(post.id) for post in drafts])
            asset.delete()
        return Response({"removed_from_drafts": len(drafts)}) if drafts else Response(status=204)


# ── Brand ─────────────────────────────────────────────────────────────────────

def _brand_row(brand):
    return {"brand_name": brand.brand_name, "tone": brand.tone, "voice_notes": brand.voice_notes,
            "avoid_words": brand.avoid_words, "hashtags": brand.hashtags,
            "storefront_url_template": brand.storefront_url_template, "brand_color": brand.brand_color,
            "logo_asset": str(brand.logo_asset) if brand.logo_asset else None, "timezone": brand.timezone,
            "ai_assist": brand.ai_assist, "version": brand.version, "updated_at": brand.updated_at}


def _words(value, field, limit, length):
    if not isinstance(value, list) or len(value) > limit or any(not isinstance(item, str) for item in value):
        raise ValidationError({field: f"Supply up to {limit} entries."})
    return [item.strip()[:length] for item in value if item.strip()]


class BrandView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        entity = access.studio_entity(request)
        return Response(_brand_row(_brand(entity)))

    def put(self, request):
        import re
        from zoneinfo import ZoneInfo
        entity = access.studio_entity(request, access.BRAND)
        brand, data = _brand(entity), request.data
        if "brand_name" in data:
            brand.brand_name = str(data["brand_name"] or "").strip()[:120]
        if "tone" in data:
            if data["tone"] not in captions.TONES:
                raise ValidationError({"tone": "Choose one of the listed tones."})
            brand.tone = data["tone"]
        if "voice_notes" in data:
            brand.voice_notes = str(data["voice_notes"] or "")[:2000]
        if "avoid_words" in data:
            brand.avoid_words = _words(data["avoid_words"], "avoid_words", 40, 40)
        if "hashtags" in data:
            brand.hashtags = captions.clean_tags(_words(data["hashtags"], "hashtags", 12, 40))
        if "storefront_url_template" in data:
            template = str(data["storefront_url_template"] or "").strip()[:500]
            if template and (not template.startswith("https://") or any(ord(char) <= 32 for char in template)):
                raise ValidationError({"storefront_url_template": "The store link must start with https://."})
            brand.storefront_url_template = template
        if "brand_color" in data:
            color = str(data["brand_color"] or "").strip()
            if color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise ValidationError({"brand_color": "Use a color like #1A2B3C."})
            brand.brand_color = color
        if "logo_asset" in data:
            logo = data["logo_asset"]
            if logo and not StudioAsset.objects.filter(pk=_uuid(logo, "logo_asset"), buyer_entity_reference=entity.id).exists():
                raise ValidationError({"logo_asset": "Choose one of your images."})
            brand.logo_asset = logo or None
        if "timezone" in data:
            try:
                ZoneInfo(str(data["timezone"]))
            except Exception:
                raise ValidationError({"timezone": "Unknown timezone."})
            brand.timezone = str(data["timezone"])
        if "ai_assist" in data:
            if not isinstance(data["ai_assist"], bool):
                raise ValidationError({"ai_assist": "Supply true or false."})
            brand.ai_assist = data["ai_assist"]
        brand.version += 1
        brand.updated_by = request.user.id
        brand.save()
        access.audit("brand.updated", entity, request.user.id, "BrandProfile", brand.pk, version=brand.version,
                     ai_assist=brand.ai_assist)
        return Response(_brand_row(brand))


# ── Captions ──────────────────────────────────────────────────────────────────

class CaptionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        entity = access.studio_entity(request, access.CREATE)
        data = request.data
        product_ids = _uuid_list(data.get("product_ids") or [], "product_ids", MAX_POST_PRODUCTS)
        products = facts.describe(entity, facts.eligible_products(entity).filter(id__in=product_ids).order_by("name"))
        if not products or len(products) != len(product_ids):
            raise ValidationError({"product_ids": "Choose products you have added."})
        goal = data.get("goal") or "product_awareness"
        if goal not in captions.GOALS:
            raise ValidationError({"goal": "Choose one of the listed goals."})
        brand = _brand(entity)
        tone = data.get("tone") or brand.tone or "friendly"
        if tone not in captions.TONES:
            raise ValidationError({"tone": "Choose one of the listed tones."})
        offer_text = str(data.get("offer_text") or "").strip()
        if goal == "buyer_offer" and not offer_text:
            raise ValidationError({"offer_text": "Write your offer in your own words first."})
        # A one-click change to the caption the buyer already has; only a model can do it.
        rewrite, current = str(data.get("rewrite") or ""), str(data.get("current_caption") or "").strip()
        if rewrite:
            if rewrite not in captions.REWRITES:
                raise ValidationError({"rewrite": "Choose one of the listed changes."})
            if not current:
                raise ValidationError({"current_caption": "Write a caption first."})
            if not (brand.ai_assist and captions.ai_available()):
                raise ValidationError({"rewrite": "Changing a caption needs AI assistance. Turn it on in Brand."})
        post = None
        if data.get("post_id"):
            post = Post.objects.filter(pk=_uuid(data["post_id"], "post_id"), buyer_entity_reference=entity.id).first()
        result = captions.draft(
            brand=brand, products=products, goal=goal, tone=tone, network=str(data.get("network") or ""),
            show_price=bool(data.get("show_price")), offer_text=offer_text, extra=str(data.get("note") or ""),
            use_ai=data.get("use_ai", True) is not False, rewrite=rewrite, current=current)
        record = GenerationRecord.objects.create(
            company_scope_reference=entity.company_id, buyer_entity_reference=entity.id, post=post,
            provider=result["provider"], model=result["model"], prompt_version=captions.PROMPT_VERSION,
            brand_version=brand.version, brief=result["brief"], output={"variants": result["variants"]},
            warnings=[warning for variant in result["variants"] for warning in variant["warnings"]],
            outcome="ok" if result["source"] == "ai" else "fallback" if result.get("notice") else "template",
            input_tokens=result["input_tokens"], output_tokens=result["output_tokens"], created_by=request.user.id)
        return Response({"id": str(record.id), "source": result["source"], "notice": result["notice"],
                         "variants": result["variants"], "ai_on": brand.ai_assist and captions.ai_available()})


# ── Posts ─────────────────────────────────────────────────────────────────────

def _post_row(post, names=None, assets=None):
    names, assets = names or {}, assets or {}
    return {
        "id": str(post.id), "status": post.status, "goal": post.goal, "product_ids": post.product_ids,
        "caption": post.caption, "link": post.link, "show_price": post.show_price, "asset_ids": post.asset_ids,
        "assets": [assets[str(value)] for value in post.asset_ids if str(value) in assets],
        "networks": post.networks, "ai_generated": post.ai_generated, "fact_snapshot": post.fact_snapshot,
        "version": post.version, "approved": publishing.is_approved(post),
        "approved_by": names.get(post.approved_by, ""), "approved_at": post.approved_at,
        "scheduled_at": post.scheduled_at, "timezone": post.timezone, "hold_reason": post.hold_reason,
        "published_at": post.published_at, "created_by": names.get(post.created_by, ""),
        "created_at": post.created_at, "updated_at": post.updated_at,
        "results": [{"network": row.network, "status": row.status, "post_url": row.post_url,
                     "error_message": row.error_message} for row in post.results.all()],
    }


def _rows_payload(posts):
    posts = list(posts)
    names = _names([value for post in posts for value in (post.created_by, post.approved_by)])
    asset_ids = {str(value) for post in posts for value in post.asset_ids}
    assets = {str(asset.id): _asset_row(asset) for asset in StudioAsset.objects.filter(pk__in=asset_ids)}
    return [_post_row(post, names, assets) for post in posts]


def _changed(post, user, reason=""):
    """A material change: new version, approval and schedule dropped (BR-MKT-005)."""
    was_live = post.status in (PostStatus.APPROVED, PostStatus.SCHEDULED)
    post.version += 1
    post.approved_version, post.approved_digest, post.approved_by, post.approved_at = None, "", None, None
    post.status = PostStatus.REVIEW_REQUIRED if was_live and reason else PostStatus.DRAFT
    post.hold_reason = reason if was_live else ""
    post.scheduled_at = None
    post.updated_by = user.id
    post.save()


class PostViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    def _rows(self, entity):
        return Post.objects.filter(company_scope_reference=entity.company_id, buyer_entity_reference=entity.id).prefetch_related("results")

    def _get(self, entity, pk, lock=False):
        rows = self._rows(entity)
        post = (rows.select_for_update() if lock else rows).filter(pk=_uuid(pk, "id")).first()
        if post is None:
            raise NotFound("Post not found.")
        return post

    def _apply(self, post, entity, data):
        """Copy editable fields from the request; returns whether public content changed."""
        before = publishing.digest(post) if post.pk and not post._state.adding else None
        if "goal" in data:
            if data["goal"] not in captions.GOALS:
                raise ValidationError({"goal": "Choose one of the listed goals."})
            post.goal = data["goal"]
        if "product_ids" in data:
            ids = _uuid_list(data["product_ids"], "product_ids", MAX_POST_PRODUCTS)
            if facts.eligible_products(entity).filter(id__in=ids).count() != len(ids):
                raise ValidationError({"product_ids": "Choose products you have added."})
            post.product_ids = [str(value) for value in ids]
        if "asset_ids" in data:
            ids = _uuid_list(data["asset_ids"], "asset_ids", MAX_POST_IMAGES)
            kinds = list(StudioAsset.objects.filter(pk__in=ids, buyer_entity_reference=entity.id).values_list("kind", flat=True))
            if len(kinds) != len(ids):
                raise ValidationError({"asset_ids": "Choose your own images."})
            if "video" in kinds and len(kinds) > 1:
                raise ValidationError({"asset_ids": publishing.ONE_VIDEO})
            post.asset_ids = [str(value) for value in ids]
        if "caption" in data:
            post.caption = str(data["caption"] or "")[:2200]
        if "link" in data:
            link = str(data["link"] or "").strip()[:500]
            if link and (not link.startswith("https://") or any(ord(char) <= 32 for char in link)):
                raise ValidationError({"link": "The link must start with https://."})
            post.link = link
        if "show_price" in data:
            post.show_price = bool(data["show_price"])
        if "networks" in data:
            networks = data["networks"]
            if not isinstance(networks, list) or any(value not in publishing.provider.NETWORKS for value in networks):
                raise ValidationError({"networks": "Choose from the listed networks."})
            post.networks = sorted(set(networks))
        if "ai_generated" in data:
            post.ai_generated = bool(data["ai_generated"])
        post.fact_snapshot = facts.snapshot(entity, post.product_ids)
        return before is None or before != publishing.digest(post)

    def list(self, request):
        entity = access.studio_entity(request)
        rows = self._rows(entity)
        status = request.query_params.get("status")
        if status:
            rows = rows.filter(status__in=status.split(","))
        return Response({"results": _rows_payload(rows[:300])})

    def retrieve(self, request, pk=None):
        entity = access.studio_entity(request)
        post = self._get(entity, pk)
        row = _rows_payload([post])[0]
        row["problems"] = publishing.content_problems(post) + publishing.fact_problems(post, entity)
        return Response(row)

    def create(self, request):
        entity = access.studio_entity(request, access.CREATE)
        post = Post(company_scope_reference=entity.company_id, buyer_entity_reference=entity.id,
                    created_by=request.user.id, updated_by=request.user.id, timezone=_brand(entity).timezone)
        self._apply(post, entity, request.data)
        post.save()
        access.audit("post.created", entity, request.user.id, "Post", post.pk)
        return Response(_rows_payload([post])[0], status=201)

    def partial_update(self, request, pk=None):
        entity = access.studio_entity(request, access.CREATE)
        with transaction.atomic():
            post = self._get(entity, pk, lock=True)
            if post.status not in publishing.EDITABLE:
                raise ValidationError({"detail": "This post can no longer be edited. Duplicate it to make a new one."})
            if self._apply(post, entity, request.data):
                _changed(post, request.user)
            else:
                post.updated_by = request.user.id
                post.save()
        return Response(_rows_payload([post])[0])

    def destroy(self, request, pk=None):
        entity = access.studio_entity(request, access.CREATE)
        post = self._get(entity, pk)
        if post.status not in (PostStatus.DRAFT, PostStatus.REVIEW_REQUIRED, PostStatus.CANCELLED):
            raise ValidationError({"detail": "Only drafts and cancelled posts can be deleted."})
        access.audit("post.deleted", entity, request.user.id, "Post", post.pk)
        post.delete()
        return Response(status=204)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        entity = access.studio_entity(request, access.APPROVE)
        with transaction.atomic():
            post = self._get(entity, pk, lock=True)
            if post.status not in (PostStatus.DRAFT, PostStatus.REVIEW_REQUIRED):
                raise ValidationError({"detail": "This post is not waiting for approval."})
            post.fact_snapshot = facts.snapshot(entity, post.product_ids)
            problems = publishing.content_problems(post)
            if len(post.fact_snapshot["products"]) != len(post.product_ids):
                problems.append("A product of this post is no longer in your active products.")
            if problems:
                raise ValidationError({"detail": " ".join(problems)})
            post.status, post.hold_reason = PostStatus.APPROVED, ""
            post.approved_version, post.approved_digest = post.version, publishing.digest(post)
            post.approved_by, post.approved_at, post.updated_by = request.user.id, timezone.now(), request.user.id
            post.save()
            access.audit("post.approved", entity, request.user.id, "Post", post.pk, version=post.version,
                         digest=post.approved_digest, networks=post.networks)
        return Response(_rows_payload([post])[0])

    @action(detail=True, methods=["post"])
    def schedule(self, request, pk=None):
        """Publish now ({"now": true}) or at a time ({"scheduled_at": ISO 8601 with offset})."""
        entity = access.studio_entity(request, access.PUBLISH)
        with transaction.atomic():
            post = self._get(entity, pk, lock=True)
            if post.status not in (PostStatus.APPROVED, PostStatus.SCHEDULED) or not publishing.is_approved(post):
                raise ValidationError({"detail": "Approve the post first."})
            now = timezone.now()
            if request.data.get("now") is True:
                when = now
            else:
                when = parse_datetime(str(request.data.get("scheduled_at") or ""))
                if when is None or when.tzinfo is None:
                    raise ValidationError({"scheduled_at": "Supply a date and time with its timezone offset."})
                if when < now + timedelta(minutes=2) or when > now + timedelta(days=180):
                    raise ValidationError({"scheduled_at": "Choose a time from a few minutes ahead up to 180 days."})
            problems = [text for text in publishing.dispatch_problems(post, entity)]
            if problems:
                raise ValidationError({"detail": " ".join(problems)})
            post.status, post.scheduled_at, post.attempt_count = PostStatus.SCHEDULED, when, 0
            post.lease_token = post.lease_expires_at = None
            post.timezone = str(request.data.get("timezone") or post.timezone or _brand(entity).timezone)[:64]
            post.updated_by = request.user.id
            post.save()
            access.audit("post.scheduled", entity, request.user.id, "Post", post.pk, at=when, now=request.data.get("now") is True)
            if when <= now:
                publishing.enqueue(post.pk)
        post.refresh_from_db()
        return Response(_rows_payload([post])[0])

    @action(detail=True, methods=["post"])
    def unschedule(self, request, pk=None):
        entity = access.studio_entity(request, access.PUBLISH)
        with transaction.atomic():
            post = self._get(entity, pk, lock=True)
            if post.status != PostStatus.SCHEDULED:
                raise ValidationError({"detail": "This post is not scheduled."})
            post.status, post.scheduled_at, post.updated_by = PostStatus.APPROVED, None, request.user.id
            post.save()
            access.audit("post.unscheduled", entity, request.user.id, "Post", post.pk)
        return Response(_rows_payload([post])[0])

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        entity = access.studio_entity(request, access.CREATE)
        with transaction.atomic():
            post = self._get(entity, pk, lock=True)
            if post.status not in publishing.EDITABLE + (PostStatus.FAILED,):
                raise ValidationError({"detail": "A post that is being sent or was published cannot be cancelled."})
            post.status, post.scheduled_at, post.updated_by = PostStatus.CANCELLED, None, request.user.id
            post.save()
            access.audit("post.cancelled", entity, request.user.id, "Post", post.pk)
        return Response(_rows_payload([post])[0])

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        """After checking the accounts by hand: a Status unknown post was published, or was not."""
        entity = access.studio_entity(request, access.PUBLISH)
        published = request.data.get("published")
        if not isinstance(published, bool):
            raise ValidationError({"published": "Supply true or false."})
        with transaction.atomic():
            post = self._get(entity, pk, lock=True)
            if post.status != PostStatus.STATUS_UNKNOWN:
                raise ValidationError({"detail": "This post does not need checking."})
            if published:
                post.status, post.published_at, post.hold_reason = PostStatus.PUBLISHED, timezone.now(), "Confirmed by hand."
            else:
                post.status, post.hold_reason = PostStatus.FAILED, "Checked by hand: it was not published."
            post.updated_by = request.user.id
            post.save()
            access.audit("post.resolved", entity, request.user.id, "Post", post.pk, published=published)
        return Response(_rows_payload([post])[0])

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        """Send again to the accounts that did not get the post. Needs the same approval to still hold."""
        entity = access.studio_entity(request, access.PUBLISH)
        with transaction.atomic():
            post = self._get(entity, pk, lock=True)
            if post.status not in (PostStatus.FAILED, PostStatus.PARTIALLY_PUBLISHED):
                raise ValidationError({"detail": "Only failed posts can be sent again."})
            post.status = PostStatus.SCHEDULED
            problems = publishing.dispatch_problems(post, entity)
            if problems:
                raise ValidationError({"detail": " ".join(problems)})
            post.results.exclude(status="published").delete()
            post.scheduled_at, post.attempt_count, post.hold_reason, post.updated_by = timezone.now(), 0, "", request.user.id
            post.save()
            access.audit("post.retry", entity, request.user.id, "Post", post.pk)
            publishing.enqueue(post.pk)
        post.refresh_from_db()
        return Response(_rows_payload([post])[0])

    @action(detail=True, methods=["post"])
    def duplicate(self, request, pk=None):
        entity = access.studio_entity(request, access.CREATE)
        source = self._get(entity, pk)
        post = Post.objects.create(
            company_scope_reference=entity.company_id, buyer_entity_reference=entity.id, goal=source.goal,
            product_ids=source.product_ids, caption=source.caption, link=source.link, show_price=source.show_price,
            asset_ids=source.asset_ids, networks=source.networks, ai_generated=source.ai_generated,
            fact_snapshot=facts.snapshot(entity, source.product_ids), timezone=source.timezone,
            created_by=request.user.id, updated_by=request.user.id)
        access.audit("post.created", entity, request.user.id, "Post", post.pk, copied_from=source.pk)
        return Response(_rows_payload([post])[0], status=201)


# ── Social accounts ───────────────────────────────────────────────────────────

def _provider_message(error):
    if error.code == "NOT_CONFIGURED":
        return "Publishing is not set up yet. CIXCI still has to connect its publishing service."
    if error.status == 429:
        return "The publishing service is busy. Try again in a minute."
    return "The publishing service could not be reached. Try again."


def _sync_accounts(profile):
    """Read the linked accounts from the provider; a browser saying "connected" is never trusted."""
    found = {row["network"]: row for row in publishing.provider.accounts(publishing.unseal(profile.encrypted_profile_key))}
    now = timezone.now()
    for network, row in found.items():
        SocialAccount.objects.update_or_create(profile=profile, network=network, defaults={
            "display_name": row["display_name"], "profile_url": row["profile_url"], "image_url": row["image_url"],
            "linked_account_id": row["linked_account_id"], "state": "connected", "verified_at": now})
    profile.accounts.exclude(network__in=found.keys()).exclude(state="disconnected").update(state="disconnected")


class ConnectionViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    def _payload(self, entity):
        profile = SocialProfile.objects.filter(buyer_entity_reference=entity.id).first()
        accounts = {account.network: account for account in profile.accounts.all()} if profile else {}
        return Response({
            "configured": publishing.provider.configured(), "provider": publishing.provider.NAME,
            "networks": [{
                "network": network,
                "state": accounts[network].state if network in accounts else "disconnected",
                "display_name": accounts[network].display_name if network in accounts else "",
                "profile_url": accounts[network].profile_url if network in accounts else "",
                "verified_at": accounts[network].verified_at if network in accounts else None,
            } for network in publishing.provider.NETWORKS],
        })

    def _profile(self, entity, user):
        """The entity's provider profile, created the first time a buyer starts connecting."""
        profile = SocialProfile.objects.filter(buyer_entity_reference=entity.id).first()
        if profile and profile.encrypted_profile_key:
            return profile
        made = publishing.provider.create_profile(f"{entity.company.name} / {entity.name} ({entity.id.hex[:6]})")
        profile, _ = SocialProfile.objects.update_or_create(buyer_entity_reference=entity.id, defaults={
            "company_scope_reference": entity.company_id, "provider": publishing.provider.NAME,
            "provider_ref": made["ref"], "encrypted_profile_key": publishing.seal(made["key"]), "created_by": user.id})
        access.audit("connection.profile_created", entity, user.id, "SocialProfile", profile.pk, provider_ref=made["ref"])
        return profile

    def list(self, request):
        return self._payload(access.studio_entity(request))

    @action(detail=False, methods=["post"])
    def link(self, request):
        """A short-lived page to sign in to social accounts; opens in a new tab."""
        entity = access.studio_entity(request, access.CONNECT)
        try:
            session = publishing.provider.link_url(publishing.unseal(self._profile(entity, request.user).encrypted_profile_key))
        except ProviderError as error:
            raise ValidationError({"detail": _provider_message(error)})
        access.audit("connection.link_started", entity, request.user.id, "SocialProfile")
        return Response({"url": session["url"], "expires_at": session["expires_at"]})

    @action(detail=False, methods=["post"])
    def refresh(self, request):
        entity = access.studio_entity(request)
        profile = SocialProfile.objects.filter(buyer_entity_reference=entity.id).first()
        if profile and profile.encrypted_profile_key:
            try:
                _sync_accounts(profile)
            except ProviderError as error:
                raise ValidationError({"detail": _provider_message(error)})
        return self._payload(entity)

    @action(detail=False, methods=["post"])
    def disconnect(self, request):
        entity = access.studio_entity(request, access.CONNECT)
        network = request.data.get("network")
        account = SocialAccount.objects.filter(profile__buyer_entity_reference=entity.id, network=network).first()
        if account is None:
            raise ValidationError({"network": "This account is not connected."})
        try:
            publishing.provider.unlink(publishing.unseal(account.profile.encrypted_profile_key), network)
        except ProviderError as error:
            raise ValidationError({"detail": _provider_message(error)})
        with transaction.atomic():
            account.state = "disconnected"
            account.save(update_fields=["state", "updated_at"])
            # Queued posts for this account are held rather than sent short.
            for post in Post.objects.filter(buyer_entity_reference=entity.id, status=PostStatus.SCHEDULED):
                if network in post.networks:
                    publishing.hold(post, entity, [f"The {network.title()} account was disconnected."])
            access.audit("connection.disconnected", entity, request.user.id, "SocialAccount", account.pk, network=network)
        return self._payload(entity)


router = DefaultRouter()
router.register("products", ProductViewSet, basename="marketing-product")
router.register("assets", AssetViewSet, basename="marketing-asset")
router.register("posts", PostViewSet, basename="marketing-post")
router.register("connections", ConnectionViewSet, basename="marketing-connection")

urlpatterns = [
    path("status/", StatusView.as_view(), name="marketing-status"),
    path("admin/", AdminView.as_view(), name="marketing-admin"),
    path("brand/", BrandView.as_view(), name="marketing-brand"),
    path("captions/", CaptionView.as_view(), name="marketing-captions"),
    path("media/<uuid:asset_id>/", MediaView.as_view(), name="marketing-media"),
] + router.urls
