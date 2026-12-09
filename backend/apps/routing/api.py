"""Order Routing — Serializers + ViewSets + URLs"""
import uuid
import decimal
import logging
from django.utils import timezone
from django.db.models import Q
from rest_framework import serializers, viewsets, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django.urls import path, include
from rest_framework.routers import DefaultRouter

from apps.tenant.mixins import CheckAccessMixin, BuyerScopedQuerysetMixin
from apps.media.utils import media_short_url
from .models import (
    Order, RoutedSuborder,
    VendorExportSchedule, VendorExportWindow,
    VendorExportBatchItem, VendorExportDeliveryEvidence,
    VendorOrderExportLog, VendorOrderReexportAttempt,
)
import re
from .buyer_view import hides_buyer_price, hides_vendor_identity, strip_buyer_price_keys, strip_vendor_keys
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field

def _backfill_order_id(instance):
    """Assign a sequential order_id to pre-migration orders. Uses DB aggregate
    instead of loading all order_ids into Python."""
    from django.db.models import Max
    from django.db.models.functions import Cast, Substr, Length
    from django.db.models import IntegerField
    from apps.tenant.models import Company

    co_slug = "cixci"
    slug_cache = instance._meta.default_manager.model.__dict__.get('_slug_cache')
    if slug_cache is None:
        slug_cache = {}
        instance._meta.default_manager.model._slug_cache = slug_cache

    if instance.buyer_reference:
        if instance.buyer_reference in slug_cache:
            co_slug = slug_cache[instance.buyer_reference]
        else:
            co = Company.objects.filter(id=instance.buyer_reference).values_list('slug', 'name').first()
            if co:
                from django.utils.text import slugify
                co_slug = co[0] or slugify(co[1] or "cixci")
            slug_cache[instance.buyer_reference] = co_slug

    numeric_ids = Order.objects.exclude(order_id__isnull=True).exclude(order_id="").filter(
        order_id__regex=r'^\d+'
    ).annotate(
        num_prefix=Cast(
            Substr('order_id', 1, Length('order_id')),
            output_field=IntegerField()
        )
    )
    max_result = numeric_ids.aggregate(max_num=Max('num_prefix'))
    max_num = max_result['max_num'] or 999
    next_num = max_num + 1
    new_order_id = f"{next_num}-{co_slug}"
    try:
        updated = Order.objects.filter(pk=instance.pk, order_id__in=[None, ""]).update(order_id=new_order_id)
        if not updated:
            instance.refresh_from_db(fields=["order_id"])
            return instance.order_id or new_order_id
    except Exception:
        pass
    return new_order_id


def upc_matches(db_upc, csv_upc):
    db_upc = (db_upc or "").strip()
    csv_upc = (csv_upc or "").strip()
    if not db_upc or not csv_upc:
        return False
    
    db_clean = re.sub(r'\D', '', db_upc).lstrip('0')
    if not db_clean:
        return False
        
    csv_clean_exact = re.sub(r'\D', '', csv_upc).lstrip('0')
    if db_clean == csv_clean_exact:
        return True
        
    if re.match(r'^\d+(\.\d+)?[eE][+-]?\d+$', csv_upc):
        try:
            parts = re.split(r'[eE]', csv_upc)
            significand = parts[0]
            exponent = int(parts[1])
            
            if '.' in significand:
                left, right = significand.split('.')
                significant_digits = left + right
            else:
                significant_digits = significand
                
            csv_clean = significant_digits.lstrip('0')
            if csv_clean and db_clean.startswith(csv_clean):
                return True
        except Exception:
            pass
            
    return False

# ─── Serializers ──────────────────────────────────────────────────────────────

class VendorSubmissionSerializer(serializers.Serializer):
    """One API vendor's answer to an accepted order (TASK-047)."""
    suborder_id = serializers.UUIDField()
    vendor_company_id = serializers.UUIDField()
    po_number = serializers.CharField()
    state = serializers.ChoiceField(choices=["sending", "sent", "waiting", "cancelled", "action_needed", "issue"])
    test_mode = serializers.BooleanField()
    reason_code = serializers.CharField(help_text="Vendor refusal code when state is action_needed")
    message = serializers.CharField(help_text="Text to show the buyer")
    vendor_message = serializers.CharField(help_text="The vendor's own reason, only for action_needed")
    can_correct_shipping = serializers.BooleanField()
    updated_at = serializers.DateTimeField(allow_null=True)


ORDER_LIST_PARAMETERS = [
    OpenApiParameter("search", str, description="Words matched against order ID, buyer order number, PO number and customer name or email; every word must match."),
    OpenApiParameter("status", str, description="One or more order statuses, comma separated (e.g. placed,shipped)."),
    OpenApiParameter("placed_from", str, description="Placed on or after: ISO datetime, or YYYY-MM-DD (UTC day)."),
    OpenApiParameter("placed_to", str, description="Placed on or before: ISO datetime, or YYYY-MM-DD (whole UTC day)."),
    OpenApiParameter("attention", str, enum=["vendor_refused", "vendor_issue", "any"],
                     description="Buyer accounts only. Orders a vendor refused (correct and resend), that could not be sent (CIXCI is resolving), or either."),
]


class ShipmentProgressSerializer(serializers.Serializer):
    vendor_count = serializers.IntegerField()
    shipped_vendor_count = serializers.IntegerField(help_text="Vendors whose shipment is shipped or delivered.")
    delivered_vendor_count = serializers.IntegerField()


class FilterChoiceSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()


class StatusChoiceSerializer(serializers.Serializer):
    value = serializers.CharField()
    label = serializers.CharField()


class OrderFilterOptionsSerializer(serializers.Serializer):
    statuses = StatusChoiceSerializer(many=True)
    attention = serializers.BooleanField(help_text="Whether the attention filter is available to the caller.")
    vendors = FilterChoiceSerializer(many=True, help_text="CIXCI admins only; empty for other callers.")
    buyers = FilterChoiceSerializer(many=True, help_text="CIXCI admins only; empty for other callers.")


class CorrectShippingSerializer(serializers.Serializer):
    """Corrected customer shipping address; the order intake field names are also accepted."""
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    address1 = serializers.CharField()
    address2 = serializers.CharField(required=False, allow_blank=True)
    city = serializers.CharField()
    state = serializers.CharField(help_text="2-letter code or full state name; must match the ZIP")
    zip_code = serializers.CharField(help_text="12345 or 12345-6789")
    email = serializers.EmailField(required=False, allow_blank=True, help_text="Kept from the order when omitted")
    country = serializers.CharField(required=False, default="US")


class CorrectShippingResultSerializer(serializers.Serializer):
    detail = serializers.CharField()
    order_id = serializers.UUIDField()
    resent_po_numbers = serializers.ListField(child=serializers.CharField())
    vendor_submissions = VendorSubmissionSerializer(many=True)


class OrderSerializer(serializers.ModelSerializer):
    buyer_name = serializers.SerializerMethodField()
    customer_name = serializers.SerializerMethodField()
    customer_details = serializers.SerializerMethodField()

    # 17 Required fields from Order Data Specification for Buyers
    vendor_id = serializers.SerializerMethodField()
    first_name = serializers.SerializerMethodField()
    last_name = serializers.SerializerMethodField()
    email = serializers.SerializerMethodField()
    address1 = serializers.SerializerMethodField()
    address2 = serializers.SerializerMethodField()
    city = serializers.SerializerMethodField()
    state = serializers.SerializerMethodField()
    zip_code = serializers.SerializerMethodField()
    sku = serializers.SerializerMethodField()
    product_name = serializers.SerializerMethodField()
    vendor_color = serializers.SerializerMethodField()
    quantity = serializers.SerializerMethodField()
    upc = serializers.SerializerMethodField()
    order_date_time = serializers.SerializerMethodField()
    buyer_id = serializers.SerializerMethodField()
    buyer_order_number = serializers.SerializerMethodField()
    order_lines = serializers.SerializerMethodField()
    # Shipping Information Data Specification for Buyers
    vendor_order = serializers.SerializerMethodField()
    shipping_carrier = serializers.SerializerMethodField()
    shipping_tracking_number = serializers.SerializerMethodField()
    shipped_date = serializers.SerializerMethodField()
    delivered_date = serializers.SerializerMethodField()
    shipping_info = serializers.SerializerMethodField()
    suborder_shipments = serializers.SerializerMethodField()
    # How many of the order's vendors have shipped / delivered so far (TASK-051)
    shipment_progress = serializers.SerializerMethodField()
    # Vendor answer to the order and whether the caller may correct and resend it (TASK-047)
    vendor_submissions = serializers.SerializerMethodField()
    needs_attention = serializers.SerializerMethodField()
    can_correct_shipping = serializers.SerializerMethodField()

    order_id = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    class Meta:
        model = Order
        fields = [
            "id", "order_id", "company_scope_reference", "buyer_reference", "buyer_entity_reference",
            "status", "pricing_snapshot_references", "placed_at", "created_at",
            "buyer_name", "customer_name", "customer_details",
            # Order Data Specification fields
            "vendor_id", "first_name", "last_name", "email",
            "address1", "address2", "city", "state", "zip_code",
            "sku", "product_name", "vendor_color", "quantity", "upc",
            "order_date_time", "buyer_id", "buyer_order_number", "order_lines",
            # Shipping Information Data Specification fields
            "vendor_order", "shipping_carrier", "shipping_tracking_number",
            "shipped_date", "delivered_date", "shipping_info",
            "suborder_shipments", "shipment_progress",
            "vendor_submissions", "needs_attention", "can_correct_shipping",
        ]
        read_only_fields = ["id", "created_at", "placed_at"]

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        if not ret.get("order_id") and getattr(instance, "order_id", None):
            ret["order_id"] = instance.order_id
        elif not ret.get("order_id"):
            ret["order_id"] = _backfill_order_id(instance)

        subs = list(instance.routed_suborders.all())
        if subs:
            all_delivered = all(s.status == "delivered" for s in subs)
            if all_delivered and instance.status != "delivered":
                Order.objects.filter(pk=instance.pk).update(status="delivered")
                ret["status"] = "delivered"
            elif all(s.status in ["shipped", "delivered"] for s in subs) and instance.status not in ["shipped", "delivered"]:
                Order.objects.filter(pk=instance.pk).update(status="shipped")
                ret["status"] = "shipped"

        request = self.context.get("request")
        if request and hasattr(request, "user") and request.user:
            user = request.user
            is_vendor = (
                hasattr(user, "company") and user.company
                and user.company.company_type == "vendor"
            )
            if hides_vendor_identity(user):
                # Buyers never see vendor names or vendor prices (TASK-052).
                for key in ("order_lines", "suborder_shipments", "vendor_submissions"):
                    strip_vendor_keys(ret.get(key))
            if is_vendor:
                ret.pop("email", None)
            if hides_buyer_price(user):
                # A vendor sees only its Vendor Wholesale price (client decision 2026-12-09).
                ret["order_lines"] = strip_buyer_price_keys(ret.get("order_lines"))

        return ret

    def _get_primary_suborder(self, obj):
        cache_key = f'_sub_{obj.pk}'
        cached = self.context.get(cache_key)
        if cached is not None:
            return cached if cached != '__none__' else None
        request = self.context.get("request")
        suborders = list(obj.routed_suborders.all())
        if request and request.user and not getattr(request.user, "is_cixci_admin", False):
            entity = getattr(request.user, "entity", None)
            company = entity.company if entity else None
            if company and getattr(company, "company_type", None) == "vendor":
                suborders = [s for s in suborders if s.vendor_company_reference == company.id]
        result = suborders[0] if suborders else None
        self.context[cache_key] = result if result else '__none__'
        return result

    def _vendor_submissions(self, obj):
        cache_key = f'_submissions_{obj.pk}'
        if cache_key not in self.context:
            request = self.context.get("request")
            user = getattr(request, "user", None)
            entity = getattr(user, "entity", None)
            if user is None or (not getattr(user, "is_cixci_admin", False)
                                and (entity is None or entity.company.company_type != "buyer")):
                # Vendors are not shown another party's refusal text.
                self.context[cache_key] = []
            else:
                from apps.integration.order_submission import order_submissions
                self.context[cache_key] = order_submissions(obj, self.context.setdefault('_vendor_names', {}))
        return self.context[cache_key]

    @extend_schema_field(VendorSubmissionSerializer(many=True))
    def get_vendor_submissions(self, obj):
        return self._vendor_submissions(obj)

    @extend_schema_field(serializers.BooleanField())
    def get_needs_attention(self, obj):
        return any(item["state"] in ("action_needed", "issue") for item in self._vendor_submissions(obj))

    @extend_schema_field(serializers.BooleanField())
    def get_can_correct_shipping(self, obj):
        request = self.context.get("request")
        if not request or not any(item["can_correct_shipping"] for item in self._vendor_submissions(obj)):
            return False
        from .shipping_correction import correction_source
        return correction_source(request, obj) is not None

    def _get_customer_shipping(self, obj):
        sub = self._get_primary_suborder(obj)
        if not sub:
            return {}
        cache_key = f'_shipping_{sub.pk}'
        if cache_key not in self.context:
            from .acceptance import current_customer_shipping
            self.context[cache_key] = current_customer_shipping(sub)
        return self.context[cache_key]

    def _get_order_lines(self, obj):
        if obj.mapping_contract_version:
            rows = obj.accepted_lines.select_related('suborder').all()
            user = getattr(self.context.get('request'), 'user', None)
            if user and not user.is_cixci_admin and user.company and user.company.company_type == 'vendor':
                rows = rows.filter(supplier_reference=user.company.pk)
            return [{**line.source_snapshot, 'accepted_line_id':str(line.pk)} for line in rows]
        sub = self._get_primary_suborder(obj)
        # If routing snapshot has order_lines, enrich them with vendor name and pricing
        if sub and isinstance(sub.routing_snapshot, dict) and sub.routing_snapshot.get("order_lines"):
            from apps.tenant.models import Company
            from apps.catalog.models import Product
            enriched = []
            vendor_cache = {}
            for line in sub.routing_snapshot["order_lines"]:
                # Resolve vendor_name if missing
                if not line.get("vendor_name") and line.get("vendor_id"):
                    vid = line["vendor_id"]
                    if vid not in vendor_cache:
                        co = Company.objects.filter(id=vid).first()
                        vendor_cache[vid] = co.name if co else None
                    line["vendor_name"] = vendor_cache[vid]
                # Resolve price/total from product if missing
                if line.get("unit_price_snapshot") is None or line.get("line_total") is None:
                    prod = Product.objects.filter(pk=line.get('product_reference')).first() if line.get('product_reference') else None
                    if prod:
                        effective_price = prod.buyer_wholesale_price
                        if effective_price is None:
                            effective_price = prod.vendor_wholesale_price_amount
                        if effective_price is not None:
                            qty = line.get("quantity", 1)
                            line.setdefault("unit_price_snapshot", float(effective_price))
                            # line_total = Buyer Wholesale × qty, never MSRP × qty (client decision 2026-12-09).
                            line.setdefault("line_total", float(effective_price) * qty)
                # Resolve MSRP from product if missing
                if line.get("msrp_snapshot") is None:
                    same_sku = Product.objects.filter(sku=line.get("sku"))
                    if line.get("vendor_id"):
                        same_sku = same_sku.filter(vendor_company_reference=line["vendor_id"])
                    prod = same_sku.first()
                    if prod and prod.msrp:
                        line["msrp_snapshot"] = float(prod.msrp)
                enriched.append(line)
            return enriched
        from apps.procurement.models import PurchaseOrderLine
        from apps.catalog.models import Product
        from apps.tenant.models import Company
        lines = PurchaseOrderLine.objects.filter(purchase_order_id=obj.id)
        res = []
        vendor_cache = {}
        for l in lines:
            prod = Product.objects.filter(id=l.product_reference).first()
            vendor_id = str(prod.vendor_company_reference) if prod else (str(sub.vendor_company_reference) if sub else "")
            # Resolve vendor name
            vendor_name = None
            if vendor_id and vendor_id not in vendor_cache:
                co = Company.objects.filter(id=vendor_id).first()
                vendor_cache[vendor_id] = co.name if co else None
            vendor_name = vendor_cache.get(vendor_id)
            res.append({
                "vendor_id": vendor_id,
                "vendor_name": vendor_name,
                "sku": prod.sku if prod else "",
                "product_name": prod.name if prod else "",
                "vendor_color": prod.color if prod else "",
                "quantity": l.quantity,
                "upc": prod.upc if prod else "",
                "unit_price_snapshot": float(l.unit_price_snapshot) if l.unit_price_snapshot else None,
                "msrp_snapshot": float(l.msrp_snapshot) if l.msrp_snapshot else (float(prod.msrp) if prod and prod.msrp else None),
                "line_total": float(l.line_total) if l.line_total else None,
            })
        return res

    def get_buyer_name(self, obj):
        from apps.tenant.models import Company
        company = Company.objects.filter(id=obj.company_scope_reference).first()
        return company.name if company else "Unknown Buyer"

    def get_customer_name(self, obj):
        cs = self._get_customer_shipping(obj)
        first_name = cs.get("customer_first_name", "") or cs.get("first_name", "")
        last_name = cs.get("customer_last_name", "") or cs.get("last_name", "")
        full = f"{first_name} {last_name}".strip()
        return full if full else "N/A"

    def get_customer_details(self, obj):
        cs = self._get_customer_shipping(obj)
        if cs:
            return {
                "first_name": cs.get("customer_first_name") or cs.get("first_name") or "",
                "last_name": cs.get("customer_last_name") or cs.get("last_name") or "",
                "address1": cs.get("address_1") or cs.get("address1") or "",
                "address2": cs.get("address_2") or cs.get("address2") or "",
                "city": cs.get("city") or "",
                "state": cs.get("state") or "",
                "zip_code": cs.get("zip") or cs.get("zip_code") or "",
            }
        return None

    def get_buyer_order_number(self, obj):
        sub = self._get_primary_suborder(obj)
        if sub and isinstance(sub.routing_snapshot, dict):
            val = sub.routing_snapshot.get("buyer_order_number") or sub.routing_snapshot.get("po_number")
            if val:
                return str(val)
        return str(obj.id)

    def get_buyer_id(self, obj):
        sub = self._get_primary_suborder(obj)
        if sub and isinstance(sub.routing_snapshot, dict) and sub.routing_snapshot.get("buyer_id"):
            return str(sub.routing_snapshot["buyer_id"])
        return str(obj.company_scope_reference or obj.buyer_reference or "")

    def get_order_date_time(self, obj):
        dt = obj.placed_at or obj.created_at
        return dt.isoformat() if hasattr(dt, "isoformat") else str(dt)

    def get_first_name(self, obj):
        cs = self._get_customer_shipping(obj)
        return cs.get("first_name") or cs.get("customer_first_name") or ""

    def get_last_name(self, obj):
        cs = self._get_customer_shipping(obj)
        return cs.get("last_name") or cs.get("customer_last_name") or ""

    def get_email(self, obj):
        cs = self._get_customer_shipping(obj)
        return cs.get("email") or cs.get("customer_email") or ""

    def get_address1(self, obj):
        cs = self._get_customer_shipping(obj)
        return cs.get("address1") or cs.get("address_1") or ""

    def get_address2(self, obj):
        cs = self._get_customer_shipping(obj)
        return cs.get("address2") or cs.get("address_2") or ""

    def get_city(self, obj):
        cs = self._get_customer_shipping(obj)
        return cs.get("city") or ""

    def get_state(self, obj):
        cs = self._get_customer_shipping(obj)
        return cs.get("state") or ""

    def get_zip_code(self, obj):
        cs = self._get_customer_shipping(obj)
        return cs.get("zip_code") or cs.get("zip") or ""

    def get_vendor_id(self, obj):
        lines = self._get_order_lines(obj)
        if lines:
            return lines[0].get("vendor_id") or ""
        sub = self._get_primary_suborder(obj)
        return str(sub.vendor_company_reference) if sub else ""

    def get_sku(self, obj):
        lines = self._get_order_lines(obj)
        return lines[0].get("sku", "") if lines else ""

    def get_product_name(self, obj):
        lines = self._get_order_lines(obj)
        return lines[0].get("product_name", "") if lines else ""

    def get_vendor_color(self, obj):
        lines = self._get_order_lines(obj)
        return lines[0].get("vendor_color", "") if lines else ""

    def get_quantity(self, obj):
        lines = self._get_order_lines(obj)
        return lines[0].get("quantity", 1) if lines else 1

    def get_upc(self, obj):
        lines = self._get_order_lines(obj)
        return lines[0].get("upc", "") if lines else ""

    def get_order_lines(self, obj):
        return self._get_order_lines(obj)

    def _get_handoff(self, obj):
        cache_key = f'_handoff_{obj.pk}'
        cached = self.context.get(cache_key)
        if cached is not None:
            return cached if cached != '__none__' else None
        try:
            from apps.fulfillment.models import FulfillmentHandoff
            sub = self._get_primary_suborder(obj)
            if not sub:
                self.context[cache_key] = '__none__'
                return None
            cache = self.context.get('_handoff_cache')
            if cache is not None:
                result = cache.get(sub.id)
                self.context[cache_key] = result if result else '__none__'
                return result
            if self.context.get('_handoff_cache_enabled') and cache is None:
                sub_ids = []
                for order in self.instance if hasattr(self.instance, '__iter__') else []:
                    for s in order.routed_suborders.all():
                        sub_ids.append(s.id)
                handoffs = {h.routed_suborder_reference: h for h in
                            FulfillmentHandoff.objects.select_related("tracker").filter(routed_suborder_reference__in=sub_ids)}
                self.context['_handoff_cache'] = handoffs
                result = handoffs.get(sub.id)
                self.context[cache_key] = result if result else '__none__'
                return result
            result = FulfillmentHandoff.objects.select_related("tracker").filter(routed_suborder_reference=sub.id).first()
            self.context[cache_key] = result if result else '__none__'
            return result
        except Exception:
            pass
        self.context[cache_key] = '__none__'
        return None

    def get_vendor_order(self, obj):
        h = self._get_handoff(obj)
        if h and h.vendor_order_number:
            return h.vendor_order_number
        sub = self._get_primary_suborder(obj)
        if sub and isinstance(sub.routing_snapshot, dict):
            if sub.routing_snapshot.get("vendor_order"):
                return str(sub.routing_snapshot.get("vendor_order"))
            if sub.routing_snapshot.get("vendor_order_number"):
                return str(sub.routing_snapshot.get("vendor_order_number"))
        return ""

    def get_shipping_carrier(self, obj):
        h = self._get_handoff(obj)
        return h.shipping_carrier if h and h.shipping_carrier else ""

    def get_shipping_tracking_number(self, obj):
        h = self._get_handoff(obj)
        return h.tracking_number if h and h.tracking_number else ""

    def get_shipped_date(self, obj):
        h = self._get_handoff(obj)
        return str(h.shipped_date) if h and h.shipped_date else None

    def get_delivered_date(self, obj):
        h = self._get_handoff(obj)
        return str(h.delivered_date) if h and h.delivered_date else None

    def get_shipping_info(self, obj):
        """Structured 8-field Shipping Information Data Specification for Buyers."""
        return {
            "buyer_order_number": self.get_buyer_order_number(obj),
            "buyer_id": self.get_buyer_id(obj),
            "vendor_order": self.get_vendor_order(obj),
            "shipping_carrier": self.get_shipping_carrier(obj),
            "shipping_tracking_number": self.get_shipping_tracking_number(obj),
            "order_status": str(obj.status).capitalize(),
            "shipped_date": self.get_shipped_date(obj),
            "delivered_date": self.get_delivered_date(obj),
            "tracking_source": self._get_handoff(obj).tracking_source if self._get_handoff(obj) else "",
            # Carrier status from the tracking provider; null until a tracker exists.
            "tracking": self._tracking(self._get_handoff(obj)),
        }

    @staticmethod
    def _tracking(handoff):
        if handoff is None:
            return None
        from apps.fulfillment.tracking import tracking_summary
        return tracking_summary(handoff)

    @extend_schema_field(ShipmentProgressSerializer)
    def get_shipment_progress(self, obj):
        subs = list(obj.routed_suborders.all())
        vendor = _vendor_company_of(getattr(self.context.get('request'), 'user', None))
        if vendor:
            subs = [s for s in subs if s.vendor_company_reference == vendor.pk]
        return {
            "vendor_count": len(subs),
            "shipped_vendor_count": sum(1 for s in subs if s.status in ("shipped", "delivered")),
            "delivered_vendor_count": sum(1 for s in subs if s.status == "delivered"),
        }

    def get_suborder_shipments(self, obj):
        """Per-suborder shipping breakdown for multi-vendor orders."""
        from apps.fulfillment.models import FulfillmentHandoff
        from apps.tenant.models import Company
        subs = list(obj.routed_suborders.all())
        vendor = _vendor_company_of(getattr(self.context.get('request'), 'user', None))
        if vendor:
            subs = [s for s in subs if s.vendor_company_reference == vendor.pk]
        sub_ids = [s.id for s in subs]
        cache = self.context.get('_handoff_cache')
        if cache is not None:
            handoffs = {sid: cache.get(sid) for sid in sub_ids}
        else:
            handoffs = {h.routed_suborder_reference: h for h in
                        FulfillmentHandoff.objects.select_related("tracker").filter(routed_suborder_reference__in=sub_ids)}

        vendor_ids = list(set(s.vendor_company_reference for s in subs))
        vendor_cache = self.context.get('_vendor_name_cache')
        if vendor_cache is None:
            vendor_cache = {}
            self.context['_vendor_name_cache'] = vendor_cache
        missing_ids = [vid for vid in vendor_ids if vid not in vendor_cache]
        if missing_ids:
            vendor_cache.update(Company.objects.filter(id__in=missing_ids).values_list('id', 'name'))
        vendors = vendor_cache

        status_map = {
            "received": "Processing", "processing": "Processing",
            "shipped": "Shipped", "delivered": "Delivered",
            "exception": "Exception",
        }
        result = []
        for sub in subs:
            h = handoffs.get(sub.id)
            result.append({
                "suborder_id": str(sub.id),
                "vendor_company_reference": str(sub.vendor_company_reference),
                "vendor_name": vendors.get(sub.vendor_company_reference, ""),
                "suborder_status": sub.status,
                "shipping_carrier": h.shipping_carrier if h else None,
                "tracking_number": h.tracking_number if h else None,
                "additional_tracking": (h.additional_tracking or []) if h else [],
                "vendor_order_number": h.vendor_order_number if h else None,
                "shipped_date": str(h.shipped_date) if h and h.shipped_date else None,
                "delivered_date": str(h.delivered_date) if h and h.delivered_date else None,
                "fulfillment_status": status_map.get(h.status, h.status.capitalize()) if h else "Pending",
                "tracking_source": h.tracking_source if h else "",
                "tracking": self._tracking(h),
            })
        return result


class OrderCreateSerializer(serializers.ModelSerializer):
    buyer_entity_id = serializers.UUIDField(required=False)
    integration_scope_id = serializers.UUIDField(required=False)
    export_mapping_id = serializers.UUIDField(required=False)
    external_listing_id = serializers.CharField(required=False, max_length=500)
    external_variant_id = serializers.CharField(required=False, max_length=500)
    # 17 Required Fields from Order Data Specification for Buyers
    vendor_id = serializers.CharField(required=False, allow_blank=True)
    first_name = serializers.CharField(required=False, allow_blank=True)
    last_name = serializers.CharField(required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    address1 = serializers.CharField(required=False, allow_blank=True)
    address2 = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    city = serializers.CharField(required=False, allow_blank=True)
    state = serializers.CharField(required=False, allow_blank=True)
    zip_code = serializers.CharField(required=False, allow_blank=True)
    sku = serializers.CharField(required=False, allow_blank=True)
    product_name = serializers.CharField(required=False, allow_blank=True)
    vendor_color = serializers.CharField(required=False, allow_blank=True)
    quantity = serializers.IntegerField(required=False, default=1)
    upc = serializers.CharField(required=False, allow_blank=True)
    order_date_time = serializers.DateTimeField(required=False, allow_null=True)
    buyer_id = serializers.CharField(required=False, allow_blank=True)
    buyer_order_number = serializers.CharField(required=False, allow_blank=True)

    order_lines = serializers.ListField(child=serializers.DictField(), required=False)

    class Meta:
        model = Order
        fields = [
            "pricing_snapshot_references",
            "buyer_entity_id", "integration_scope_id", "export_mapping_id", "external_listing_id", "external_variant_id",
            "vendor_id", "first_name", "last_name", "email",
            "address1", "address2", "city", "state", "zip_code",
            "sku", "product_name", "vendor_color", "quantity", "upc",
            "order_date_time", "buyer_id", "buyer_order_number", "order_lines",
        ]

    def validate(self, attrs):
        req_data = self.context.get("request").data if self.context.get("request") and hasattr(self.context.get("request"), "data") and isinstance(self.context.get("request").data, dict) else {}

        lines = attrs.get('order_lines')
        if lines is not None:
            if not 1 <= len(lines) <= 500:
                raise serializers.ValidationError({'order_lines':'Supply between 1 and 500 lines.'})
            for index,line in enumerate(lines):
                for name in ('sku','upc','vendor_id','supplier_id','product_id','export_mapping_id','mapping_id','external_listing_id','external_variant_id'):
                    if line.get(name) is not None and (not isinstance(line[name],str) or len(line[name])>500):
                        raise serializers.ValidationError({f'order_lines[{index}].{name}':'Supply a bounded string reference.'})

        # 1. Customer shipping fields validation
        first_name = (attrs.get("first_name") or req_data.get("first_name") or req_data.get("customer_first_name") or "").strip()
        last_name = (attrs.get("last_name") or req_data.get("last_name") or req_data.get("customer_last_name") or "").strip()
        address1 = (attrs.get("address1") or req_data.get("address1") or req_data.get("address_1") or req_data.get("shipping_address_line1") or "").strip()
        city = (attrs.get("city") or req_data.get("city") or req_data.get("shipping_city") or "").strip()
        state = (attrs.get("state") or req_data.get("state") or req_data.get("shipping_state") or "").strip()
        zip_code = (attrs.get("zip_code") or req_data.get("zip_code") or req_data.get("zip") or req_data.get("shipping_postal_code") or "").strip()

        from .acceptance import customer_shipping_errors
        errors = customer_shipping_errors({"first_name": first_name, "last_name": last_name, "address1": address1,
                                           "city": city, "state": state, "zip_code": zip_code})

        # 2. Buyer order number
        buyer_order_number = (attrs.get("buyer_order_number") or req_data.get("buyer_order_number") or "").strip()
        if not buyer_order_number:
            errors["buyer_order_number"] = ["Buyer order number is required and cannot be blank."]

        # 3. Product line items validation
        order_lines = attrs.get("order_lines") or req_data.get("order_lines")
        if order_lines and isinstance(order_lines, list):
            if len(order_lines) == 0:
                errors["order_lines"] = ["Order must contain at least one line item."]
            else:
                for idx, line in enumerate(order_lines):
                    l_sku = (line.get("sku") or "").strip()
                    l_upc = (line.get("upc") or "").strip()
                    if not l_sku and not l_upc and not any(line.get(field) for field in ('export_mapping_id','mapping_id','external_listing_id','external_variant_id')):
                        errors[f"order_lines[{idx}]"] = ["Each line item must provide either a sku or upc."]
                    try:
                        qty = int(line.get("quantity", 1))
                        if qty <= 0:
                            errors[f"order_lines[{idx}].quantity"] = ["Quantity must be at least 1."]
                    except (ValueError, TypeError):
                        errors[f"order_lines[{idx}].quantity"] = ["Quantity must be a valid integer."]
        else:
            sku = (attrs.get("sku") or req_data.get("sku") or "").strip()
            upc = (attrs.get("upc") or req_data.get("upc") or "").strip()
            if not sku and not upc and not any(attrs.get(field) for field in ('export_mapping_id','external_listing_id','external_variant_id')):
                errors["sku"] = ["Product SKU or UPC is required."]
            quantity = attrs.get("quantity") or req_data.get("quantity", 1)
            try:
                if int(quantity) <= 0:
                    errors["quantity"] = ["Quantity must be at least 1."]
            except (ValueError, TypeError):
                errors["quantity"] = ["Quantity must be a valid integer."]

        if errors:
            raise serializers.ValidationError(errors)

        return attrs

    def create(self, validated_data):
        from .acceptance import accept_order
        return accept_order(self.context['request'], validated_data)

    def to_representation(self, instance):
        return OrderSerializer(instance, context=self.context).data


class RoutedSuborderSerializer(serializers.ModelSerializer):
    class Meta:
        model = RoutedSuborder
        fields = [
            "id", "order", "vendor_company_reference",
            "status", "routing_snapshot", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class VendorExportScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorExportSchedule
        fields = [
            "id", "vendor_company_reference", "status",
            "delivery_method", "schedule_cron", "window_duration_minutes",
            "schedule_timezone", "effective_from", "effective_to", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class VendorExportWindowSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorExportWindow
        fields = [
            "id", "schedule", "vendor_company_reference",
            "status", "opens_at", "closes_at", "item_count", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class VendorExportDeliveryEvidenceSerializer(serializers.ModelSerializer):
    """
    READ-ONLY for Fulfillment/Returns.
    'confirmed' = delivery confirmed for configured method ONLY.
    Does NOT mean vendor acceptance. Fulfillment owns operational decisions.
    """
    class Meta:
        model = VendorExportDeliveryEvidence
        fields = [
            "id", "window", "vendor_company_reference",
            "status", "delivery_method",
            "confirmed_at", "failed_at", "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class VendorOrderReexportAttemptSerializer(serializers.ModelSerializer):
    triggered_by_email = serializers.SerializerMethodField()
    triggered_by_user = serializers.SerializerMethodField()
    triggered_by_company = serializers.SerializerMethodField()

    class Meta:
        model = VendorOrderReexportAttempt
        fields = [
            "id", "reexport_attempt_id", "original_export_batch", "attempt_number", "trigger_type",
            "action_type", "parent_attempt",
            "triggered_by_user", "triggered_by_user_name_snapshot", "triggered_by_email",
            "triggered_by_company", "triggered_by_company_name_snapshot", "triggered_by_role_snapshot", "reason_code", "reason_notes",
            "requested_at", "processing_started_at", "completed_at", "delivery_method",
            "delivery_destination_snapshot", "file_storage_reference", "file_checksum",
            "delivery_status", "provider_message_id", "error_code", "error_message",
            "correlation_id", "ip_address", "user_agent",
            "system_process_name", "system_process_id", "system_job_id", "system_schedule_desc"
        ]

    def get_triggered_by_email(self, obj):
        return obj.triggered_by_user.email if obj.triggered_by_user else ""

    def get_triggered_by_user(self, obj):
        return str(obj.actor_user.id) if obj.actor_user else None

    def get_triggered_by_company(self, obj):
        return str(obj.actor_company.id) if obj.actor_company else None

    def validate_trigger_type(self, value):
        if value:
            value = value.upper()
        if value not in ["USER", "SYSTEM"]:
            raise serializers.ValidationError("trigger_type must be USER or SYSTEM")
        return value


class VendorOrderExportLogSerializer(serializers.ModelSerializer):
    vendor_name = serializers.SerializerMethodField()
    buyer_name = serializers.SerializerMethodField()
    triggered_by_name = serializers.SerializerMethodField()
    reexport_attempts = VendorOrderReexportAttemptSerializer(many=True, read_only=True)

    class Meta:
        model = VendorOrderExportLog
        fields = [
            "id", "vendor_company_reference", "buyer_company_reference", "window",
            "filename", "sent_at", "order_count", "suborder_count",
            "sending_method", "recipients", "trigger_type", "triggered_by", "triggered_by_name",
            "status_before", "status_after", "csv_backup", "email_send_result",
            "is_reexport", "original_log", "audit_reference",
            "vendor_name", "buyer_name", "reexport_attempts",
            "reexport_count", "last_reexport_status", "last_reexported_at", "last_reexported_by_name",
            "triggered_by_user_name_snapshot", "triggered_by_company_name_snapshot", "triggered_by_role_snapshot",
            "ip_address", "user_agent", "correlation_id",
            "system_process_name", "system_process_id", "system_job_id", "system_schedule_desc"
        ]

    def validate_trigger_type(self, value):
        if value:
            value = value.upper()
        if value not in ["USER", "SYSTEM"]:
            raise serializers.ValidationError("trigger_type must be USER or SYSTEM")
        return value

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        request = self.context.get("request")
        if request is not None and hides_vendor_identity(request.user):
            # Buyers never see the vendor's name, its mailbox or the file named after it (TASK-052).
            for key in ("vendor_name", "recipients", "filename", "csv_backup", "triggered_by_company_name_snapshot"):
                ret.pop(key, None)
            for attempt in ret.get("reexport_attempts") or []:
                for key in ("triggered_by_company_name_snapshot", "delivery_destination_snapshot"):
                    attempt.pop(key, None)
        return ret

    def get_vendor_name(self, obj):
        from apps.tenant.models import Company
        company = Company.objects.filter(id=obj.vendor_company_reference).first()
        return company.name if company else "Unknown Vendor"

    def get_buyer_name(self, obj):
        from apps.tenant.models import Company
        company = Company.objects.filter(id=obj.buyer_company_reference).first()
        return company.name if company else "Unknown Buyer"

    def get_triggered_by_name(self, obj):
        if obj.triggered_by_user_name_snapshot:
            return obj.triggered_by_user_name_snapshot
        if obj.triggered_by:
            name = f"{obj.triggered_by.first_name} {obj.triggered_by.last_name}".strip()
            return name if name else obj.triggered_by.email
        if obj.trigger_type == "system" and obj.system_process_name:
            return obj.system_process_name
        return "System"


def _vendor_company_of(user):
    """The vendor company of a non-admin vendor user, else None."""
    if not user or getattr(user, "is_cixci_admin", False):
        return None
    company = getattr(getattr(user, "entity", None), "company", None)
    return company if company is not None and company.company_type == "vendor" else None


# ─── ViewSets ─────────────────────────────────────────────────────────────────

class OrderViewSet(BuyerScopedQuerysetMixin, viewsets.ModelViewSet):
    action_capability_map = {
        "list": "routing.order.list",
        "retrieve": "routing.order.read",
        "create": "routing.order.create",
        "update": "routing.order.update",
        "partial_update": "routing.order.update",
        "destroy": "routing.order.cancel",
        "suborders": "routing.order.read",
        "lines": "routing.order.read",
        "import_shipping": "routing.order.update",
        "manual_export": "routing.export.manage",
        "update_shipping": "routing.order.update",
        "correct_shipping": "routing.order.update",
        "filter_options": "routing.order.list",
    }
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    ordering = ["-placed_at"]

    def get_queryset(self):
        user = self.request.user
        qs = Order.objects.prefetch_related('routed_suborders', 'routed_suborders__supplier_dispatch',
                                            'routed_suborders__shipping_corrections')
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if is_admin:
            return qs
        company = getattr(user, "entity", None) and user.entity.company
        if not company:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Order access requires a company-scoped identity.")
        if company.company_type == "vendor":
            return qs.filter(
                routed_suborders__vendor_company_reference=company.id
            ).distinct()
        return qs.filter(company_scope_reference=company.id, buyer_entity_reference=user.entity_id).distinct()

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        if self.action == "list":
            from .order_filters import apply_order_filters
            queryset = apply_order_filters(queryset, self.request)
        return queryset

    @extend_schema(parameters=ORDER_LIST_PARAMETERS)
    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        return response

    @extend_schema(responses={200: OrderFilterOptionsSerializer}, summary="Choices for the order list filters")
    @action(detail=False, methods=["get"], url_path="filter-options")
    def filter_options(self, request):
        from .order_filters import filter_options
        return Response(filter_options(request, self.get_queryset()))

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.action == 'list':
            ctx['_handoff_cache_enabled'] = True
        return ctx

    def get_serializer_class(self):
        return OrderCreateSerializer if self.action == "create" else OrderSerializer

    @action(detail=True, methods=["get"])
    def suborders(self, request, pk=None):
        """List routed suborders for an order."""
        order = self.get_object()
        subs = order.routed_suborders.all()
        vendor = _vendor_company_of(request.user)
        if vendor:
            # Another vendor's lines, prices and shipping in the same order are not this vendor's data.
            subs = subs.filter(vendor_company_reference=vendor.pk)
        data = RoutedSuborderSerializer(subs, many=True).data
        if hides_vendor_identity(request.user):
            # The snapshot's lines carry the vendor name and vendor price (TASK-052).
            for row in data:
                snapshot = dict(row.get("routing_snapshot") or {})
                snapshot["order_lines"] = strip_vendor_keys([dict(line) for line in snapshot.get("order_lines") or []])
                row["routing_snapshot"] = snapshot
        elif hides_buyer_price(request.user):
            for row in data:
                snapshot = dict(row.get("routing_snapshot") or {})
                snapshot["order_lines"] = strip_buyer_price_keys(snapshot.get("order_lines"))
                row["routing_snapshot"] = snapshot
        return Response(data)

    @action(detail=True, methods=["get"])
    def lines(self, request, pk=None):
        """List lines for the original PurchaseOrder corresponding to this Order."""
        order = self.get_object()
        from apps.procurement.models import PurchaseOrderLine
        from apps.catalog.models import Product
        
        from .acceptance import order_purchase_lines
        lines = order_purchase_lines(order).order_by("created_at")

        user = self.request.user
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if not is_admin and user.entity:
            company = user.entity.company
            if company.company_type == "vendor":
                lines = lines.filter(product_reference__in=
                    Product.objects.filter(vendor_company_reference=company.id).values_list("id", flat=True)
                )
                
        # The vendor's price the order was accepted at, per product (accepted orders only).
        vendor_snapshots = {}
        if order.mapping_contract_version:
            vendor_snapshots = dict(order.accepted_lines.values_list("product_reference", "vendor_unit_price_snapshot"))

        data = []
        vendor_cache = {}  # vendor_id -> vendor_name cache to avoid N+1
        for line in lines:
            prod_name = "Unknown Product"
            sku = "N/A"
            upc = "N/A"
            color = "N/A"
            primary_image_url = None
            vendor_id = None
            vendor_name = None
            msrp_val = float(line.msrp_snapshot) if line.msrp_snapshot else None
            buyer_wholesale_price = None
            vendor_wholesale_price = None
            try:
                prod = Product.objects.get(id=line.product_reference)
                prod_name = prod.name
                sku = prod.sku
                upc = prod.upc or "N/A"
                color = prod.color or "N/A"
                if msrp_val is None and prod.msrp:
                    msrp_val = float(prod.msrp)
                # The price the order was placed at (its snapshot), not today's catalog price.
                if line.unit_price_snapshot:
                    buyer_wholesale_price = float(line.unit_price_snapshot)
                elif prod.buyer_wholesale_price is not None:
                    buyer_wholesale_price = float(prod.buyer_wholesale_price)
                if vendor_snapshots.get(line.product_reference) is not None:
                    vendor_wholesale_price = float(vendor_snapshots[line.product_reference])
                elif getattr(prod, "vendor_wholesale_price_amount", None) is not None:
                    vendor_wholesale_price = float(prod.vendor_wholesale_price_amount)

                # Vendor lookup
                if prod.vendor_company_reference:
                    vendor_id = str(prod.vendor_company_reference)
                    if vendor_id not in vendor_cache:
                        from apps.tenant.models import Company
                        vendor_co = Company.objects.filter(id=prod.vendor_company_reference).first()
                        vendor_cache[vendor_id] = vendor_co.name if vendor_co else None
                    vendor_name = vendor_cache[vendor_id]

                if prod.primary_image_reference:
                    try:
                        from apps.media.models import MediaAsset
                        asset = MediaAsset.objects.get(id=prod.primary_image_reference)
                        if asset.status == "ready":
                            primary_image_url = media_short_url(asset.id)
                    except Exception:
                        pass
                if not primary_image_url and isinstance(prod.media_references, list) and len(prod.media_references) > 0:
                    primary_image_url = prod.media_references[0]
            except Product.DoesNotExist:
                pass

            data.append({
                "id": str(line.id),
                "purchase_order": str(line.purchase_order_id),
                "product_reference": str(line.product_reference),
                "product_name": prod_name,
                "sku": sku,
                "upc": upc,
                "color": color,
                "vendor_color": color,
                "primary_image_url": primary_image_url,
                "vendor_id": vendor_id,
                "vendor_name": vendor_name,
                "quantity": line.quantity,
                "unit_price_snapshot": float(line.unit_price_snapshot),
                "buyer_wholesale_price": buyer_wholesale_price,
                "vendor_wholesale_price": vendor_wholesale_price,
                "msrp_snapshot": msrp_val,
                # Order totals are Buyer Wholesale x quantity from the order's own price
                # snapshot; the MSRP total is a reference only (client decision 2026-12-09).
                "line_total": float(line.unit_price_snapshot * line.quantity),
                "msrp_total": (msrp_val * line.quantity) if msrp_val is not None else None,
            })

        if hides_vendor_identity(user):
            # Buyers never see vendor names or vendor wholesale prices (TASK-052).
            for row in data:
                row.pop("vendor_name", None)
                row.pop("vendor_wholesale_price", None)
        elif hides_buyer_price(user):
            # Vendors get their own price and a total at that price, never the buyer's.
            data = strip_buyer_price_keys(data)
        return Response(data)

    @action(detail=True, methods=["patch"], url_path="update-shipping")
    def update_shipping(self, request, pk=None):
        """
        Update customer shipping info on a placed order's routing snapshot.

        Accepts a partial or full customer_shipping dict and merges it into
        every suborder's routing_snapshot["customer_shipping"].  Only allowed
        while the order is still in `placed` status so we never mutate an
        order that is already being processed / exported.

        Request body (all fields optional – only provided fields are updated):
        {
            "customer_first_name": "Jane",
            "customer_last_name": "Doe",
            "address_1": "456 Elm St",
            "address_2": "",
            "city": "Austin",
            "state": "TX",
            "zip": "78701",
            "country": "US",
            "email": "jane@example.com"
        }
        """
        from apps.routing.models import RoutingStatus

        order = self.get_object()

        if order.status != RoutingStatus.PLACED:
            return Response(
                {"detail": f"Cannot update shipping on an order with status '{order.status}'. Only placed orders can be updated."},
                status=400,
            )

        shipping_fields = [
            "customer_first_name", "customer_last_name",
            "first_name", "last_name",
            "address_1", "address_2",
            "city", "state", "zip", "zip_code",
            "country", "email", "customer_email",
        ]
        incoming = {k: v for k, v in request.data.items() if k in shipping_fields}
        if not incoming:
            return Response(
                {"detail": "No recognized shipping fields provided.", "accepted_fields": shipping_fields},
                status=400,
            )

        # Normalize aliases so both key styles are kept in sync
        if "first_name" in incoming and "customer_first_name" not in incoming:
            incoming["customer_first_name"] = incoming["first_name"]
        if "customer_first_name" in incoming and "first_name" not in incoming:
            incoming["first_name"] = incoming["customer_first_name"]
        if "last_name" in incoming and "customer_last_name" not in incoming:
            incoming["customer_last_name"] = incoming["last_name"]
        if "customer_last_name" in incoming and "last_name" not in incoming:
            incoming["last_name"] = incoming["customer_last_name"]
        if "zip_code" in incoming and "zip" not in incoming:
            incoming["zip"] = incoming["zip_code"]
        if "zip" in incoming and "zip_code" not in incoming:
            incoming["zip_code"] = incoming["zip"]
        if "email" in incoming and "customer_email" not in incoming:
            incoming["customer_email"] = incoming["email"]
        if "customer_email" in incoming and "email" not in incoming:
            incoming["email"] = incoming["customer_email"]

        suborders = order.routed_suborders.all()
        if not suborders.exists():
            return Response({"detail": "Order has no suborders to update."}, status=400)
        if order.mapping_contract_version:
            # Accepted shipping is immutable evidence (RoutedSuborder.save); answer instead of failing with 500.
            return Response({"detail": "This order was accepted through the order API; its shipping address is fixed at acceptance and cannot be changed here."}, status=400)

        updated_count = 0
        for sub in suborders:
            snap = sub.routing_snapshot if isinstance(sub.routing_snapshot, dict) else {}
            existing_shipping = snap.get("customer_shipping") or {}
            existing_shipping.update(incoming)
            snap["customer_shipping"] = existing_shipping
            sub.routing_snapshot = snap
            sub.save(update_fields=["routing_snapshot"])
            updated_count += 1

        import logging
        _logger = logging.getLogger(__name__)
        _logger.info(
            "Shipping updated on order %s by user %s – %d suborder(s) patched.",
            order.id, request.user, updated_count
        )
        return Response({
            "detail": f"Shipping updated on {updated_count} suborder(s).",
            "order_id": str(order.id),
            "suborders_updated": updated_count,
            "shipping": incoming,
        })

    @extend_schema(request=CorrectShippingSerializer, responses={200: CorrectShippingResultSerializer},
                   summary="Correct a shipping address a vendor refused and resend the order")
    @action(detail=True, methods=["post"], url_path="correct-shipping")
    def correct_shipping(self, request, pk=None):
        """Correct the shipping address a vendor refused and send the order to that vendor again.

        Buyer Company admin (panel), the Buyer Company API key, or CIXCI admin. Body: first_name,
        last_name, address1, address2, city, state, zip_code, optional email/country (the order
        intake aliases are accepted). Only suborders whose vendor refused the order's data are
        resent; see vendor_submissions in the order for each vendor's answer.
        """
        from .shipping_correction import correct_and_resend
        return Response(correct_and_resend(request, self.get_object()))

    @action(detail=False, methods=["post"], url_path="manual-export")
    def manual_export(self, request):
        """
        Manually export selected suborders to their manual vendor.
        """
        suborder_ids = request.data.get("suborder_ids")
        if not suborder_ids:
            return Response({"detail": "No suborder_ids provided"}, status=400)
            
        confirm = request.data.get("confirm", False)
        
        from apps.routing.models import RoutedSuborder
        from apps.tenant.models import Company
        from apps.procurement.models import PurchaseOrderLine
        from apps.catalog.models import Product
        from apps.routing.tasks import validate_line_eligibility, trigger_vendor_export
        
        eligible_suborders = []
        ineligible_suborders = []
        
        suborders_qs = RoutedSuborder.objects.filter(id__in=suborder_ids)
        user = request.user
        if not (getattr(user, "is_cixci_admin", False) or getattr(getattr(user, "company", None), "company_type", None) == "cixci_internal"):
            company = getattr(user, "entity", None) and user.entity.company
            if company is None:
                suborders_qs = suborders_qs.none()
            elif company.company_type == "vendor":
                suborders_qs = suborders_qs.filter(vendor_company_reference=company.id)
            else:
                suborders_qs = suborders_qs.filter(order__company_scope_reference=company.id)
        if not suborders_qs.exists():
            return Response({"detail": "No valid suborders found for the provided IDs"}, status=400)
            
        for sub in suborders_qs:
            try:
                vendor = Company.objects.filter(id=sub.vendor_company_reference).first()
                if not sub.order:
                    ineligible_suborders.append({
                        "id": str(sub.id),
                        "errors": ["Suborder has no associated order"]
                    })
                    continue
                buyer_company = Company.objects.filter(id=sub.order.company_scope_reference).first()
                
                if not vendor or not buyer_company:
                    ineligible_suborders.append({
                        "id": str(sub.id),
                        "errors": ["Vendor or Buyer company not found"]
                    })
                    continue
                    
                from .acceptance import suborder_purchase_lines
                lines = suborder_purchase_lines(sub)
                lines = lines.filter(product_reference__in=
                    Product.objects.filter(vendor_company_reference=vendor.id).values_list("id", flat=True)
                )
                
                if not lines.exists():
                    ineligible_suborders.append({
                        "id": str(sub.id),
                        "errors": [f"Suborder has no order lines for vendor {vendor.name}"]
                    })
                    continue
                    
                suborder_eligible = True
                errors = []
                for line in lines:
                    try:
                        product = Product.objects.get(id=line.product_reference)
                    except Product.DoesNotExist:
                        suborder_eligible = False
                        errors.append(f"Product {line.product_reference} not found in catalog")
                        continue
                        
                    is_eligible, reason = validate_line_eligibility(sub, line, product, vendor, buyer_company)
                    if not is_eligible:
                        suborder_eligible = False
                        errors.append(reason)
                        
                if suborder_eligible:
                    eligible_suborders.append(sub)
                else:
                    ineligible_suborders.append({
                        "id": str(sub.id),
                        "errors": errors
                    })
            except Exception as e:
                import traceback
                logger.error("Error evaluating suborder eligibility: %s\n%s", e, traceback.format_exc())
                ineligible_suborders.append({
                    "id": str(sub.id),
                    "errors": [f"Unexpected error: {str(e)}"]
                })
                
        preview_data = {
            "eligible_count": len(eligible_suborders),
            "ineligible_count": len(ineligible_suborders),
            "ineligible_suborders": ineligible_suborders
        }
        
        if not confirm:
            return Response({
                "preview": preview_data
            })
            
        if ineligible_suborders:
            return Response({
                "detail": "Cannot export: some selected suborders are ineligible.",
                "preview": preview_data
            }, status=400)
            
        from collections import defaultdict
        vendor_groups = defaultdict(list)
        for sub in eligible_suborders:
            vendor_groups[sub.vendor_company_reference].append(sub)
            
        # Resolve client IP and User Agent
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip_address = x_forwarded_for.split(',')[0].strip()
        else:
            ip_address = request.META.get('REMOTE_ADDR')
        user_agent = request.META.get('HTTP_USER_AGENT', '')

        for vendor_id, subs in vendor_groups.items():
            vendor = Company.objects.get(id=vendor_id)
            subs_ids = [s.id for s in subs]
            subs_qs = RoutedSuborder.objects.filter(id__in=subs_ids)
            trigger_vendor_export(
                vendor,
                trigger_type="user",
                triggered_by=request.user,
                suborders_qs=subs_qs,
                ip_address=ip_address,
                user_agent=user_agent
            )
            
        return Response({
            "detail": "Manual export initiated successfully.",
            "preview": preview_data
        })

    @action(detail=False, methods=["post"], url_path="import-shipping")
    def import_shipping(self, request):
        """
        Import shipping CSV file to update shipping tracking and status.
        Supports two-step preview and confirm workflow.
        """
        file_obj = request.FILES.get("file") or request.data.get("file")
        if not file_obj:
            return Response({
                "errors": [
                    {
                        "row": "file",
                        "errors": ["No CSV file provided"]
                    }
                ]
            }, status=400)
            
        try:
            csv_content = file_obj.read()
            if isinstance(csv_content, bytes):
                csv_content = csv_content.decode("utf-8-sig")
        except Exception as e:
            return Response({
                "errors": [
                    {
                        "row": "file",
                        "errors": [f"Failed to read file: {str(e)}"]
                    }
                ]
            }, status=400)
            
        if not csv_content.strip():
            return Response({
                "errors": [
                    {
                        "row": "file",
                        "errors": ["Uploaded file is empty"]
                    }
                ]
            }, status=400)
            
        import csv
        import io
        from datetime import datetime
        import re
        from django.db import transaction
        from django.utils import timezone
        from apps.tenant.models import Company, CompanyStatus
        from apps.fulfillment.models import FulfillmentHandoff, VendorShippingImportLog, BuyerUpdateReadySignal, BuyerUpdateKind, BuyerSignalStatus
        from apps.routing.models import RoutingStatus
        from apps.catalog.models import Product
        from apps.procurement.models import PurchaseOrderLine
        
        user = request.user
        
        # Read lines
        f = io.StringIO(csv_content)
        reader = csv.reader(f)
        try:
            headers = next(reader)
        except StopIteration:
            return Response({
                "errors": [
                    {
                        "row": "header",
                        "errors": ["No headers found in CSV file"]
                    }
                ]
            }, status=400)
            
        # Clean headers
        headers_cleaned = [h.strip() for h in headers]
        headers_lower = [h.lower() for h in headers_cleaned]
        
        field_aliases = {
            "buyer": ["buyer"],
            "first_name": ["first name", "first_name", "customer first name", "customer_first_name"],
            "last_name": ["last name", "last_name", "customer last name", "customer_last_name"],
            "address_1": ["address 1", "address_1", "address1"],
            "address_2": ["address 2", "address_2", "address2"],
            "city": ["city"],
            "state": ["state"],
            "zip": ["zip code", "zip_code", "zip"],
            "suborder": ["suborder", "suborder id", "suborder_id"],
            "sku": ["sku"],
            "upc": ["upc"],
            "quantity": ["quantity", "qty", "quantity shipped", "quantity_shipped"],
            "vendor_order_number": ["vendor confirmation number", "vendor_confirmation_number", "vendor order number", "vendor_order_number", "vendor confirmation", "vendor_confirmation"],
            "shipping_carrier": ["shipping carrier", "shipping_carrier", "carrier"],
            "tracking_number": ["shipping tracking number", "shipping_tracking_number", "tracking number", "tracking_number", "tracking"],
            "shipped_date": ["shipped date", "shipped_date", "ship date", "ship_date"],
            "delivered_date": ["delivered date", "delivered_date", "delivery date", "delivery_date"],
        }
        
        indices = {}
        for std_field, aliases in field_aliases.items():
            for alias in aliases:
                if alias in headers_lower:
                    indices[std_field] = headers_lower.index(alias)
                    break
                    
        # Check required fields
        required_fields = ["suborder", "sku", "quantity"]
        missing = [f for f in required_fields if f not in indices]
        if missing:
            return Response({
                "errors": [
                    {
                        "row": "header",
                        "errors": [f"Missing required CSV columns: {', '.join(missing)}"]
                    }
                ]
            }, status=400)
            
        def get_val(row, field, default=""):
            if field in indices:
                idx = indices[field]
                if idx < len(row):
                    return row[idx].strip()
            return default
            
        confirm_val = request.data.get("confirm", request.query_params.get("confirm", True))
        if isinstance(confirm_val, str):
            confirm = confirm_val.lower() in ["true", "1", "yes"]
        else:
            confirm = bool(confirm_val)
            
        rows_analysis = []
        has_any_rejections = False
        
        applied_count = 0
        skipped_count = 0
        rejected_count = 0
        review_required_count = 0
        
        ops_to_execute = []
        batch_trackings = {}
        
        for idx, row in enumerate(reader, 1):
            if not row or not any(row):
                continue
                
            row_errors = []
            row_status = "applied"
            issue_type = None
            
            sub = None
            matched_line = None
            
            # 1. Suborder check
            suborder_val = get_val(row, "suborder")
            if not suborder_val:
                row_errors.append("Suborder ID is missing")
                row_status = "rejected"
            else:
                try:
                    sub = RoutedSuborder.objects.get(id=suborder_val)
                except (RoutedSuborder.DoesNotExist, ValueError):
                    row_errors.append(f"Suborder {suborder_val} not found")
                    row_status = "rejected"
                    
            # 2. Permission check
            if row_status != "rejected" and sub:
                if not user.is_cixci_admin:
                    if not hasattr(user, "entity") or not user.entity or not user.entity.company:
                        row_errors.append("permission: User has no associated company")
                        row_status = "rejected"
                    elif str(sub.vendor_company_reference) != str(user.entity.company.id):
                        row_errors.append("permission: Vendor is not authorized to update this suborder")
                        row_status = "rejected"
                        
            # 3. Product & PO Line match
            if row_status != "rejected" and sub:
                sku_val = get_val(row, "sku")
                upc_val = get_val(row, "upc")
                qty_val = get_val(row, "quantity")
                
                try:
                    row_qty = int(qty_val)
                    if row_qty <= 0:
                        row_errors.append("Quantity must be greater than 0")
                        row_status = "rejected"
                except (ValueError, TypeError):
                    row_errors.append("Quantity is not numeric")
                    row_status = "rejected"
                    row_qty = None
                    
                if row_status != "rejected":
                    from .acceptance import suborder_purchase_lines
                    po_lines = suborder_purchase_lines(sub)
                    for line in po_lines:
                        try:
                            prod = Product.objects.get(id=line.product_reference)
                            if prod.sku.strip() == sku_val.strip() and upc_matches(prod.upc or "", upc_val):
                                matched_line = line
                                break
                        except Product.DoesNotExist:
                            continue
                            
                    if not matched_line:
                        row_errors.append(f"SKU/UPC mismatch: No line matching SKU {sku_val} and UPC {upc_val} in order {sub.order_id}")
                        row_status = "rejected"
                    else:
                        if row_qty > matched_line.quantity:
                            row_errors.append(f"mismatch: Quantity {row_qty} exceeds ordered quantity {matched_line.quantity}")
                            row_status = "rejected"
                            
            # 4. Locked Fields check
            if row_status != "rejected" and sub:
                buyer_val = get_val(row, "buyer")
                buyer_company = Company.objects.filter(id=sub.order.company_scope_reference).first()
                db_buyer_name = buyer_company.name if buyer_company else ""
                if buyer_val.strip().lower() != db_buyer_name.strip().lower():
                    row_errors.append(f"mismatch: Buyer {buyer_val} does not match original {db_buyer_name}")
                    row_status = "rejected"
                    
                from .acceptance import current_customer_shipping, customer_shipping_fields
                shipping = customer_shipping_fields(current_customer_shipping(sub))
                db_first_name = shipping.get("customer_first_name") or ""
                db_last_name = shipping.get("customer_last_name") or ""
                db_address_1 = shipping.get("address_1") or ""
                db_address_2 = shipping.get("address_2") or ""
                db_city = shipping.get("city") or ""
                db_state = shipping.get("state") or ""
                db_zip = shipping.get("zip") or ""
                
                first_name_val = get_val(row, "first_name")
                last_name_val = get_val(row, "last_name")
                address_1_val = get_val(row, "address_1")
                address_2_val = get_val(row, "address_2")
                city_val = get_val(row, "city")
                state_val = get_val(row, "state")
                zip_val = get_val(row, "zip")
                
                if first_name_val.strip().lower() != db_first_name.strip().lower():
                    row_errors.append(f"mismatch: First Name {first_name_val} does not match original {db_first_name}")
                    row_status = "rejected"
                if last_name_val.strip().lower() != db_last_name.strip().lower():
                    row_errors.append(f"mismatch: Last Name {last_name_val} does not match original {db_last_name}")
                    row_status = "rejected"
                if address_1_val.strip().lower() != db_address_1.strip().lower():
                    row_errors.append(f"mismatch: Address 1 {address_1_val} does not match original {db_address_1}")
                    row_status = "rejected"
                if address_2_val.strip().lower() != db_address_2.strip().lower():
                    row_errors.append(f"mismatch: Address 2 {address_2_val} does not match original {db_address_2}")
                    row_status = "rejected"
                if city_val.strip().lower() != db_city.strip().lower():
                    row_errors.append(f"mismatch: City {city_val} does not match original {db_city}")
                    row_status = "rejected"
                if state_val.strip().lower() != db_state.strip().lower():
                    row_errors.append(f"mismatch: State {state_val} does not match original {db_state}")
                    row_status = "rejected"
                if zip_val.strip().lower() != db_zip.strip().lower():
                    row_errors.append(f"mismatch: Zip Code {zip_val} does not match original {db_zip}")
                    row_status = "rejected"
                    
            # 5. Extract Shipping Confirmation fields and parse dates
            if row_status != "rejected" and sub:
                row_vendor_order = get_val(row, "vendor_order_number")
                row_carrier = get_val(row, "shipping_carrier")
                row_tracking = get_val(row, "tracking_number")
                row_shipped_date = get_val(row, "shipped_date")
                row_delivered_date = get_val(row, "delivered_date")
                
                try:
                    handoff = FulfillmentHandoff.objects.get(routed_suborder_reference=sub.id)
                    db_carrier = handoff.shipping_carrier or ""
                    db_tracking = handoff.tracking_number or ""
                    db_vendor_order = handoff.vendor_order_number or ""
                    db_shipped = handoff.shipped_date
                    db_delivered = handoff.delivered_date
                    db_status = handoff.status
                except FulfillmentHandoff.DoesNotExist:
                    handoff = None
                    db_carrier = ""
                    db_tracking = ""
                    db_vendor_order = ""
                    db_shipped = None
                    db_delivered = None
                    db_status = "received"
                    
                def _parse_date_multi(val):
                    """Parse dates in multiple formats: MM/DD/YYYY, YYYY-MM-DD, MM-DD-YYYY, MM.DD.YYYY, and partial M/D."""
                    if not val:
                        return None
                    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y", "%m-%d-%Y", "%m.%d.%Y"):
                        try:
                            return datetime.strptime(val.strip(), fmt).date()
                        except ValueError:
                            continue
                    # Handle partial dates without year (e.g. "10/2", "10.2", "10-2")
                    partial = re.match(r'^(\d{1,2})[/.\-](\d{1,2})$', val.strip())
                    if partial:
                        month_val, day_val = int(partial.group(1)), int(partial.group(2))
                        if 1 <= month_val <= 12 and 1 <= day_val <= 31:
                            current_year = timezone.now().year
                            try:
                                return datetime(current_year, month_val, day_val).date()
                            except ValueError:
                                pass
                    return None

                row_shipped_parsed = None
                if row_shipped_date:
                    row_shipped_parsed = _parse_date_multi(row_shipped_date)
                    if row_shipped_parsed is None:
                        row_errors.append(f"Invalid shipped date format: {row_shipped_date} (use MM/DD/YYYY)")
                        row_status = "rejected"
                    else:
                        placed_date = (sub.order.placed_at or sub.order.created_at).date()
                        today = timezone.now().date()
                        if row_shipped_parsed < placed_date:
                            row_errors.append(f"Shipped date {row_shipped_date} cannot be before order placed date {placed_date}")
                            row_status = "rejected"
                        elif row_shipped_parsed > today:
                            row_errors.append(f"Invalid chronology: Shipped Date ({row_shipped_date}) cannot be in the future")
                            row_status = "rejected"

                row_delivered_parsed = None
                if row_delivered_date:
                    row_delivered_parsed = _parse_date_multi(row_delivered_date)
                    if row_delivered_parsed is None:
                        row_errors.append(f"Invalid delivered date format: {row_delivered_date} (use MM/DD/YYYY)")
                        row_status = "rejected"
                    else:
                        placed_date = (sub.order.placed_at or sub.order.created_at).date()
                        today = timezone.now().date()
                        if row_delivered_parsed > today:
                            row_errors.append(f"Invalid chronology: Delivered Date ({row_delivered_date}) cannot be in the future")
                            row_status = "rejected"
                        elif row_delivered_parsed < placed_date:
                            row_errors.append(f"Invalid chronology: Delivered Date ({row_delivered_date}) cannot be before Order Placed Date ({placed_date})")
                            row_status = "rejected"

                effective_shipped = row_shipped_parsed if row_shipped_parsed else db_shipped
                if row_delivered_parsed and effective_shipped and row_delivered_parsed < effective_shipped:
                    row_errors.append(f"Invalid chronology: Delivered Date ({row_delivered_date}) cannot precede Shipped Date ({effective_shipped})")
                    row_status = "rejected"

                if row_status != "rejected":
                    effective_carrier = row_carrier or db_carrier
                    effective_tracking = row_tracking or db_tracking

                    if (row_shipped_parsed or effective_tracking) and not effective_carrier:
                        row_errors.append("Carrier is required when tracking number or shipped date is provided")
                        row_status = "rejected"

                    if row_shipped_parsed and not effective_tracking:
                        row_errors.append("Tracking number is required when shipped date is provided")
                        row_status = "rejected"
                        
            # 6. Out-of-order check (Skipped status)
            if row_status != "rejected" and sub:
                if db_status == "delivered" or (db_shipped and row_shipped_parsed and row_shipped_parsed < db_shipped):
                    row_status = "skipped"
                    row_errors.append("Skipped: newer or identical shipping evidence already exists")
                    
            # 7. Merge and validate shipping details (Review Required / Applied status)
            if row_status not in ["rejected", "skipped"] and sub:
                merged_carrier = row_carrier if row_carrier else db_carrier
                merged_tracking = row_tracking if row_tracking else db_tracking
                merged_vendor_order = row_vendor_order if row_vendor_order else db_vendor_order
                merged_shipped = row_shipped_parsed if row_shipped_parsed else db_shipped
                merged_delivered = row_delivered_parsed if row_delivered_parsed else db_delivered
                
                # Check 1: Tracking Missing
                if merged_shipped and (not merged_carrier or not merged_tracking):
                    row_status = "review_required"
                    issue_type = "tracking_missing"
                    row_errors.append("Tracking Missing: carrier or tracking number is missing for shipped order")
                    
                # Check 2: Tracking Invalid
                elif merged_carrier or merged_tracking:
                    accepted_carriers = ["fedex", "ups", "usps", "dhl", "ontrac", "amazon", "dhl express", "other"]
                    is_carrier_invalid = merged_carrier.lower().strip() not in accepted_carriers
                    is_tracking_invalid = not re.match(r"^[a-zA-Z0-9\- ]{5,50}$", merged_tracking.strip())
                    
                    tracking_url = request.data.get("tracking_url", "")
                    is_url_invalid = False
                    if tracking_url:
                        if not (tracking_url.lower().startswith("http://") or tracking_url.lower().startswith("https://")):
                            is_url_invalid = True
                    elif merged_carrier.lower().strip() == "other" and not merged_tracking:
                        is_url_invalid = True
                            
                    if is_carrier_invalid or is_tracking_invalid or is_url_invalid:
                        row_status = "review_required"
                        issue_type = "tracking_invalid"
                        if is_carrier_invalid:
                            row_errors.append(f"Invalid carrier: {merged_carrier}")
                        if is_tracking_invalid:
                            row_errors.append(f"Invalid tracking number format: {merged_tracking}")
                        if is_url_invalid:
                            row_errors.append(f"Other carrier requires custom tracking URL or tracking instructions")
                            
                # Check 3: Duplicate tracking number (within DB or this batch)
                if row_status not in ["review_required"] and merged_tracking:
                    # check DB
                    duplicate_exists = FulfillmentHandoff.objects.filter(
                        tracking_number=merged_tracking.strip()
                    ).exclude(routed_suborder_reference=sub.id).exists()
                    # check batch
                    if merged_tracking.strip() in batch_trackings and batch_trackings[merged_tracking.strip()] != sub.id:
                        duplicate_exists = True
                        
                    if duplicate_exists:
                        row_status = "review_required"
                        issue_type = "review_required"
                        row_errors.append(f"Duplicate tracking number: {merged_tracking} is already used on another order")
                    else:
                        batch_trackings[merged_tracking.strip()] = sub.id
                        
            # Aggregate stats
            if row_status == "rejected":
                rejected_count += 1
                has_any_rejections = True
            elif row_status == "skipped":
                skipped_count += 1
            elif row_status == "review_required":
                review_required_count += 1
                ops_to_execute.append({
                    "sub": sub,
                    "handoff": handoff,
                    "status": "review_required",
                    "issue_type": issue_type,
                    "carrier": merged_carrier,
                    "tracking": merged_tracking,
                    "vendor_order": merged_vendor_order,
                    "shipped": merged_shipped,
                    "delivered": merged_delivered
                })
            else:
                applied_count += 1
                ops_to_execute.append({
                    "sub": sub,
                    "handoff": handoff,
                    "status": "applied",
                    "carrier": merged_carrier,
                    "tracking": merged_tracking,
                    "vendor_order": merged_vendor_order,
                    "shipped": merged_shipped,
                    "delivered": merged_delivered
                })
                
            rows_analysis.append({
                "row_index": idx,
                "suborder_id": suborder_val,
                "status": row_status,
                "errors": row_errors
            })
            
        if has_any_rejections:
            formatted_errors = []
            for r in rows_analysis:
                if r["status"] == "rejected":
                    formatted_errors.append({
                        "row": r["row_index"],
                        "errors": r["errors"]
                    })
            return Response({
                "errors": formatted_errors
            }, status=400)
            
        summary = {
            "applied": applied_count,
            "skipped": skipped_count,
            "rejected": rejected_count,
            "review_required": review_required_count
        }
        
        if not confirm:
            return Response({
                "detail": "Fulfillment CSV import preview generated. Confirm to apply.",
                "confirm_required": True,
                "summary": summary,
                "rows": rows_analysis
            })
            
        # Execute updates atomically
        with transaction.atomic():
            for op in ops_to_execute:
                sub = op["sub"]
                handoff = op["handoff"]
                
                if not handoff:
                    handoff = FulfillmentHandoff.objects.create(
                        routed_suborder_reference=sub.id,
                        vendor_company_reference=sub.vendor_company_reference,
                        company_scope_reference=sub.order.company_scope_reference,
                        status="received"
                    )
                    
                if op["carrier"]:
                    handoff.shipping_carrier = op["carrier"]
                if op["tracking"]:
                    handoff.tracking_number = op["tracking"]
                if op["vendor_order"]:
                    handoff.vendor_order_number = op["vendor_order"]
                if op["shipped"]:
                    handoff.shipped_date = op["shipped"]
                if op["delivered"]:
                    handoff.delivered_date = op["delivered"]
                    
                if not handoff.tracking_source:
                    handoff.tracking_source = "manual_csv"
                if op["status"] == "applied":
                    handoff.status = "delivered" if op["delivered"] else "shipped"
                    handoff.save()
                    from apps.fulfillment.tracking import ensure_tracker
                    ensure_tracker(handoff)
                else: # review_required
                    handoff.status = op["issue_type"]
                    handoff.save()

                    sub.status = RoutingStatus.PROCESSING
                    sub.save()

                # Suborder, order and buyer signals follow the shipment through the
                # same service as the other shipping import, vendor API and carrier updates.
                from apps.fulfillment.tracking import sync_order_progress
                sync_order_progress(handoff)
                
            # Log
            log_vendor_id = None
            log_scope_id = None
            if ops_to_execute:
                log_vendor_id = ops_to_execute[0]["sub"].vendor_company_reference
                log_scope_id = ops_to_execute[0]["sub"].order.company_scope_reference
            else:
                if hasattr(user, "entity") and user.entity and user.entity.company:
                    log_vendor_id = user.entity.company.id
                    log_scope_id = user.entity.company.id
                else:
                    log_vendor_id = user.id
                    log_scope_id = user.id
                    
            VendorShippingImportLog.objects.create(
                vendor_company_reference=log_vendor_id,
                company_scope_reference=log_scope_id,
                uploaded_by=user if user.is_authenticated else None,
                csv_filename=getattr(file_obj, "name", "shipping_import.csv"),
                csv_content=csv_content,
                rows_applied=applied_count,
                rows_skipped=skipped_count,
                rows_rejected=rejected_count,
                rows_review_required=review_required_count,
                results_payload={
                    "rows": rows_analysis,
                    "summary": summary
                }
            )
            
        return Response({
            "success_count": applied_count + review_required_count,
            "applied_count": applied_count,
            "review_required_count": review_required_count,
            "skipped_count": skipped_count
        })


class VendorExportScheduleViewSet(CheckAccessMixin, viewsets.ModelViewSet):
    queryset = VendorExportSchedule.objects.all()
    serializer_class = VendorExportScheduleSerializer
    action_capability_map = {
        "list": "routing.export.list",
        "retrieve": "routing.export.read",
        "create": "routing.export.manage",
        "update": "routing.export.manage",
        "partial_update": "routing.export.manage",
        "destroy": "routing.export.manage",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company_reference", "status"]

    def get_queryset(self):
        user = self.request.user
        qs = VendorExportSchedule.objects.all()
        if not user.is_cixci_admin and user.entity:
            company = user.entity.company
            if company:
                if company.company_type == "vendor":
                    qs = qs.filter(vendor_company_reference=company.id)
                else:
                    qs = qs.none()
            else:
                qs = qs.none()
        return qs


class VendorExportWindowViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    queryset = VendorExportWindow.objects.select_related("schedule")
    serializer_class = VendorExportWindowSerializer
    action_capability_map = {
        "list": "routing.export.list",
        "retrieve": "routing.export.read",
    }
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vendor_company_reference", "status"]

    def get_queryset(self):
        user = self.request.user
        qs = VendorExportWindow.objects.select_related("schedule")
        if not user.is_cixci_admin and user.entity:
            company = user.entity.company
            if company:
                if company.company_type == "vendor":
                    qs = qs.filter(vendor_company_reference=company.id)
                else:
                    qs = qs.none()
            else:
                qs = qs.none()
        return qs

    @action(detail=True, methods=["get"])
    def delivery_evidence(self, request, pk=None):
        """Delivery evidence for this window (read-only reference for Fulfillment)."""
        window = self.get_object()
        try:
            return Response(VendorExportDeliveryEvidenceSerializer(window.delivery_evidence).data)
        except VendorExportDeliveryEvidence.DoesNotExist:
            return Response({"detail": "No delivery evidence yet."}, status=404)


def create_reexport_audit_and_evidence(
    event_code, description, status, company_id, actor_id,
    reexport_attempt, file_checksum, file_name, correlation_id
):
    from apps.audit.models import AuditRecord, EvidenceRecord, RetentionClass, RedactionClass, AccessClass, EvidenceStatus
    try:
        # 1. Create AuditRecord
        audit_rec = AuditRecord.objects.create(
            event_code=event_code,
            event_description=description,
            status=status,
            actor_reference=actor_id,
            company_scope_reference=company_id,
            source_module="routing",
            source_record_type="VendorOrderReexportAttempt",
            source_record_id=reexport_attempt.id,
            correlation_id=correlation_id,
            retention_class=RetentionClass.STANDARD,
            redaction_class=RedactionClass.INTERNAL_OPS,
            access_class=AccessClass.INTERNAL_OPS,
        )
        
        # 2. Create linked EvidenceRecord
        EvidenceRecord.objects.create(
            audit_record=audit_rec,
            evidence_type="file_evidence",
            evidence_status=EvidenceStatus.ACTIVE,
            source_module="routing",
            source_record_type="VendorOrderReexportAttempt",
            source_record_id=reexport_attempt.id,
            company_scope_reference=company_id,
            actor_reference=actor_id,
            evidence_hash_reference=file_checksum,
            evidence_schema_version="1.0",
            correlation_reference=correlation_id,
            retention_class=RetentionClass.STANDARD,
            redaction_class=RedactionClass.INTERNAL_OPS,
            access_class=AccessClass.INTERNAL_OPS,
        )
    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Failed to log linked audit and evidence record: {e}")


class VendorOrderExportLogViewSet(CheckAccessMixin, viewsets.ReadOnlyModelViewSet):
    queryset = VendorOrderExportLog.objects.all()
    serializer_class = VendorOrderExportLogSerializer
    ordering = ["-sent_at"]
    action_capability_map = {
        "list": "routing.export.list",
        "retrieve": "routing.export.read",
        "reexport": "routing.export.manage",
        "audit_download": "routing.export.read",
    }

    def get_queryset(self):
        user = self.request.user
        qs = VendorOrderExportLog.objects.all()
        is_admin = getattr(user, "is_cixci_admin", False) or (
            hasattr(user, "company") and user.company and user.company.company_type == "cixci_internal"
        )
        if not is_admin:
            company = getattr(user, "company", None) or (user.entity.company if getattr(user, "entity", None) else None)
            if company:
                if company.company_type == "vendor":
                    return qs.filter(vendor_company_reference=company.id)
                elif company.company_type == "buyer":
                    return qs.filter(buyer_company_reference=company.id)
                else:
                    return qs.none()
            else:
                return qs.none()
        return qs

    @action(detail=True, methods=["post"])
    def audit_download(self, request, pk=None):
        log = self.get_object()
        
        # 1. User is authenticated
        if not request.user.is_authenticated:
            return Response({"detail": "User is not authenticated."}, status=401)
            
        # 2. Check access
        from apps.tenant.services import check_access
        access = check_access(request.user, "routing.export.read")
        if not access.granted:
            return Response({"detail": f"Access denied: {access.reason} (required: routing.export.read)"}, status=403)
            
        # 3. User company filtering / CIXCI Admin scope
        if not request.user.is_cixci_admin:
            entity = getattr(request.user, "entity", None)
            company = entity.company if entity else None
            if not company:
                return Response({"detail": "User is not associated with any company."}, status=403)
            if company.id not in [log.vendor_company_reference, log.buyer_company_reference]:
                return Response({"detail": "User does not have access to the vendor or buyer represented by this batch."}, status=403)
        
        # Resolve IP Address & User Agent
        ip_address = request.META.get("HTTP_X_FORWARDED_FOR")
        if ip_address:
            ip_address = ip_address.split(",")[0].strip()
        else:
            ip_address = request.META.get("REMOTE_ADDR")
        user_agent = request.META.get("HTTP_USER_AGENT")

        # Gather user metadata snapshots
        triggered_by_user_name_snapshot = f"{request.user.first_name} {request.user.last_name}".strip() or request.user.email
        triggered_by_company = None
        triggered_by_company_name_snapshot = None
        triggered_by_role_snapshot = "User"
        
        entity = getattr(request.user, "entity", None)
        if entity and entity.company:
            triggered_by_company = entity.company
            triggered_by_company_name_snapshot = entity.company.name
            
        if request.user.is_cixci_admin:
            triggered_by_role_snapshot = "CIXCI Admin"
        elif request.user.is_staff:
            triggered_by_role_snapshot = "Staff"
        elif triggered_by_company:
            triggered_by_role_snapshot = "Vendor Representative" if triggered_by_company.company_type == "vendor" else "Buyer Representative"

        # Calculate file checksum
        import hashlib
        csv_content = log.csv_backup or ""
        file_checksum = hashlib.sha256(csv_content.encode("utf-8")).hexdigest()

        # Find latest parent attempt in chain to link
        parent_attempt = log.reexport_attempts.order_by("-attempt_number").first()

        # Create a re-export attempt record of type DOWNLOAD
        from apps.routing.models import VendorOrderReexportAttempt
        reexport_attempt = VendorOrderReexportAttempt.objects.create(
            original_export_batch=log,
            trigger_type="USER",
            action_type="DOWNLOAD",
            parent_attempt=parent_attempt,
            actor_user=request.user,
            actor_user_name_snapshot=triggered_by_user_name_snapshot,
            actor_company=triggered_by_company,
            actor_company_name_snapshot=triggered_by_company_name_snapshot,
            actor_role_snapshot=triggered_by_role_snapshot,
            reason_code="DOWNLOAD",
            reason_notes="User downloaded the CSV file",
            delivery_method="download",
            delivery_destination_snapshot="Browser Download",
            file_storage_reference=log.filename,
            file_checksum=file_checksum,
            result_status="SENT",
            correlation_id=uuid.uuid4(),
            ip_address=ip_address,
            user_agent=user_agent
        )

        # Log requested event
        create_reexport_audit_and_evidence(
            event_code="order_export.download_audited",
            description=f"CSV download audited for export log {log.id}",
            status="success",
            company_id=log.vendor_company_reference,
            actor_id=request.user.id,
            reexport_attempt=reexport_attempt,
            file_checksum=file_checksum,
            file_name=log.filename,
            correlation_id=reexport_attempt.correlation_id
        )

        # Update parent export summary
        log.reexport_count = log.reexport_attempts.count()
        log.save(update_fields=["reexport_count"])

        return Response(VendorOrderExportLogSerializer(log, context={"request": request}).data, status=201)

    @action(detail=True, methods=["post"])
    def reexport(self, request, pk=None):
        log = self.get_object()
        
        from django.utils import timezone
        import hashlib
        import base64
        import json
        from apps.tenant.models import Company, User
        from apps.notification.models import NotificationRequest, NotificationChannel, NotificationTemplate, TemplateStatus
        from apps.routing.models import ExportWindowStatus, VendorOrderReexportAttempt
        
        reason = request.data.get("reason")
        explanation = request.data.get("explanation")
        
        if not reason:
            return Response({"detail": "Re-export reason is required."}, status=400)
            
        if reason == "Other" and not explanation:
            return Response({"detail": "Explanation is required when reason is 'Other'."}, status=400)
            
        # 1. User is authenticated
        if not request.user.is_authenticated:
            return Response({"detail": "User is not authenticated."}, status=401)
            
        # 2. User has permission to re-export files
        from apps.tenant.services import check_access
        access = check_access(request.user, "routing.export.manage")
        if not access.granted:
            return Response({"detail": f"Access denied: {access.reason} (required: routing.export.manage)"}, status=403)
            
        # 3. User can access the buyer and vendor represented by the batch
        if not request.user.is_cixci_admin:
            entity = getattr(request.user, "entity", None)
            company = entity.company if entity else None
            if not company:
                return Response({"detail": "User is not associated with any company."}, status=403)
            if company.id not in [log.vendor_company_reference, log.buyer_company_reference]:
                return Response({"detail": "User does not have access to the vendor or buyer represented by this batch."}, status=403)
                
        # 4. Original stored CSV still exists
        if not log.csv_backup:
            return Response({"detail": "The original stored CSV does not exist."}, status=400)
            
        # 5. Vendor delivery configuration is valid
        try:
            vendor = Company.objects.get(id=log.vendor_company_reference)
        except Company.DoesNotExist:
            return Response({"detail": "Vendor company not found."}, status=400)
            
        if vendor.status != "active":
            return Response({"detail": "Vendor company is inactive."}, status=400)
            
        integration_mode = "api"
        if vendor.external_id:
            try:
                meta = json.loads(vendor.external_id)
                integration_mode = meta.get("integration_mode", "api")
            except Exception:
                pass
        if integration_mode != "manual":
            return Response({"detail": "Vendor integration mode is not manual."}, status=400)
            
        # 6. Original export batch has not been canceled, revoked, or restricted
        if log.window.status == ExportWindowStatus.CANCELLED:
            return Response({"detail": "The original export window has been cancelled."}, status=400)
        if log.email_send_result in ["revoked", "canceled", "restricted"]:
            return Response({"detail": f"The original export batch is {log.email_send_result}."}, status=400)
            
        # Create a re-export attempt record
        csv_bytes = log.csv_backup.encode("utf-8")
        file_checksum = hashlib.sha256(csv_bytes).hexdigest()
        
        recipient_emails = log.recipients
        if not recipient_emails:
            recipient_users = User.objects.filter(email__in=log.recipients)
            authorized_recipient_ids = []
            for u in recipient_users:
                if u.is_active:
                    if u.is_cixci_admin or (u.entity and u.entity.company_id == log.vendor_company_reference):
                        authorized_recipient_ids.append(str(u.id))
            if not authorized_recipient_ids:
                first_vendor_user = User.objects.filter(entity__company=vendor, is_active=True).first()
                if first_vendor_user:
                    recipient_emails = [first_vendor_user.email]
                else:
                    system_admin = User.objects.filter(is_superuser=True, is_active=True).first()
                    if system_admin:
                        recipient_emails = [system_admin.email]
                    else:
                        recipient_emails = ["admin@cixci.local"]
                        
        recipient_email_str = ", ".join(recipient_emails)
        
        # Get IP address and User Agent
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip_address = x_forwarded_for.split(',')[0].strip()
        else:
            ip_address = request.META.get('REMOTE_ADDR')
            
        user_agent = request.META.get('HTTP_USER_AGENT', '')
        
        # Snapshot role
        user = request.user
        if user.is_cixci_admin:
            role_snapshot = "CIXCI Admin"
        elif user.is_staff:
            role_snapshot = "Staff"
        elif user.company:
            role_snapshot = "Vendor Representative" if user.company.company_type == "vendor" else "Buyer Representative"
        else:
            role_snapshot = "User"

        parent_attempt = log.reexport_attempts.order_by("-attempt_number").first()

        reexport_attempt = VendorOrderReexportAttempt.objects.create(
            original_export_batch=log,
            attempt_number=log.reexport_attempts.count() + 1,
            trigger_type="USER",
            action_type="REEXPORT",
            parent_attempt=parent_attempt,
            triggered_by_user=user,
            triggered_by_user_name_snapshot=f"{user.first_name} {user.last_name}".strip() or user.email,
            triggered_by_company=user.company,
            triggered_by_company_name_snapshot=user.company.name if user.company else None,
            triggered_by_role_snapshot=role_snapshot,
            reason_code=reason,
            reason_notes=explanation,
            requested_at=timezone.now(),
            delivery_status="QUEUED",
            delivery_destination_snapshot=recipient_email_str,
            delivery_method=log.sending_method or "email",
            file_checksum=file_checksum,
            file_storage_reference=log.filename,
            ip_address=ip_address,
            user_agent=user_agent
        )

        # Log requested event
        create_reexport_audit_and_evidence(
            event_code="order_export.reexport_requested",
            description=f"Manual re-export requested for export log {log.id}",
            status="success",
            company_id=log.vendor_company_reference,
            actor_id=user.id,
            reexport_attempt=reexport_attempt,
            file_checksum=file_checksum,
            file_name=log.filename,
            correlation_id=reexport_attempt.correlation_id
        )
        
        # Transition attempt status to PROCESSING
        reexport_attempt.delivery_status = "PROCESSING"
        reexport_attempt.processing_started_at = timezone.now()
        reexport_attempt.save(update_fields=["result_status", "processing_started_at"])
        
        # Deliver email using NotificationRequest
        filename = log.filename
        if not filename.endswith("_REEXPORT.csv"):
            filename = filename.replace(".csv", "_REEXPORT.csv")
            
        csv_base64 = base64.b64encode(csv_bytes).decode("utf-8")
        attachments = [{
            "filename": filename,
            "content": csv_base64,
            "mime_type": "text/csv"
        }]
        
        buyer_company = Company.objects.filter(id=log.buyer_company_reference).first()
        buyer_name = buyer_company.name if buyer_company else "Unknown Buyer"
        
        recipient_users = User.objects.filter(email__in=recipient_emails)
        authorized_recipient_ids = []
        for u in recipient_users:
            if u.is_active:
                if u.is_cixci_admin or (u.entity and u.entity.company_id == log.vendor_company_reference):
                    authorized_recipient_ids.append(str(u.id))
        if not authorized_recipient_ids:
            first_vendor_user = User.objects.filter(entity__company=vendor, is_active=True).first()
            if first_vendor_user:
                authorized_recipient_ids = [str(first_vendor_user.id)]
            else:
                system_admin = User.objects.filter(is_superuser=True, is_active=True).first()
                if system_admin:
                    authorized_recipient_ids = [str(system_admin.id)]
                    
        from apps.integration.services import send_operational_vendor_email

        recipient = recipient_emails[0] if recipient_emails else None
        res = send_operational_vendor_email(
            vendor_company_id=log.vendor_company_reference,
            filename=filename,
            csv_content=csv_bytes.decode("utf-8", errors="replace"),
            recipient_email=recipient,
        )

        error_code = None
        error_message = None
        email_message_id = None

        if res.get("success"):
            email_send_result = "success"
            email_message_id = res.get("message_id", f"msg_{reexport_attempt.id}")
        else:
            email_send_result = "failed"
            error_code = "OPERATIONAL_TRANSPORT_FAILED"
            error_message = res.get("error", "Email transport failed")

            from apps.notification.services import create_notification_request
            create_notification_request(
                event_type="vendor.export_delivery_failed",
                source_module="routing",
                company_scope_reference=log.vendor_company_reference,
                recipient_ids=authorized_recipient_ids,
                safe_payload_summary={
                    "vendor_name": vendor.name,
                    "filename": filename,
                    "error_message": error_message
                },
                source_record_id=log.window.id,
            )
            
        reexport_attempt.delivery_status = "SENT" if email_send_result in ["success", "no_recipients_configured"] else "DELIVERY_FAILED"
        reexport_attempt.provider_message_id = email_message_id
        reexport_attempt.completed_at = timezone.now()
        reexport_attempt.error_code = error_code
        reexport_attempt.error_message = error_message
        reexport_attempt.save()
        
        # Update parent export summary
        log.reexport_count = log.reexport_attempts.count()
        log.last_reexport_status = reexport_attempt.delivery_status
        log.last_reexported_at = reexport_attempt.requested_at
        log.last_reexported_by_name = reexport_attempt.triggered_by_user_name_snapshot
        log.save(update_fields=[
            "reexport_count", "last_reexport_status", "last_reexported_at", "last_reexported_by_name"
        ])

        # Log completion event (sent or failed)
        if reexport_attempt.delivery_status == "SENT":
            create_reexport_audit_and_evidence(
                event_code="order_export.reexport_sent",
                description=f"Manual re-export sent successfully for export log {log.id}",
                status="success",
                company_id=log.vendor_company_reference,
                actor_id=user.id,
                reexport_attempt=reexport_attempt,
                file_checksum=file_checksum,
                file_name=log.filename,
                correlation_id=reexport_attempt.correlation_id
            )
        else:
            create_reexport_audit_and_evidence(
                event_code="order_export.reexport_failed",
                description=f"Manual re-export failed for export log {log.id}: {error_message}",
                status="failed",
                company_id=log.vendor_company_reference,
                actor_id=user.id,
                reexport_attempt=reexport_attempt,
                file_checksum=file_checksum,
                file_name=log.filename,
                correlation_id=reexport_attempt.correlation_id
            )
        
        return Response(VendorOrderExportLogSerializer(log, context={"request": request}).data, status=201)


# ─── URLs ─────────────────────────────────────────────────────────────────────

router = DefaultRouter()
router.register("orders", OrderViewSet, basename="order")
router.register("export-schedules", VendorExportScheduleViewSet, basename="export-schedule")
router.register("export-windows", VendorExportWindowViewSet, basename="export-window")
router.register("export-logs", VendorOrderExportLogViewSet, basename="export-log")

urlpatterns = [path("", include(router.urls))]
