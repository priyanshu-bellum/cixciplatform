"""Order list search and filters (TASK-050).

GET /api/v1/routing/orders/ takes these optional query parameters, combined with AND,
on top of the caller's existing scope (admin: all, buyer user: own orders, vendor:
orders holding its suborders):

  search          words matched against order ID, buyer order number, PO number and
                  customer name/email; every word must match. Vendors match only
                  their own suborders.
  status          one or more order statuses, comma separated.
  placed_from/to  ISO datetime, or YYYY-MM-DD (whole day, server time zone); inclusive.
  attention       vendor_refused | vendor_issue | any (admin and buyer users).
  vendor_company  vendor company ID (admin only; buyers never see vendor names).
  buyer_company   buyer company ID (admin only).
"""
import uuid
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework.exceptions import ValidationError

from .models import RoutedSuborder, RoutingStatus, ShippingCorrection

FILTER_PARAMS = ('search', 'status', 'placed_from', 'placed_to', 'attention', 'vendor_company', 'buyer_company')
ATTENTION_VALUES = ('vendor_refused', 'vendor_issue', 'any')
# Customer fields searched in a suborder's customer_shipping (both stored key styles).
CUSTOMER_KEYS = ('first_name', 'customer_first_name', 'last_name', 'customer_last_name', 'email', 'customer_email')
MAX_SEARCH_WORDS = 5


def caller_role(user):
    # Same admin test as OrderViewSet.get_queryset.
    if getattr(user, 'is_cixci_admin', False) or getattr(getattr(user, 'company', None), 'company_type', None) == 'cixci_internal':
        return 'admin'
    company = getattr(getattr(user, 'entity', None), 'company', None)
    return 'vendor' if company is not None and company.company_type == 'vendor' else 'buyer'


def _company_id(value, name):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise ValidationError({name: 'Must be a company ID.'})


def _moment(value, name, end):
    try:
        # parse_datetime also reads a bare date as midnight, so tell the two forms apart first.
        day = parse_date(value) if len(value) == 10 else None
        moment = None if day else parse_datetime(value)
    except ValueError:
        day = moment = None
    if day:
        moment = datetime.combine(day + timedelta(days=1) if end else day, time.min)
        return timezone.make_aware(moment), end  # end of day is exclusive
    if moment is None:
        raise ValidationError({name: 'Use YYYY-MM-DD or an ISO datetime.'})
    if timezone.is_naive(moment):
        moment = timezone.make_aware(moment)
    return moment, False


def _search(qs, text, vendor_id):
    words = text.split()[:MAX_SEARCH_WORDS]
    suborders = RoutedSuborder.objects.all()
    corrections = ShippingCorrection.objects.all()
    if vendor_id:
        # A vendor finds orders only through its own suborders' data.
        suborders = suborders.filter(vendor_company_reference=vendor_id)
        corrections = corrections.filter(suborder__vendor_company_reference=vendor_id)
    for word in words:
        sub_match = (Q(routing_snapshot__buyer_order_number__icontains=word)
                     | Q(routing_snapshot__po_number__icontains=word)
                     | Q(supplier_dispatch__po_number__icontains=word))
        correction_match = Q()
        for key in CUSTOMER_KEYS:
            sub_match |= Q(**{f'routing_snapshot__customer_shipping__{key}__icontains': word})
            correction_match |= Q(**{f'customer_shipping__{key}__icontains': word})
        order_match = Q(order_id__icontains=word) | Q(buyer_order_number_reference__icontains=word)
        if not vendor_id:
            order_match |= Q(id__in=_exact_uuid(word))
        qs = qs.filter(order_match
                       | Q(id__in=suborders.filter(sub_match).values('order_id'))
                       | Q(id__in=corrections.filter(correction_match).values('order_id')))
    return qs


def _exact_uuid(word):
    """Orders without an order_id are listed by their UUID; let a pasted UUID find them."""
    try:
        return [uuid.UUID(word)]
    except ValueError:
        return []


def _attention_order_ids(state):
    from apps.integration.commerce_models import SupplierOrderDispatch
    from apps.integration.order_submission import shipping_correctable

    wanted = set()
    candidates = SupplierOrderDispatch.objects.filter(status__in=('failed', 'configuration_required'))
    for dispatch in candidates.select_related('suborder'):
        # Same rule as the buyer-facing vendor_submissions state.
        refused = shipping_correctable(dispatch)
        if state == 'any' or (state == 'vendor_refused') == refused:
            wanted.add(dispatch.suborder.order_id)
    return wanted


def apply_order_filters(qs, request):
    params = request.query_params
    role = caller_role(request.user)
    vendor_id = None
    if role == 'vendor':
        vendor_id = request.user.entity.company_id

    # Buyers never see vendor names (TASK-052), so they get no vendor filter either.
    unavailable = {'vendor': ('attention', 'vendor_company', 'buyer_company'),
                   'buyer': ('vendor_company', 'buyer_company')}.get(role, ())
    for name in unavailable:
        if params.get(name):
            raise ValidationError({name: 'This filter is not available for your account.'})

    text = (params.get('search') or '').strip()
    if text:
        qs = _search(qs, text, vendor_id)

    statuses = [value.strip() for value in (params.get('status') or '').split(',') if value.strip()]
    if statuses:
        unknown = sorted(set(statuses) - set(RoutingStatus.values))
        if unknown:
            raise ValidationError({'status': f'Unknown status: {", ".join(unknown)}.'})
        qs = qs.filter(status__in=statuses)

    start = end = None
    if params.get('placed_from'):
        start, _ = _moment(params['placed_from'], 'placed_from', end=False)
        qs = qs.filter(placed_at__gte=start)
    if params.get('placed_to'):
        end, exclusive = _moment(params['placed_to'], 'placed_to', end=True)
        qs = qs.filter(placed_at__lt=end) if exclusive else qs.filter(placed_at__lte=end)
    if start and end and start >= end:
        raise ValidationError({'placed_to': 'Must be after placed_from.'})

    attention = params.get('attention')
    if attention:
        if attention not in ATTENTION_VALUES:
            raise ValidationError({'attention': f'Use one of: {", ".join(ATTENTION_VALUES)}.'})
        qs = qs.filter(id__in=_attention_order_ids(attention))

    if params.get('vendor_company'):
        qs = qs.filter(routed_suborders__vendor_company_reference=_company_id(params['vendor_company'], 'vendor_company'))
    if params.get('buyer_company'):
        qs = qs.filter(company_scope_reference=_company_id(params['buyer_company'], 'buyer_company'))
    return qs.distinct()


def filter_options(request, qs):
    """Choices for the order filters, limited to what the caller can already see."""
    from apps.tenant.models import Company

    role = caller_role(request.user)
    options = {
        'statuses': [{'value': value, 'label': label} for value, label in RoutingStatus.choices],
        'attention': role != 'vendor',
        'vendors': [],
        'buyers': [],
    }
    if role == 'admin':
        vendor_ids = set(RoutedSuborder.objects.filter(order__in=qs).values_list('vendor_company_reference', flat=True))
        options['vendors'] = [{'id': str(c.id), 'name': c.name}
                              for c in Company.objects.filter(id__in=vendor_ids).order_by('name')]
    if role == 'admin':
        buyer_ids = set(qs.values_list('company_scope_reference', flat=True))
        options['buyers'] = [{'id': str(c.id), 'name': c.name}
                             for c in Company.objects.filter(id__in=buyer_ids).order_by('name')]
    return options
