"""Buyer invoices and vendor statements generated from delivered order lines.

A line is billable when its suborder's shipment is Delivered (FulfillmentHandoff status
delivered/closed with a delivered date) inside the billing period, and it is not already
on a live document of the same kind. Prices are the order line's own snapshots taken at
acceptance (AcceptedOrderLine): Buyer Wholesale for the buyer invoice, Vendor Wholesale
for the vendor statement. Nothing is recalculated from the catalog.

Not handled here (each waits for a business decision): returns and refunds, shipping
fees, invoice numbers.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional
import uuid

from django.db import transaction

from .models import (
    Invoice, InvoiceExceptionRecord, InvoiceLine, InvoicePeriod, InvoiceRun, InvoiceStatus, InvoiceType,
)

DELIVERED_STATUSES = ("delivered", "closed")
BUYER = "buyer"
VENDOR = "vendor"
INVOICE_TYPE = {BUYER: InvoiceType.BUYER_INVOICE, VENDOR: InvoiceType.VENDOR_STATEMENT}
# A document in one of these statuses no longer bills its lines; they can be billed again.
RELEASED_STATUSES = (InvoiceStatus.VOID,)


class GenerationError(Exception):
    """A request that cannot produce a document; ``detail`` is shown to the admin."""

    def __init__(self, detail, exceptions=None):
        super().__init__(detail)
        self.detail = detail
        self.exceptions = exceptions or []


@dataclass
class BillableLine:
    accepted_line_id: uuid.UUID
    order_id: uuid.UUID
    suborder_id: uuid.UUID
    handoff_id: uuid.UUID
    buyer_company_id: uuid.UUID
    vendor_company_id: uuid.UUID
    buyer_order_number: str
    order_number: str
    product_reference: uuid.UUID
    sku: str
    upc: str
    product_name: str
    quantity: int
    buyer_unit_price: Decimal
    vendor_unit_price: Decimal
    pricing_snapshot_reference: uuid.UUID
    currency: str
    delivered_date: date

    def unit_price(self, side):
        return self.buyer_unit_price if side == BUYER else self.vendor_unit_price

    def total(self, side):
        return self.unit_price(side) * self.quantity


@dataclass
class Skipped:
    """A delivered suborder or line that cannot be billed, with the reason."""
    reason: str
    description: str
    source_reference: Optional[uuid.UUID]


def _billed_line_ids(side, line_ids):
    """Accepted order lines already on a live document of this side."""
    return set(InvoiceLine.objects.filter(
        source_module="routing", source_order_line_reference__in=list(line_ids), invoice__invoice_type=INVOICE_TYPE[side],
    ).exclude(invoice__status__in=RELEASED_STATUSES).values_list("source_order_line_reference", flat=True))


def delivered_lines(side, company_id, period_start, period_end):
    """(billable lines, skipped) for a buyer or vendor company in a billing period.

    ``side`` is BUYER (company = the buyer that placed the orders) or VENDOR (company =
    the vendor that supplied them). Lines already billed on that side are left out.
    """
    from apps.fulfillment.models import FulfillmentHandoff
    from apps.routing.models import RoutedSuborder

    handoffs = FulfillmentHandoff.objects.filter(
        status__in=DELIVERED_STATUSES, delivered_date__isnull=False,
        delivered_date__gte=period_start, delivered_date__lte=period_end)
    if side == BUYER:
        handoffs = handoffs.filter(company_scope_reference=company_id)
    else:
        handoffs = handoffs.filter(vendor_company_reference=company_id)
    by_suborder = {handoff.routed_suborder_reference: handoff for handoff in handoffs}

    suborders = RoutedSuborder.objects.select_related("order").filter(pk__in=list(by_suborder)).order_by("created_at", "pk")
    lines, skipped = [], []
    for suborder in suborders:
        order, handoff = suborder.order, by_suborder[suborder.pk]
        # The handoff's own scope is checked against the order: never bill across tenants.
        if side == BUYER and order.company_scope_reference != company_id:
            continue
        if side == VENDOR and suborder.vendor_company_reference != company_id:
            continue
        snapshot = suborder.routing_snapshot if isinstance(suborder.routing_snapshot, dict) else {}
        order_number = snapshot.get("po_number") or str(suborder.pk)
        if not order.mapping_contract_version:
            skipped.append(Skipped("eligibility_failed",
                f"Delivered order {order_number} was placed before accepted line evidence existed; "
                "it has no price snapshots per line and is not billed automatically.", suborder.pk))
            continue
        for accepted in suborder.accepted_lines.all().order_by("line_reference"):
            source = accepted.source_snapshot if isinstance(accepted.source_snapshot, dict) else {}
            line = BillableLine(
                accepted_line_id=accepted.pk, order_id=order.pk, suborder_id=suborder.pk, handoff_id=handoff.pk,
                buyer_company_id=order.company_scope_reference, vendor_company_id=suborder.vendor_company_reference,
                buyer_order_number=order.buyer_order_number_reference or snapshot.get("buyer_order_number") or "",
                order_number=order_number, product_reference=accepted.product_reference,
                sku=str(source.get("sku") or ""), upc=str(source.get("upc") or ""),
                product_name=str(source.get("product_name") or ""), quantity=accepted.quantity,
                buyer_unit_price=accepted.unit_price_snapshot, vendor_unit_price=accepted.vendor_unit_price_snapshot,
                pricing_snapshot_reference=accepted.pricing_snapshot_reference, currency=accepted.currency,
                delivered_date=handoff.delivered_date)
            price = line.unit_price(side)
            if price is None or price <= 0:
                skipped.append(Skipped("missing_pricing_evidence",
                    f"Order {order_number} line {accepted.line_reference} ({line.sku}) has no "
                    f"{'Buyer' if side == BUYER else 'Vendor'} Wholesale price snapshot.", accepted.pk))
                continue
            lines.append(line)

    billed = _billed_line_ids(side, [line.accepted_line_id for line in lines])
    return [line for line in lines if line.accepted_line_id not in billed], skipped


def _vendor_commission(lines):
    """Vendor-side commission on these lines, from each line's price snapshot (0 unless an agreement applied)."""
    from apps.pricing.models import EffectivePriceSnapshot
    per_unit = dict(EffectivePriceSnapshot.objects.filter(
        pk__in={line.pricing_snapshot_reference for line in lines}).values_list("pk", "vendor_side_commission_amount"))
    return sum(((per_unit.get(line.pricing_snapshot_reference) or Decimal("0")) * line.quantity for line in lines), Decimal("0"))


def preview(side, company_id, period_start, period_end):
    """What generate() would bill, grouped by order, without writing anything."""
    lines, skipped = delivered_lines(side, company_id, period_start, period_end)
    orders = {}
    for line in lines:
        row = orders.setdefault(line.suborder_id, {
            "po_id": str(line.suborder_id), "po_number": line.order_number, "buyer_order_number": line.buyer_order_number,
            "status": "delivered", "created_at": line.delivered_date.isoformat(), "delivered_date": line.delivered_date.isoformat(),
            "total_amount": Decimal("0"), "line_count": 0, "lines": []})
        row["lines"].append({
            "line_id": str(line.accepted_line_id), "product_name": line.product_name, "sku": line.sku,
            "quantity": line.quantity, "unit_price": float(line.unit_price(side)), "line_total": float(line.total(side)),
            "is_zero_price": False})
        row["line_count"] += 1
        row["total_amount"] += line.total(side)
    total = sum((line.total(side) for line in lines), Decimal("0"))
    for row in orders.values():
        row["total_amount"] = float(row["total_amount"])
    return {
        "orders_count": len(orders), "total_lines": len(lines),
        "zero_price_lines": sum(1 for item in skipped if item.reason == "missing_pricing_evidence"),
        "estimated_total": float(total), "orders": list(orders.values()),
        "not_billable": [{"reason": item.reason, "description": item.description} for item in skipped],
    }


def generate(side, company_id, period_start, period_end, *, actor_id, currency=None, run_label=""):
    """Create one draft buyer invoice or vendor statement for the period. Returns (invoice, skipped).

    Safe to run again for the same period: lines already on a live document of the same
    side are not billed twice, and two runs for one company cannot overlap.
    """
    from apps.tenant.models import Company

    with transaction.atomic():
        # One generation at a time per company, so two admins cannot bill the same lines.
        company = Company.objects.select_for_update().filter(pk=company_id).first()
        if company is None:
            raise GenerationError("Company not found.")
        expected_type = "buyer" if side == BUYER else "vendor"
        if company.company_type != expected_type:
            raise GenerationError(f"{company.name} is not a {expected_type} company.")

        lines, skipped = delivered_lines(side, company.pk, period_start, period_end)
        exceptions = [{"source_line_id": str(item.source_reference) if item.source_reference else None,
                       "reason": item.reason, "description": item.description} for item in skipped]
        if not lines:
            raise GenerationError("No delivered, unbilled order lines found for this company in the specified period.", exceptions)
        currencies = {line.currency for line in lines}
        if len(currencies) > 1 or (currency and currency not in currencies):
            raise GenerationError(
                f"Order lines are in {', '.join(sorted(currencies))}; one document holds one currency and no conversion is applied.",
                exceptions)
        currency = currencies.pop()

        run = InvoiceRun.objects.create(
            status="draft", company_scope_reference=company.pk, created_by=actor_id, idempotency_key=f"auto-{uuid.uuid4()}",
            run_label=run_label or f"Auto — {period_start.isoformat()} to {period_end.isoformat()}")
        period = InvoicePeriod.objects.create(run=run, company_scope_reference=company.pk, period_start=period_start, period_end=period_end)

        subtotal = sum((line.total(side) for line in lines), Decimal("0"))
        # The buyer commission is inside Buyer Wholesale and is never charged again; a
        # vendor statement carries the vendor-side commission of its own snapshots.
        commission = _vendor_commission(lines) if side == VENDOR else Decimal("0")
        invoice = Invoice.objects.create(
            run=run, period=period, company_scope_reference=company.pk, invoice_type=INVOICE_TYPE[side], status="draft",
            counterparty_role=side, counterparty_reference=company.pk, subtotal=subtotal, commission_total=commission,
            adjustment_total=Decimal("0"), grand_total=subtotal - commission, currency=currency)

        for line in lines:
            InvoiceLine.objects.create(
                invoice=invoice, idempotency_key=f"{side}-{line.accepted_line_id}", source_module="routing",
                source_order_line_reference=line.accepted_line_id, source_product_reference=line.product_reference,
                source_pricing_snapshot_reference=line.pricing_snapshot_reference,
                source_fulfillment_evidence_reference=line.handoff_id, source_order_reference=line.order_id,
                source_suborder_reference=line.suborder_id, buyer_order_number=line.buyer_order_number,
                sku=line.sku, upc=line.upc, delivered_date=line.delivered_date,
                unit_price_snapshot=line.unit_price(side), quantity=line.quantity, line_total=line.total(side),
                currency=line.currency, line_description=f"{line.product_name} ({line.sku})" if line.sku else line.product_name)

        for item in skipped:
            InvoiceExceptionRecord.objects.create(
                run=run, invoice=invoice, exception_kind=item.reason, description=item.description,
                source_reference=item.source_reference, is_blocking=False)

        run.status = "complete"
        run.save(update_fields=["status"])
    return invoice, exceptions
