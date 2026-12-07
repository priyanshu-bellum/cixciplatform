"""Tell the buyer about each vendor's shipment as it happens (TASK-051).

order.shipment_complete / order.delivery_complete wait for every vendor of the order.
User decision 2026-12-07: the buyer must also learn each vendor's shipping update as
soon as that vendor reports it. Every path that changes a shipment (vendor API, CSV
import, carrier tracking, manual edit) runs sync_order_progress, which calls
announce_vendor_shipment here.

One announcement per (shipment, shipped|delivered, carrier, tracking number): a vendor
correcting its tracking number is announced again; a repeated scan is not.
"""
import hashlib
import logging

from django.db import transaction

logger = logging.getLogger(__name__)

SHIPPED_STATES = ('shipped', 'partially_shipped')
# Line fields the buyer may see; vendor prices stay out.
LINE_FIELDS = ('line_reference', 'sku', 'upc', 'product_name', 'vendor_color', 'quantity')


def _kind(handoff):
    if handoff.status == 'delivered':
        return 'delivered'
    return 'shipped' if handoff.status in SHIPPED_STATES else None


def _progress(order):
    from apps.routing.models import RoutingStatus
    statuses = list(order.routed_suborders.values_list('status', flat=True))
    return {
        'vendor_count': len(statuses),
        'shipped_vendor_count': sum(1 for s in statuses if s in (RoutingStatus.SHIPPED, RoutingStatus.DELIVERED)),
        'delivered_vendor_count': sum(1 for s in statuses if s == RoutingStatus.DELIVERED),
    }


def shipment_payload(handoff, suborder):
    """Buyer-facing shipment: no vendor name or vendor price (TASK-052)."""
    snapshot = suborder.routing_snapshot if isinstance(suborder.routing_snapshot, dict) else {}
    return {
        'suborder_id': str(suborder.pk),
        'vendor_company_reference': str(suborder.vendor_company_reference),
        'status': handoff.status,
        'shipping_carrier': handoff.shipping_carrier or '',
        'tracking_number': handoff.tracking_number or '',
        'additional_tracking': handoff.additional_tracking or [],
        'vendor_order_number': handoff.vendor_order_number or '',
        'shipped_date': str(handoff.shipped_date) if handoff.shipped_date else None,
        'delivered_date': str(handoff.delivered_date) if handoff.delivered_date else None,
        'lines': [{name: line.get(name) for name in LINE_FIELDS}
                  for line in snapshot.get('order_lines') or [] if isinstance(line, dict)],
    }


def announce_vendor_shipment(handoff, suborder):
    """Webhook and in-app notice for one vendor's shipment; never breaks the shipment update."""
    kind = _kind(handoff)
    if kind is None:
        return
    try:
        with transaction.atomic():
            _announce(handoff, suborder, kind)
    except Exception:
        logger.exception('Could not announce vendor shipment %s', handoff.pk)


def _announce(handoff, suborder, kind):
    from apps.integration.buyer_webhooks import queue_buyer_event
    from apps.integration.order_submission import _in_app
    from apps.notification.models import InAppNotification
    from apps.tenant.models import User

    fingerprint = hashlib.sha256('|'.join([str(handoff.pk), kind, handoff.shipping_carrier or '',
                                           handoff.tracking_number or '']).encode()).hexdigest()[:32]
    order = suborder.order
    progress = _progress(order)
    data = {
        'order_id': str(order.order_id or order.pk), 'cixci_order_id': str(order.pk),
        'buyer_order_number': order.buyer_order_number_reference, 'order_status': order.status,
        'shipment': shipment_payload(handoff, suborder), 'progress': progress,
    }
    queue_buyer_event(order.company_scope_reference, f'order.vendor_{kind}', data, source_id=fingerprint)

    event_type = f'fulfillment.order.vendor_{kind}'
    if InAppNotification.objects.filter(event_type=event_type, source_record_id=order.pk,
                                        audit_reference__fingerprint=fingerprint).exists():
        return
    number = order.buyer_order_number_reference or order.order_id or str(order.pk)
    # Buyer users never see the vendor's name (TASK-052): "a shipment", counted per vendor.
    if kind == 'delivered':
        title = 'Shipment delivered'
        body = f'Order {number}: a shipment was delivered'
        count = progress['delivered_vendor_count']
    else:
        title = 'Shipment sent'
        tracking = ' '.join(filter(None, [handoff.shipping_carrier, handoff.tracking_number]))
        body = f'Order {number}: a shipment was sent' + (f' ({tracking})' if tracking else '')
        count = progress['shipped_vendor_count']
    if progress['vendor_count'] > 1:
        body += f'. {count} of {progress["vendor_count"]} shipments {"delivered" if kind == "delivered" else "sent"}.'
    recipients = User.objects.filter(entity_id=order.buyer_entity_reference, is_active=True,
                                     is_cixci_admin=False).values_list('pk', flat=True)
    _in_app(recipients, company_id=order.company_scope_reference, event_type=event_type, title=title, body=body,
            link=f'/orders?order={order.pk}', source_id=order.pk,
            details={'fingerprint': fingerprint, 'suborder_id': str(suborder.pk), 'handoff_id': str(handoff.pk)})
