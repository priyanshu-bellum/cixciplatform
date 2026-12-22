"""The buyer team's shared selection of products to add (user decision, 2026-12-22).

One list per buyer company entity, read and changed by every user of it, on any device. It only holds the
choice (product, the device in view, the devices ticked); adding goes through the unchanged create_job, and the
drawer removes what it added. Entries untouched for 30 days are dropped.
"""
import uuid
from datetime import timedelta

from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import BuyerSelectionItem, Product

LIMIT = 500
KEEP_DAYS = 30


def _uuid(value, field):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError):
        raise ValidationError({field: "Supply valid IDs."}) from None


class BuyerSelectionViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated]

    def _scope(self, request):
        entity = getattr(request.user, "entity", None)
        if not entity or entity.company.company_type != "buyer" or getattr(request.user, "is_cixci_admin", False):
            raise PermissionDenied("Only buyers keep a selection.")
        from apps.tenant.services import check_access
        if not check_access(request.user, "catalog.product.read", company_id=entity.company_id).granted:
            raise PermissionDenied("Catalog read access is required.")
        return BuyerSelectionItem.objects.filter(company_scope_reference=entity.company_id, buyer_entity_reference=entity.id)

    def _payload(self, items):
        from apps.tenant.models import User
        rows = list(items.order_by("created_at"))
        names = {user.pk: (f"{user.first_name} {user.last_name}".strip() or user.email)
                 for user in User.objects.filter(pk__in={row.added_by for row in rows})}
        return Response({"items": [{
            "product_id": str(row.product_id), "device_id": str(row.device_reference) if row.device_reference else None,
            "chosen": row.chosen_devices, "added_by": names.get(row.added_by, ""), "added_by_id": str(row.added_by),
            "created_at": row.created_at, "updated_at": row.updated_at,
            "price_at_add": str(row.price_at_add) if row.price_at_add is not None else None,
        } for row in rows]})

    def list(self, request):
        items = self._scope(request)
        items.filter(updated_at__lt=timezone.now() - timedelta(days=KEEP_DAYS)).delete()
        return self._payload(items)

    @action(detail=False, methods=["post"])
    def add(self, request):
        """Adds products to the list (already listed ones stay as they are)."""
        items = self._scope(request)
        raw = request.data.get("product_ids") or []
        if not isinstance(raw, list):
            raise ValidationError({"product_ids": "Supply a list of product IDs."})
        ids = list(dict.fromkeys(_uuid(value, "product_ids") for value in raw))
        device = _uuid(request.data["device_id"], "device_id") if request.data.get("device_id") else None
        listed = {str(value) for value in items.values_list("product_id", flat=True)}
        new = [value for value in ids if value not in listed]
        if len(listed) + len(new) > LIMIT:
            raise ValidationError({"product_ids": f"A selection holds up to {LIMIT} products. Add or clear some first."})
        entity = request.user.entity
        products = {str(product.pk): product for product in Product.objects.filter(pk__in=new)}
        BuyerSelectionItem.objects.bulk_create([
            BuyerSelectionItem(company_scope_reference=entity.company_id, buyer_entity_reference=entity.id, product_id=value,
                               device_reference=device, added_by=request.user.id, updated_by=request.user.id,
                               price_at_add=products[value].price_for_buyer(entity.company))
            for value in new if value in products], ignore_conflicts=True)
        return self._payload(items)

    @action(detail=False, methods=["post"])
    def remove(self, request):
        items = self._scope(request)
        raw = request.data.get("product_ids") or []
        if not isinstance(raw, list):
            raise ValidationError({"product_ids": "Supply a list of product IDs."})
        items.filter(product_id__in=[_uuid(value, "product_ids") for value in raw]).delete()
        return self._payload(items)

    @action(detail=False, methods=["post"])
    def clear(self, request):
        items = self._scope(request)
        items.delete()
        return self._payload(items)

    @action(detail=False, methods=["post"])
    def choose(self, request):
        """Sets the devices a listed product is added for."""
        items = self._scope(request)
        product = _uuid(request.data.get("product_id"), "product_id")
        raw = request.data.get("device_ids")
        if not isinstance(raw, list) or len(raw) > 200:
            raise ValidationError({"device_ids": "Supply a list of device IDs."})
        devices = list(dict.fromkeys(_uuid(value, "device_ids") for value in raw))
        updated = items.filter(product_id=product).update(chosen_devices=devices, updated_by=request.user.id, updated_at=timezone.now())
        if not updated:
            raise ValidationError({"product_id": "This product is not in the selection any more."})
        return self._payload(items)
