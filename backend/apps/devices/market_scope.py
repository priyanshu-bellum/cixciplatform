"""Device market scope and buyer eligibility per portfolio use (BR-DEV-010).

One canonical device; its market scope says whom it is marketed for. Whether a buyer may use a
device for a purpose (accessory support, device sales, BYOD) is decided here, in one place, both as
a queryset filter for lists (one query whatever the catalog size) and as a single decision with a
reason for the add/explain paths.

Defaults (no admin policy row):
- ACCESSORY_SUPPORT / BYOD_SUPPORT: a GLOBAL device for every buyer; a CARRIER_BUYER_SPECIFIC device
  for retailers and the brand's own company (a carrier or MVNO does not see another brand's device).
- DEVICE_SALES: never, until a Device Sales subscription exists; an admin rule only records which
  buyers the device itself may be sold to.
A CIXCI admin may set, per device and use: every buyer, retailers and the brand's own company, only
the brand's own company, or nobody.
"""
from django.db.models import OuterRef, Q, Subquery

from .models import DevicePurposePolicy, MarketScope, PortfolioUse

ACCESSORY = PortfolioUse.ACCESSORY_SUPPORT
SALES = PortfolioUse.DEVICE_SALES
BYOD = PortfolioUse.BYOD_SUPPORT
RULE_LABELS = dict(DevicePurposePolicy.RULES)
NOTHING = Q(pk__in=[])
EVERYTHING = Q(pk__isnull=False)


def buyer_type(company):
    from apps.tenant.capability_catalog import buyer_type_of
    return buyer_type_of(company) if company is not None else None


def is_retailer(company):
    return buyer_type(company) == "retailer"


def has_device_sales_subscription(company):
    """No Device Sales subscription exists on CIXCI yet, so nobody is entitled (BR-DEV-010)."""
    return False


def default_rule(scope, purpose):
    if purpose == SALES:
        return "deny"
    return "allow_all" if scope == MarketScope.GLOBAL else "owner_and_retailers"


def active_policy(device, purpose):
    return DevicePurposePolicy.objects.filter(device=device, purpose=purpose, superseded_at__isnull=True).first()


def _rule_allows(rule, company, owner_company_id):
    if rule == "allow_all":
        return True
    owns = company is not None and owner_company_id is not None and str(owner_company_id) == str(company.pk)
    if rule == "owner_only":
        return owns
    if rule == "owner_and_retailers":
        return owns or is_retailer(company)
    return False


def decide(company, device, purpose=ACCESSORY):
    """(allowed, reason) for this buyer company, device and use. Readiness (lifecycle, launch) is
    checked by the existing device rules, not here."""
    policy = active_policy(device, purpose)
    rule = policy.rule if policy else default_rule(device.market_scope, purpose)
    owner = device.market_owner
    brand = owner.name if owner else "its brand"
    if purpose == SALES and not has_device_sales_subscription(company):
        return False, "Device Sales needs a Device Sales subscription, which is not enabled for this buyer."
    if _rule_allows(rule, company, owner.linked_company_id if owner else None):
        return True, ""
    if policy and policy.rule == "deny":
        return False, f"CIXCI has restricted this device for {PortfolioUse(purpose).label.lower()}" + (f": {policy.reason}" if policy.reason else ".")
    if rule == "owner_only":
        return False, f"This device is available only to {brand}."
    return False, f"This is a {brand}-branded device, available to retailers and {brand} only."


def eligible(queryset, company, purpose=ACCESSORY):
    """The devices of ``queryset`` this buyer company may use for ``purpose`` (one SQL query)."""
    if purpose == SALES and not has_device_sales_subscription(company):
        return queryset.none()
    rule = Subquery(DevicePurposePolicy.objects.filter(device=OuterRef("pk"), purpose=purpose, superseded_at__isnull=True).values("rule")[:1])
    owns = Q(market_owner__linked_company_id=company.pk) if company is not None else NOTHING
    owner_or_retailer = EVERYTHING if is_retailer(company) else owns
    default = Q(market_scope=MarketScope.GLOBAL) | owner_or_retailer
    allowed = (Q(_market_rule="allow_all") | (Q(_market_rule="owner_and_retailers") & owner_or_retailer)
               | (Q(_market_rule="owner_only") & owns) | (Q(_market_rule__isnull=True) & default))
    return queryset.annotate(_market_rule=rule).filter(allowed)


def set_policy(device, purpose, rule, actor_id, reason="", reference=""):
    """Record an admin rule for one use of a device; ``rule`` None or "default" returns to the default.
    Closes the current row and opens a new one, so the history stays. Returns True when it changed."""
    from django.utils import timezone
    current = active_policy(device, purpose)
    rule = None if rule in (None, "", "default") else rule
    if rule is not None and rule not in RULE_LABELS:
        raise ValueError(f"Unknown rule {rule!r}.")
    if (current.rule if current else None) == rule and (not current or (current.reason, current.reference) == (reason or "", reference or "")):
        return False
    if current:
        DevicePurposePolicy.objects.filter(pk=current.pk).update(superseded_at=timezone.now())
    if rule is not None:
        DevicePurposePolicy.objects.create(device=device, purpose=purpose, rule=rule, reason=reason or "", reference=reference or "",
                                           actor_reference=actor_id)
    return True


def mark_buyers_stale(device_ids, reason="device_market_scope"):
    """Buyers with these devices in My Devices rebuild their accessory catalog on next read."""
    from apps.catalog.models import BuyerScopedCompatibilityProjection
    from .models import BuyerDevicePortfolioReference
    companies = BuyerDevicePortfolioReference.objects.filter(device_id__in=list(device_ids), active_flag=True).values("company_scope_reference")
    return BuyerScopedCompatibilityProjection.objects.filter(company_scope_reference__in=companies).exclude(
        status="review_required").update(status="review_required", review_required_reason=reason)


def policy_summary(device):
    """Each use's rule for a device, with whether it is the default, for admin screens."""
    rows = {row.purpose: row for row in DevicePurposePolicy.objects.filter(device=device, superseded_at__isnull=True)}
    out = []
    for purpose in PortfolioUse:
        row = rows.get(purpose.value)
        rule = row.rule if row else default_rule(device.market_scope, purpose.value)
        out.append({"purpose": purpose.value, "label": purpose.label, "rule": rule, "rule_label": RULE_LABELS.get(rule, rule),
                    "is_default": row is None, "reason": row.reason if row else "", "reference": row.reference if row else "",
                    "effective_from": row.effective_from if row else None})
    return out
