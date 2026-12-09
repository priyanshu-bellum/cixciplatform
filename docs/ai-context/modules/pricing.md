# Pricing, commissions, MAP and shipping

Purpose: buyer-facing price calculation, vendor/buyer commissions, effective price
bindability, MAP exceptions and regional shipping evidence. Features PRC-001/002.

## Entry points, workflow and files

[services](../../../backend/apps/pricing/services.py), [models](../../../backend/apps/pricing/models.py),
[api](../../../backend/apps/pricing/api.py). Frontend PricingPage and regional
ShippingFeeDialog; catalog, order and PO/invoice flows consume services directly.

calculate_prices_and_commissions derives buyer commission from MSRP, adds it to
vendor wholesale for buyer price, and computes vendor commission from an approved
agreement. create_effective_price_snapshot freezes calculation/configuration and
bindability after MAP checks. Shipping snapshot selects governed effective fee
configuration. calculate_invoice_line_amounts uses nonnegative net delivered quantity.

## API, entities and dependencies

[Active APIs](../reference/api/pricing.md) under `/api/v1/pricing/` include buyer-prices,
profiles/snapshots, agreements, MAP and shipping controls. [Schema](../reference/schema/pricing.md):
PricingProfile, EffectivePriceSnapshot, BuyerFacingPricingVisibilityEvidence,
POPricingBindability, ReturnAdjustmentPricingEvidence, VendorCommissionAgreement,
MapException, VendorRegionalShippingFee and ShippingFeeSnapshot.
Dependencies: Product, buyer/vendor Company settings, region governance and approval
state; downstream accepted orders, PO and invoices rely on frozen facts.

## Rules, security, tests and precautions

BR-PRC-001/002/003/004, BR-REG-001, BR-INV-001. TASK-063 (BR-PRC-005): the Standard rate is the newest `StandardCommissionRate` row whose start time has passed
(admin API `standard-commission-rates/`, Settings -> Commission); without a row the code default applies. TASK-062: only a CIXCI admin sets or changes the status of a commission agreement or
MAP exception, and edits or deletes an approved one; MAP exceptions are matched by vendor and SKU. TASK-059: the Standard rate and the Buyer Wholesale formula live only in
[services](../../../backend/apps/pricing/services.py) (`buyer_commission_terms`, `buyer_commission_amount`,
`buyer_wholesale_price`); `Product.price_for_buyer(company)` is the catalog entry point. Tests:
[pricing modes](../../../backend/tests/test_buyer_pricing_modes.py). Preserve Decimal behavior and historical
snapshots; do not expose vendor wholesale in buyer representations. The implemented
MAP `buyer_price >= map_price` condition is unusual; approved intent is unresolved
(UQ-002), not permission to reverse it. Currency conversion/rounding policy is not
defined by this memory. Model immutability hooks are bypassable by bulk operations.

Tests: [buyer price](../../../backend/tests/test_buyer_facing_pricing.py),
[MAP](../../../backend/tests/test_map_enforcement.py),
[immutability](../../../backend/tests/test_models_immutable.py),
[regional eligibility](../../../backend/tests/test_regional_visibility_contract.py).
No dedicated unresolved runtime defect is asserted here; business provenance and
edge-case policy require owner review before changing financial calculations.

TASK-066 (BR-PRC-006): `BuyerCommissionAgreement` and `AgreementNoticeRecipient` (migration pricing 0006);
`services.buyer_commission_terms` reads the approved agreement in force (US Eastern date, remembered 30 s per process);
[agreements](../../../backend/apps/pricing/agreements.py) holds the audit helper and `send_expiry_notices`, run daily by
`apps.pricing.tasks.send_buyer_agreement_expiry_notices`. API `pricing/buyer-agreements/` (create, approve, reject,
terminate: CIXCI admin only; no edit or delete) and `pricing/agreement-notice-recipients/`. UI: Settings -> Commission,
[BuyerAgreementsPanel](../../../frontend/src/pages/settings/BuyerAgreementsPanel.tsx). Onboarding and Settings ->
Companies can still set a Custom percentage directly on a company (legacy path, kept on purpose).
Tests: [agreements](../../../backend/tests/test_buyer_commission_agreements.py).

TASK-069 (BR-PRC-006): the expiry notice is also sent by email (`tenant.services.dispatch_email`, after the in-app notice
is stored; a failed email is logged and does not undo it). `agreements.has_approved_renewal` skips the notice while an
approved agreement of the same buyer starts no later than the day after the end date; the agreement is looked at again
every day. BR-PRC-007 records the admin's MAP answers; no code changed for them.

TASK-070 (BR-PRC-007): MAP checks follow the vendor's MAP Pricing Enforced switch in `Product.clean`, the product CSV
validation, the buyer visibility filter (`catalog/api.py`, `catalog/services.py`), the buyer export gate and
`create_effective_price_snapshot`. Value checks on MAP itself (above zero, not above MSRP, not below Vendor Wholesale)
do not depend on the switch. Tests: [switch](../../../backend/tests/test_map_switch.py),
[enforcement](../../../backend/tests/test_map_enforcement.py).
