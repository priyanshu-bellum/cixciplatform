"""Global search behind the header search box and Ctrl+K (TASK-082).

GET /api/v1/search/?q=<text>[&type=<group>&limit=<n>]

Every group reuses the queryset of the page that lists it (same ViewSet.get_queryset), and
the group is left out when the user lacks that page's list capability, so search never shows
more than the pages do: a buyer sees only its own orders and products and never a vendor
name; a vendor only its own products, suborders and shipments.

Ranking inside a group: exact match of a code (SKU, UPC, order number, tracking number...),
then a code or title that starts with the text, then a match anywhere. Several words must all
match. On PostgreSQL the product and device columns have trigram indexes (catalog 0052,
devices 0006), so "anywhere" stays fast on large catalogs.
"""
from django.db.models import CharField, Case, IntegerField, Q, Value, When
from django.db.models.functions import Cast
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

MIN_LENGTH, MAX_LENGTH, MAX_WORDS = 2, 100, 6
DEFAULT_LIMIT, MAX_LIMIT, COUNT_CAP = 5, 20, 50


def _role(user):
    from apps.routing.order_filters import caller_role
    return caller_role(user)


def _allowed(user, capability):
    if capability is None or getattr(user, "is_cixci_admin", False):
        return True
    from apps.tenant.services import check_access
    return check_access(user, capability).granted


def _scoped(viewset_class, request):
    """The queryset the page's own list endpoint would return for this user (rows only, no joins)."""
    view = viewset_class()
    view.request, view.args, view.kwargs, view.action, view.format_kwarg = request, (), {}, "list", None
    view.headers = {}
    return view.get_queryset().select_related(None).prefetch_related(None)


def _match(qs, words, fields):
    """Every word must appear in at least one of the fields."""
    for word in words:
        any_field = Q()
        for field in fields:
            any_field |= Q(**{f"{field}__icontains": word})
        qs = qs.filter(any_field)
    return qs


def _ranked(qs, term, codes, title):
    """0 = a code equals the text, 1 = a code or the title starts with it, 2 = anywhere."""
    exact, prefix = Q(), Q(**{f"{title}__istartswith": term})
    for field in codes:
        exact |= Q(**{f"{field}__iexact": term})
        prefix |= Q(**{f"{field}__istartswith": term})
    rank = Case(When(exact, then=Value(0)), When(prefix, then=Value(1)), default=Value(2), output_field=IntegerField())
    return qs.annotate(_search_rank=rank).order_by("_search_rank", title)


def _page(qs, limit):
    rows = list(qs[:limit])
    count = len(rows) if len(rows) < limit else qs[:COUNT_CAP + 1].count()
    return rows, min(count, COUNT_CAP), count > COUNT_CAP


def _best_rank(rows):
    return getattr(rows[0], "_search_rank", 2) if rows else 3


# ─── Groups ─────────────────────────────────────────────────────────────────────

def search_products(request, term, words, limit):
    from apps.catalog.api import ProductViewSet
    if not _allowed(request.user, "catalog.product.list"):
        return None
    qs = _scoped(ProductViewSet, request)
    qs = _ranked(_match(qs, words, ("name", "sku", "upc", "brand", "series")), term, ("sku", "upc"), "name")
    rows, count, more = _page(qs.only("id", "name", "sku", "upc", "brand", "status", "vendor_company_reference"), limit)
    vendors = {}
    if _role(request.user) == "admin":
        from apps.tenant.models import Company
        vendors = dict(Company.objects.filter(id__in={r.vendor_company_reference for r in rows}).values_list("id", "name"))
    items = [{
        "id": str(p.id), "title": p.name,
        "subtitle": " · ".join(filter(None, [f"SKU {p.sku}", p.upc and f"UPC {p.upc}", p.brand,
                                            vendors.get(p.vendor_company_reference), p.status])),
    } for p in rows]
    return {"type": "products", "label": "Products", "items": items, "count": count, "more": more, "rank": _best_rank(rows)}


def search_orders(request, term, words, limit):
    from apps.routing.api import OrderViewSet
    from apps.routing.order_filters import _search
    role = _role(request.user)
    vendor_id = request.user.entity.company_id if role == "vendor" else None
    qs = _search(_scoped(OrderViewSet, request), " ".join(words), vendor_id).distinct()
    qs = _ranked(qs, term, ("order_id", "buyer_order_number_reference"), "order_id")
    rows, count, more = _page(qs.only("id", "order_id", "buyer_order_number_reference", "status", "placed_at"), limit)
    items = [{
        "id": str(o.id), "order_id": str(o.id), "title": o.order_id or o.buyer_order_number_reference or str(o.id),
        "subtitle": " · ".join(filter(None, [o.buyer_order_number_reference and f"Buyer order {o.buyer_order_number_reference}",
                                            o.status.replace("_", " "), o.placed_at and o.placed_at.strftime("%Y-%m-%d")])),
    } for o in rows]
    return {"type": "orders", "label": "Orders", "items": items, "count": count, "more": more, "rank": _best_rank(rows)}


def search_shipments(request, term, words, limit):
    from apps.fulfillment.api import FulfillmentHandoffViewSet
    from apps.routing.models import RoutedSuborder
    if not _allowed(request.user, "fulfillment.handoff.list"):
        return None
    role = _role(request.user)
    # A buyer finds a shipment by its tracking number, never by the vendor's own order number.
    fields = ("tracking_number", "shipping_carrier") if role == "buyer" else (
        "tracking_number", "shipping_carrier", "vendor_order_number")
    qs = _scoped(FulfillmentHandoffViewSet, request).exclude(tracking_number__isnull=True, vendor_order_number__isnull=True)
    qs = _ranked(_match(qs, words, fields), term, fields[:1] + fields[2:], "tracking_number")
    rows, count, more = _page(qs.only("id", "tracking_number", "shipping_carrier", "vendor_order_number", "status",
                                      "routed_suborder_reference"), limit)
    orders = dict(RoutedSuborder.objects.filter(id__in={r.routed_suborder_reference for r in rows}).values_list(
        "id", "order_id"))
    order_names = {}
    if orders:
        from apps.routing.models import Order
        order_names = dict(Order.objects.filter(id__in=set(orders.values())).values_list("id", "order_id"))
    items = []
    for h in rows:
        order_id = orders.get(h.routed_suborder_reference)
        items.append({
            "id": str(h.id), "order_id": str(order_id) if order_id else None,
            "title": h.tracking_number or (role != "buyer" and h.vendor_order_number) or "Shipment",
            "subtitle": " · ".join(filter(None, [h.shipping_carrier, h.status.replace("_", " "),
                                                order_id and f"Order {order_names.get(order_id) or order_id}"])),
        })
    return {"type": "shipments", "label": "Shipments", "items": items, "count": count, "more": more, "rank": _best_rank(rows)}


def search_devices(request, term, words, limit):
    from apps.devices.views import DeviceViewSet
    if not _allowed(request.user, "devices.device.list"):
        return None
    qs = _scoped(DeviceViewSet, request).select_related("manufacturer", "device_type")
    qs = _ranked(_match(qs, words, ("name", "model_number", "sku", "manufacturer__name")), term,
                 ("model_number", "sku"), "name")
    rows, count, more = _page(qs, limit)
    items = [{
        "id": str(d.id), "title": f"{d.manufacturer.name} {d.name}",
        "subtitle": " · ".join(filter(None, [d.model_number and f"Model {d.model_number}", d.device_type.name,
                                            d.lifecycle_status.replace("_", " ")])),
    } for d in rows]
    return {"type": "devices", "label": "Devices", "items": items, "count": count, "more": more, "rank": _best_rank(rows)}


def search_purchase_orders(request, term, words, limit):
    from apps.shared_api import PurchaseOrderViewSet
    if not _allowed(request.user, "procurement.po.list"):
        return None
    qs = _ranked(_match(_scoped(PurchaseOrderViewSet, request).exclude(po_number=""), words, ("po_number",)),
                 term, ("po_number",), "po_number")
    rows, count, more = _page(qs.only("id", "po_number", "status", "total_amount", "currency"), limit)
    items = [{
        "id": str(po.id), "title": po.po_number,
        "subtitle": " · ".join(filter(None, [po.status.replace("_", " "),
                                            po.total_amount is not None and f"{po.currency} {po.total_amount:.2f}"])),
    } for po in rows]
    return {"type": "purchase_orders", "label": "Purchase orders", "items": items, "count": count, "more": more, "rank": _best_rank(rows)}


def search_invoices(request, term, words, limit):
    from apps.invoicing.api import InvoiceViewSet
    digits = term.lstrip("#").strip()
    if not digits.isdigit() or not _allowed(request.user, "invoicing.invoice.list"):
        return None
    qs = _scoped(InvoiceViewSet, request).annotate(_number=Cast("invoice_number", CharField()))
    qs = qs.filter(_number__startswith=digits)
    qs = qs.annotate(_search_rank=Case(When(_number=digits, then=Value(0)), default=Value(1),
                                       output_field=IntegerField())).order_by("_search_rank", "invoice_number")
    rows, count, more = _page(qs.only("id", "invoice_number", "invoice_type", "status", "grand_total", "currency"), limit)
    items = [{
        "id": str(i.id), "title": f"Invoice #{i.invoice_number}",
        "subtitle": " · ".join(filter(None, [i.invoice_type.replace("_", " "), i.status.replace("_", " "),
                                            f"{i.currency} {i.grand_total:.2f}"])),
    } for i in rows]
    return {"type": "invoices", "label": "Invoices", "items": items, "count": count, "more": more, "rank": _best_rank(rows)}


def search_companies(request, term, words, limit):
    from apps.tenant.models import Company
    if _role(request.user) != "admin":
        return None  # the Companies list is admin-only
    qs = _ranked(_match(Company.objects.all(), words, ("name", "display_name", "slug", "primary_contact_email")),
                 term, ("slug",), "name")
    rows, count, more = _page(qs.only("id", "name", "company_type", "status"), limit)
    items = [{"id": str(c.id), "title": c.name,
              "subtitle": " · ".join(filter(None, [c.company_type.replace("_", " "), c.status]))} for c in rows]
    return {"type": "companies", "label": "Companies", "items": items, "count": count, "more": more, "rank": _best_rank(rows)}


def search_users(request, term, words, limit):
    from apps.tenant.models import User
    user = request.user
    qs = User.objects.filter(is_active=True)
    if _role(user) != "admin":
        # Same people as the Users page: members of the caller's company.
        company = getattr(user, "company", None)
        if company is None:
            return None
        qs = qs.filter(Q(company_memberships__company=company) | Q(entity__company=company)).distinct()
    qs = _ranked(_match(qs, words, ("email", "first_name", "last_name")), term, ("email",), "email")
    rows, count, more = _page(qs.only("id", "email", "first_name", "last_name"), limit)
    items = [{"id": str(u.id), "email": u.email,
              "title": " ".join(filter(None, [u.first_name, u.last_name])) or u.email, "subtitle": u.email} for u in rows]
    return {"type": "users", "label": "Users", "items": items, "count": count, "more": more, "rank": _best_rank(rows)}


GROUPS = {
    "products": search_products, "orders": search_orders, "shipments": search_shipments,
    "devices": search_devices, "purchase_orders": search_purchase_orders, "invoices": search_invoices,
    "companies": search_companies, "users": search_users,
}


_ITEM = inline_serializer("GlobalSearchItem", {
    "id": serializers.CharField(), "title": serializers.CharField(), "subtitle": serializers.CharField(required=False),
    "order_id": serializers.CharField(required=False, allow_null=True), "email": serializers.CharField(required=False)})
_RESPONSE = inline_serializer("GlobalSearchResponse", {
    "query": serializers.CharField(),
    "groups": inline_serializer("GlobalSearchGroup", {
        "type": serializers.ChoiceField(choices=list(GROUPS)), "label": serializers.CharField(),
        "items": _ITEM.__class__(many=True), "count": serializers.IntegerField(), "more": serializers.BooleanField()},
        many=True)})


class GlobalSearchView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Global search across the records the caller may list",
        parameters=[
            OpenApiParameter("q", str, required=True, description="Search text (2 to 100 characters)."),
            OpenApiParameter("type", str, enum=list(GROUPS), description="Only this group."),
            OpenApiParameter("limit", int, description=f"Results per group, 1 to {MAX_LIMIT} (default {DEFAULT_LIMIT})."),
        ],
        responses=_RESPONSE)
    def get(self, request):
        term = " ".join(str(request.query_params.get("q", "")).split())[:MAX_LENGTH]
        if len(term) < MIN_LENGTH:
            return Response({"query": term, "groups": []})
        wanted = request.query_params.get("type")
        if wanted and wanted not in GROUPS:
            raise ValidationError({"type": f"Unknown group. Use one of: {', '.join(GROUPS)}."})
        try:
            limit = max(1, min(int(request.query_params.get("limit", DEFAULT_LIMIT)), MAX_LIMIT))
        except ValueError:
            limit = DEFAULT_LIMIT
        words = term.split()[:MAX_WORDS]
        groups = []
        for name, search in GROUPS.items():
            if wanted and name != wanted:
                continue
            group = search(request, term, words, limit)
            if group and group["items"]:
                groups.append(group)
        # A group with an exact or starts-with match comes before groups that match only inside a
        # word ("1001" shows order 1001-... before products whose UPC contains 1001).
        groups.sort(key=lambda group: group.pop("rank"))
        return Response({"query": term, "groups": groups})
