"""What a buyer is told about sending its order to the vendor (TASK-047).

An accepted order answers the buyer before the vendor is called; the vendor's answer
arrives later on SupplierOrderDispatch. This module turns that dispatch into a
buyer-safe status, tells the buyer (in-app and webhook) when the vendor refuses the
order's data, and tells CIXCI admins about technical failures the buyer cannot fix.

User decision 2026-12-06: the vendor's own message is shown only for data refusals
(vendor 4xx validation); technical failures show a generic message to the buyer.
"""
import logging

from django.db import transaction

logger = logging.getLogger(__name__)

# Vendor answers that mean "your data is wrong": the buyer can correct and resend.
DATA_REFUSAL_STATUSES = (400, 422)
# 4xx answers after which the vendor certainly created nothing (timeouts/throttling excluded).
UNRETRYABLE_UNKNOWN = (408, 429)
SHIPPING_INCOMPLETE = 'CUSTOMER_SHIPPING_INCOMPLETE'

SENDING = ('queued', 'retrying', 'in_flight')
SENT = ('accepted', 'held', 'test_validated')
WAITING = ('preview_ready', 'review_required')

GENERIC_ISSUE = ('This order could not be sent to the vendor yet. '
                 'The CIXCI team has been notified and is resolving it.')


def http_status(dispatch):
    value = (dispatch.response_summary or {}).get('http_status')
    return value if isinstance(value, int) else None


def provider_refused(dispatch):
    """The vendor definitively did not create the order, so sending again is safe."""
    if dispatch.status == 'configuration_required':
        return True  # stopped before any request left CIXCI
    status = http_status(dispatch)
    return dispatch.status == 'failed' and status is not None and 400 <= status < 500 and status not in UNRETRYABLE_UNKNOWN


def shipping_correctable(dispatch):
    """A refusal of the order's data that a corrected shipping address can resolve."""
    if dispatch.mode == 'preview' or dispatch.status not in ('failed', 'configuration_required'):
        return False
    return dispatch.last_error_code == SHIPPING_INCOMPLETE or (
        dispatch.status == 'failed' and http_status(dispatch) in DATA_REFUSAL_STATUSES)


def submission(dispatch, vendor_name=''):
    """Buyer-safe view of one vendor dispatch."""
    test_mode = dispatch.mode == 'test'
    vendor_message = ''
    if dispatch.status in SENDING:
        state, message = 'sending', 'Sending this order to the vendor.'
    elif dispatch.status in SENT:
        state = 'sent'
        message = ('Test mode: the vendor validated this order; nothing will ship.' if dispatch.status == 'test_validated'
                   else 'The vendor accepted this order.')
    elif dispatch.status in WAITING:
        state, message = 'waiting', 'Waiting for CIXCI to confirm this order with the vendor.'
    elif dispatch.status == 'cancelled':
        state, message = 'cancelled', 'This order was cancelled with the vendor.'
    elif shipping_correctable(dispatch):
        state = 'action_needed'
        # Buyer-facing text: never the vendor's name (TASK-052), even inside its own message.
        from apps.routing.buyer_view import scrub_vendor_name
        vendor_message = scrub_vendor_name(str((dispatch.response_summary or {}).get('provider_error') or '')[:500], vendor_name)
        message = ('The vendor refused this order'
                   + (f': {vendor_message}' if vendor_message else '.')
                   + ' Correct the shipping address to send it again.')
    else:
        state, message = 'issue', GENERIC_ISSUE
    return {
        'suborder_id': str(dispatch.suborder_id),
        'vendor_company_id': str(dispatch.vendor_company_id),
        'vendor_name': vendor_name,
        'po_number': dispatch.po_number,
        'state': state,
        'test_mode': test_mode,
        'reason_code': dispatch.last_error_code if state == 'action_needed' else '',
        'message': message,
        'vendor_message': vendor_message,
        'can_correct_shipping': state == 'action_needed',
        'updated_at': dispatch.updated_at.isoformat() if dispatch.updated_at else None,
    }


def order_submissions(order, vendor_names=None):
    """Submissions for every API-dispatched suborder of an order (manual vendors have none)."""
    from .commerce_models import SupplierOrderDispatch
    names = vendor_names if vendor_names is not None else {}
    result = []
    for sub in order.routed_suborders.all():
        try:
            dispatch = sub.supplier_dispatch
        except SupplierOrderDispatch.DoesNotExist:
            continue
        key = str(dispatch.vendor_company_id)
        if key not in names:
            from apps.tenant.models import Company
            names[key] = Company.objects.filter(pk=dispatch.vendor_company_id).values_list('name', flat=True).first() or ''
        result.append(submission(dispatch, names[key]))
    return result


def _in_app(user_ids, *, company_id, event_type, title, body, link, source_id, details):
    from apps.notification.broadcast import broadcast_notification
    from apps.notification.models import InAppNotification
    for user_id in user_ids:
        row = InAppNotification.objects.create(recipient_id=user_id, company_scope_reference=company_id,
            event_type=event_type, classification='REQUIRED_OPERATIONAL', title=title, body=body,
            source_module='routing', source_record_id=source_id, link=link, audit_reference=details)
        payload = {'id': str(row.pk), 'title': row.title, 'body': row.body, 'event_type': row.event_type,
                   'link': row.link, 'is_read': False, 'created_at': row.created_at.isoformat()}
        transaction.on_commit(lambda user=user_id, data=payload: broadcast_notification(user, data))


def notify_submission_problem(dispatch_id):
    """Tell the buyer about a data refusal, or CIXCI admins about a technical failure."""
    try:
        _notify(dispatch_id)
    except Exception:
        logger.exception('Could not notify about supplier dispatch %s', dispatch_id)


def _notify(dispatch_id):
    from apps.tenant.models import Company, User
    from .commerce_models import SupplierOrderDispatch
    dispatch = SupplierOrderDispatch.objects.select_related('suborder__order').get(pk=dispatch_id)
    order = dispatch.suborder.order
    vendor_name = Company.objects.filter(pk=dispatch.vendor_company_id).values_list('name', flat=True).first() or ''
    view = submission(dispatch, vendor_name)
    if view['state'] not in ('action_needed', 'issue'):
        return
    number = order.buyer_order_number_reference or order.order_id or str(order.pk)
    prefix = 'Test: ' if view['test_mode'] else ''
    details = {'dispatch_id': str(dispatch.pk), 'po_number': dispatch.po_number, 'order_id': str(order.pk),
               'attempt': dispatch.attempt_count, 'error_code': dispatch.last_error_code}
    with transaction.atomic():
        if view['state'] == 'action_needed':
            recipients = User.objects.filter(entity_id=order.buyer_entity_reference, is_active=True,
                                             is_cixci_admin=False).values_list('pk', flat=True)
            _in_app(recipients, company_id=order.company_scope_reference, event_type='routing.order.vendor_rejected',
                    title=prefix + 'Order needs your attention', body=f'Order {number}: {view["message"]}',
                    link=f'/orders?order={order.pk}', source_id=order.pk, details=details)
            from .buyer_webhooks import queue_buyer_event
            queue_buyer_event(order.company_scope_reference, 'order.vendor_rejected', {
                'order_id': str(order.order_id or order.pk), 'cixci_order_id': str(order.pk),
                'buyer_order_number': order.buyer_order_number_reference,
                'submission': {key: value for key, value in view.items() if key != 'vendor_name'}},
                source_id=f'{dispatch.pk}:{dispatch.attempt_count}')
        else:
            admins = User.objects.filter(is_cixci_admin=True, is_active=True).values_list('pk', flat=True)
            _in_app(admins, company_id=order.company_scope_reference, event_type='integration.supplier_order.failed',
                    title=prefix + 'Vendor order not sent',
                    body=f'Order {number} to {vendor_name or "the vendor"} failed ({dispatch.last_error_code or "error"}). '
                         'See Integrations > Vendor Activity.',
                    link='/integration', source_id=order.pk, details=details)
