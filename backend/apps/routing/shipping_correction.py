"""Correct the shipping address of an accepted order the vendor refused, and resend it (TASK-047).

Who may correct (user decision 2026-12-06): a Buyer Company admin in the panel, the
Buyer Company's API key (so the buyer's own customer flow can call it), or a CIXCI admin.
Only suborders whose vendor refused the order's data are corrected and resent; the
accepted address stays immutable evidence and the correction is a new row.
"""
import json

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from .acceptance import SHIPPING_INPUT_ALIASES, current_customer_shipping, customer_shipping_errors
from .models import ShippingCorrection

# Stored with both key styles, as accepted orders and older readers expect.
STORED_KEYS = {'first_name': 'customer_first_name', 'last_name': 'customer_last_name', 'address1': 'address_1',
               'address2': 'address_2', 'zip_code': 'zip', 'email': 'customer_email'}


class CorrectionRefused(APIException):
    status_code = 400
    default_code = 'correction_refused'


def correction_source(request, order):
    """'admin', 'api' or 'panel' when this caller may correct the order; None otherwise."""
    user = request.user
    if getattr(user, 'is_cixci_admin', False):
        return 'admin'
    entity = getattr(user, 'entity', None)
    if entity is None or str(entity.company_id) != str(order.company_scope_reference) or entity.company.company_type != 'buyer':
        return None
    from apps.integration.models import CompanyAPIKey
    if isinstance(request.auth, CompanyAPIKey):
        return 'api'
    from apps.tenant.models import CompanyUserMembership
    if CompanyUserMembership.objects.filter(user=user, company_id=order.company_scope_reference, status='active',
                                            is_company_admin=True).exists():
        return 'panel'
    return None


def corrected_values(data, previous):
    values = {}
    for name, keys in SHIPPING_INPUT_ALIASES.items():
        given = next((data[key] for key in keys if key in data), None)
        values[name] = str(given).strip() if given is not None else ''
    if not values['email']:
        # Email is not part of the address; keep the accepted one when none is sent.
        values['email'] = previous.get('email') or previous.get('customer_email') or ''
    errors = customer_shipping_errors(values)
    if errors:
        raise ValidationError(errors)
    shipping = dict(previous)
    for name, value in values.items():
        shipping[name] = value
        if name in STORED_KEYS:
            shipping[STORED_KEYS[name]] = value
    shipping['country'] = data.get('country') or previous.get('country') or 'US'
    return shipping


def correct_and_resend(request, order):
    """Store the corrected address on every refused suborder and send it to the vendor again."""
    source = correction_source(request, order)
    if source is None:
        raise PermissionDenied('Only a Buyer Company admin, the Buyer Company API key or CIXCI can correct this order.')
    if not order.mapping_contract_version:
        raise CorrectionRefused('Only orders accepted through the order API are sent to vendors; use update-shipping.')
    from apps.integration.commerce_models import SupplierOrderDispatch
    from apps.integration.order_dispatch import request_supplier_dispatch
    from apps.integration.order_submission import order_submissions, shipping_correctable
    data = request.data if isinstance(request.data, dict) else {}
    resent = []
    with transaction.atomic():
        dispatches = list(SupplierOrderDispatch.objects.select_for_update(of=('self',)).select_related('suborder')
                          .filter(suborder__order=order).order_by('po_number'))
        refused = [dispatch for dispatch in dispatches if shipping_correctable(dispatch)]
        if not refused:
            raise CorrectionRefused('No vendor refused this order, so there is nothing to correct.')
        for dispatch in refused:
            previous = current_customer_shipping(dispatch.suborder)
            shipping = corrected_values(data, previous)
            ShippingCorrection.objects.create(order=order, suborder=dispatch.suborder, customer_shipping=shipping,
                                              source=source, actor=request.user, reason_code=dispatch.last_error_code)
            # The refused request is replaced, not replayed: its hash no longer applies.
            SupplierOrderDispatch.objects.filter(pk=dispatch.pk).update(request_hash='')
            try:
                request_supplier_dispatch(dispatch.suborder_id, retry=True, actor=request.user)
            except DjangoValidationError as error:
                raise CorrectionRefused(' '.join(error.messages)) from None
            resent.append(dispatch.po_number)
        from apps.audit.models import AuditRecord
        AuditRecord.objects.create(event_code='routing.order.shipping_corrected', actor_reference=request.user.pk,
            company_scope_reference=order.company_scope_reference, source_module='routing', source_record_type='Order',
            source_record_id=order.pk, status='success',
            # Field names only: the address itself is customer data.
            event_description=json.dumps({'source': source, 'po_numbers': resent,
                                          'fields': sorted(name for name in SHIPPING_INPUT_ALIASES if name != 'email')}))
    order.refresh_from_db()
    return {'detail': f'Shipping corrected and sent again to {len(resent)} vendor order(s).', 'order_id': str(order.pk),
            'resent_po_numbers': resent, 'vendor_submissions': order_submissions(order)}
