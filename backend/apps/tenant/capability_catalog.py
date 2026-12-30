"""Readable catalog of every capability and the default access of buyer and vendor companies
(BR-TEN-006).

Each capability has a name and a plain description, the group it belongs to, and whom it is for:
``buyer``, ``vendor``, ``both`` or ``admin`` (CIXCI admins only; never given to a company). A company
can be given only capabilities meant for its type. Defaults are company-level grants every user of
the company has; a CIXCI admin may switch any of them off for one company.
"""
BUYER, VENDOR, BOTH, ADMIN = "buyer", "vendor", "both", "admin"

TEAM = "Team & users"
COMPANY = "Company & entities"
DEVICES = "Devices"
CATALOG = "Catalog & media"
PRICING = "Pricing"
ORDERS = "Orders & purchase orders"
FULFILLMENT = "Shipping & returns"
INVOICING = "Invoicing & finance"
INTEGRATIONS = "Integrations & API"
INSIGHTS = "Analytics & launches"
PLATFORM = "Notifications & platform"
MARKETING = "Marketing Studio"

GROUP_ORDER = [TEAM, CATALOG, ORDERS, FULFILLMENT, INVOICING, DEVICES, INTEGRATIONS, PRICING, COMPANY, INSIGHTS, MARKETING, PLATFORM]

# code: (name, description, audience, group)
CATALOG_ENTRIES = {
    # Team & users
    "company_user_management.read_users": ("See team members", "See the company's users and pending invitations.", BOTH, TEAM),
    "company_user_management.manage_invitations": ("Invite team members", "Invite new users, resend or cancel invitations.", BOTH, TEAM),
    "company_user_management.manage_user_access": ("Manage team access", "Give or take away a team member's individual permissions.", BOTH, TEAM),
    "company_user_management.manage_user_lifecycle": ("Suspend or reactivate users", "Suspend, deactivate or reactivate team members.", BOTH, TEAM),
    "company_user_management.grant_company_admin": ("Appoint company admins", "Make a team member a Company Admin, or remove that role.", BOTH, TEAM),
    "tenant.user.list": ("List users", "See the list of users in the company.", BOTH, TEAM),
    "tenant.user.read": ("View user details", "See a user's email, status and company.", BOTH, TEAM),
    "tenant.user.create": ("Create users (platform)", "Create user accounts directly, outside invitations.", ADMIN, TEAM),
    "tenant.user.update": ("Edit users (platform)", "Edit any user's account and permissions.", ADMIN, TEAM),
    "tenant.user.delete": ("Delete users (platform)", "Remove user accounts.", ADMIN, TEAM),
    # Company & entities
    "tenant.company.read": ("View own company profile", "See the company's profile, addresses and status.", BOTH, COMPANY),
    "tenant.company.list": ("List all companies", "See every company on the platform.", ADMIN, COMPANY),
    "tenant.company.create": ("Onboard companies", "Register new buyer or vendor companies.", ADMIN, COMPANY),
    "tenant.company.update": ("Edit company profiles", "Change company settings, logo, addresses and status.", ADMIN, COMPANY),
    "tenant.company.delete": ("Remove companies", "Delete or archive companies.", ADMIN, COMPANY),
    "tenant.entity.list": ("List entities", "See the company's entities (business units).", BOTH, COMPANY),
    "tenant.entity.read": ("View entity details", "See an entity's country, region and status.", BOTH, COMPANY),
    "tenant.entity.create": ("Create entities", "Add entities to a company.", ADMIN, COMPANY),
    "tenant.entity.update": ("Edit entities", "Change an entity's details.", ADMIN, COMPANY),
    "tenant.entity.delete": ("Delete entities", "Remove entities.", ADMIN, COMPANY),
    "tenant.relationship.list": ("List buyer-vendor relationships", "See which buyers and vendors are connected.", BOTH, COMPANY),
    "tenant.relationship.read": ("View relationship details", "See the terms of a buyer-vendor relationship.", BOTH, COMPANY),
    "tenant.relationship.create": ("Request a vendor relationship", "Ask to be connected with a vendor.", BUYER, COMPANY),
    "tenant.relationship.update": ("Edit relationships", "Change relationship terms.", ADMIN, COMPANY),
    "tenant.relationship.approve": ("Approve relationships", "Approve buyer-vendor relationship requests.", ADMIN, COMPANY),
    "tenant.child_onboarding.list": ("List child company requests", "See requests to add child companies.", BOTH, COMPANY),
    "tenant.child_onboarding.read": ("View child company requests", "See the details of a child company request.", BOTH, COMPANY),
    "tenant.child_onboarding.create": ("Request child companies", "Ask CIXCI to add a child company under this company.", BOTH, COMPANY),
    "tenant.child_onboarding.withdraw": ("Withdraw child company requests", "Cancel a child company request not yet decided.", BOTH, COMPANY),
    "tenant.child_onboarding.approve": ("Approve child companies", "Approve child company requests.", ADMIN, COMPANY),
    "tenant.child_onboarding.reject": ("Reject child companies", "Reject child company requests.", ADMIN, COMPANY),
    "tenant.distribution_center.list": ("List distribution centers", "See the vendor's warehouses and shipping points.", VENDOR, COMPANY),
    "tenant.distribution_center.read": ("View distribution centers", "See a distribution center's address and regions.", VENDOR, COMPANY),
    "tenant.distribution_center.create": ("Add distribution centers", "Add warehouses for a vendor.", ADMIN, COMPANY),
    "tenant.distribution_center.update": ("Edit distribution centers", "Change a warehouse's details.", ADMIN, COMPANY),
    "tenant.distribution_center.delete": ("Remove distribution centers", "Delete a warehouse.", ADMIN, COMPANY),
    "tenant.region_event.list": ("List region changes", "See the history of region changes.", ADMIN, COMPANY),
    "tenant.region_event.read": ("View region changes", "See one region change.", ADMIN, COMPANY),
    # Devices
    "devices.device.list": ("Browse devices", "See the device catalog (phones, tablets, watches).", BOTH, DEVICES),
    "devices.device.read": ("View device details", "See a device's specifications and features.", BOTH, DEVICES),
    "devices.type.list": ("Browse device types", "See device types such as Phone or Tablet.", BOTH, DEVICES),
    "devices.type.read": ("View device types", "See a device type's settings.", BOTH, DEVICES),
    "devices.manufacturer.list": ("Browse manufacturers", "See device manufacturers.", BOTH, DEVICES),
    "devices.manufacturer.read": ("View manufacturers", "See a manufacturer's details.", BOTH, DEVICES),
    "devices.feature.list": ("Browse device features", "See device features used for compatibility.", BOTH, DEVICES),
    "devices.feature.read": ("View device features", "See one device feature.", BOTH, DEVICES),
    "devices.portfolio.self_modify": ("Manage own device portfolio", "Add or remove devices in the company's portfolio (My Devices).", BUYER, DEVICES),
    "devices.dqe.create": ("Request new devices", "Ask CIXCI to add a device to the catalog (MVNO / wireless carrier).", BUYER, DEVICES),
    "devices.dqe.list": ("List device requests", "See the company's device requests (MVNO / wireless carrier).", BUYER, DEVICES),
    "devices.dqe.read": ("View device requests", "See one device request (MVNO / wireless carrier).", BUYER, DEVICES),
    "devices.dqe.manage": ("Manage device requests", "Work on device requests from buyers.", ADMIN, DEVICES),
    "devices.dqe.resolve": ("Resolve device requests", "Close device requests.", ADMIN, DEVICES),
    "devices.device.manage": ("Manage the device catalog", "Add, edit and retire devices.", ADMIN, DEVICES),
    "devices.device.import": ("Import devices", "Import devices from a CSV file.", ADMIN, DEVICES),
    "devices.type.manage": ("Manage device types", "Add and configure device types.", ADMIN, DEVICES),
    "devices.manufacturer.manage": ("Manage manufacturers", "Add and edit manufacturers.", ADMIN, DEVICES),
    "devices.feature.manage": ("Manage device features", "Add and edit device features.", ADMIN, DEVICES),
    "devices.portfolio.admin_modify": ("Edit any device portfolio", "Change another company's device portfolio.", ADMIN, DEVICES),
    # Catalog & media
    "catalog.product.list": ("Browse products", "See products in the catalog.", BOTH, CATALOG),
    "catalog.product.read": ("View product details", "See a product's details, images and compatibility.", BOTH, CATALOG),
    "catalog.product.create": ("Add products", "Add new products to the vendor's catalog.", VENDOR, CATALOG),
    "catalog.product.update": ("Edit products", "Change the vendor's products.", VENDOR, CATALOG),
    "catalog.product.delete": ("Delete products", "Remove the vendor's products.", VENDOR, CATALOG),
    "catalog.product.manage_selling": ("Turn products on or off for sale", "Change a product's selling status.", VENDOR, CATALOG),
    "catalog.product.import": ("Import products", "Upload products from a file.", VENDOR, CATALOG),
    "media.asset.list": ("List product images", "See the vendor's uploaded images.", VENDOR, CATALOG),
    "media.asset.read": ("View product images", "Open the vendor's uploaded images.", VENDOR, CATALOG),
    "media.asset.upload": ("Upload product images", "Upload images for the vendor's products.", VENDOR, CATALOG),
    "media.asset.manage": ("Edit or delete product images", "Reorder, replace or delete the vendor's images.", VENDOR, CATALOG),
    "media.buyer_images.list": ("Browse images of added products", "See the images of products the buyer added.", BUYER, CATALOG),
    "media.buyer_images.download": ("Download product images", "Download images of products the buyer added.", BUYER, CATALOG),
    # Pricing
    "pricing.buyer_price.list": ("See buyer prices", "See the prices this buyer pays.", BUYER, PRICING),
    "pricing.profile.list": ("List pricing profiles", "See pricing profiles.", ADMIN, PRICING),
    "pricing.profile.read": ("View pricing profiles", "See a pricing profile.", ADMIN, PRICING),
    "pricing.profile.create": ("Create pricing profiles", "Add pricing profiles.", ADMIN, PRICING),
    "pricing.profile.update": ("Edit pricing profiles", "Change pricing profiles.", ADMIN, PRICING),
    "pricing.profile.delete": ("Delete pricing profiles", "Remove pricing profiles.", ADMIN, PRICING),
    "pricing.agreement.list": ("List commission agreements", "See buyer commission agreements.", ADMIN, PRICING),
    "pricing.agreement.read": ("View commission agreements", "See one commission agreement.", ADMIN, PRICING),
    "pricing.agreement.create": ("Create commission agreements", "Add buyer commission agreements.", ADMIN, PRICING),
    "pricing.agreement.update": ("Edit commission agreements", "Change commission agreements.", ADMIN, PRICING),
    "pricing.agreement.delete": ("Delete commission agreements", "Remove commission agreements.", ADMIN, PRICING),
    "pricing.agreement.approve": ("Approve commission agreements", "Approve commission agreements.", ADMIN, PRICING),
    "pricing.exception.list": ("List MAP exceptions", "See approved MAP price exceptions.", ADMIN, PRICING),
    "pricing.exception.read": ("View MAP exceptions", "See one MAP exception.", ADMIN, PRICING),
    "pricing.exception.create": ("Create MAP exceptions", "Add MAP price exceptions.", ADMIN, PRICING),
    "pricing.exception.update": ("Edit MAP exceptions", "Change MAP exceptions.", ADMIN, PRICING),
    "pricing.exception.delete": ("Delete MAP exceptions", "Remove MAP exceptions.", ADMIN, PRICING),
    "pricing.snapshot.list": ("List price snapshots", "See frozen price records.", ADMIN, PRICING),
    "pricing.snapshot.read": ("View price snapshots", "See one frozen price record.", ADMIN, PRICING),
    "pricing.shipping_fee.list": ("List shipping fees", "See vendor shipping fees.", ADMIN, PRICING),
    "pricing.shipping_fee.read": ("View shipping fees", "See one shipping fee.", ADMIN, PRICING),
    "pricing.shipping_fee.create": ("Create shipping fees", "Add shipping fees.", ADMIN, PRICING),
    "pricing.shipping_fee.update": ("Edit shipping fees", "Change shipping fees.", ADMIN, PRICING),
    "pricing.shipping_fee.delete": ("Delete shipping fees", "Remove shipping fees.", ADMIN, PRICING),
    "pricing.shipping_fee_snapshot.list": ("List shipping fee records", "See frozen shipping fee records.", ADMIN, PRICING),
    "pricing.shipping_fee_snapshot.read": ("View shipping fee records", "See one frozen shipping fee record.", ADMIN, PRICING),
    # Orders & purchase orders
    "procurement.po.create": ("Create purchase orders", "Place new purchase orders.", BUYER, ORDERS),
    "procurement.po.list": ("List purchase orders", "See the company's purchase orders.", BUYER, ORDERS),
    "procurement.po.read": ("View purchase orders", "See a purchase order and its lines.", BUYER, ORDERS),
    "procurement.po.update": ("Edit purchase orders", "Change purchase orders not yet sent.", BUYER, ORDERS),
    "procurement.po.approve": ("Approve purchase orders", "Approve purchase orders.", ADMIN, ORDERS),
    "procurement.po.manage": ("Manage all purchase orders", "Work on any company's purchase orders.", ADMIN, ORDERS),
    "routing.order.list": ("List orders", "See the company's orders.", BOTH, ORDERS),
    "routing.order.read": ("View orders", "See an order, its lines and status.", BOTH, ORDERS),
    "routing.order.create": ("Create orders (platform)", "Create orders directly.", ADMIN, ORDERS),
    "routing.order.update": ("Edit orders (platform)", "Change orders.", ADMIN, ORDERS),
    "routing.order.cancel": ("Cancel orders (platform)", "Cancel orders.", ADMIN, ORDERS),
    "routing.order.manage": ("Manage all orders", "Work on any company's orders.", ADMIN, ORDERS),
    "routing.export.list": ("List order exports", "See order export files sent to the vendor.", VENDOR, ORDERS),
    "routing.export.read": ("View order exports", "Open an order export file.", VENDOR, ORDERS),
    "routing.export.manage": ("Manage order exports", "Create and resend order exports.", ADMIN, ORDERS),
    # Shipping & returns
    "fulfillment.handoff.list": ("List shipments", "See shipments of the company's orders.", BOTH, FULFILLMENT),
    "fulfillment.handoff.read": ("View shipments", "See a shipment and its tracking.", BOTH, FULFILLMENT),
    "fulfillment.handoff.update": ("Update shipments", "Add tracking and shipment updates.", BOTH, FULFILLMENT),
    "fulfillment.handoff.create": ("Create shipments (platform)", "Create shipment records.", ADMIN, FULFILLMENT),
    "fulfillment.handoff.manage": ("Manage all shipments", "Work on any company's shipments.", ADMIN, FULFILLMENT),
    "fulfillment.return.list": ("List returns", "See returns of the company's orders.", BOTH, FULFILLMENT),
    "fulfillment.return.read": ("View returns", "See a return and its status.", BOTH, FULFILLMENT),
    "fulfillment.return.create": ("Start returns", "Open a return for an order.", BUYER, FULFILLMENT),
    "fulfillment.return.update": ("Update returns", "Update a return's status or details.", BOTH, FULFILLMENT),
    "fulfillment.return.manage": ("Manage all returns", "Work on any company's returns.", ADMIN, FULFILLMENT),
    "fulfillment.shipping.import": ("Import shipping updates", "Upload carrier and tracking numbers from a file.", ADMIN, FULFILLMENT),
    "fulfillment.buyer_signal.list": ("List buyer signals", "See shipment signals from buyers.", ADMIN, FULFILLMENT),
    "fulfillment.buyer_signal.read": ("View buyer signals", "See one buyer signal.", ADMIN, FULFILLMENT),
    "fulfillment.sla.list": ("List SLAs", "See shipping time targets.", ADMIN, FULFILLMENT),
    "fulfillment.sla.read": ("View SLAs", "See one shipping time target.", ADMIN, FULFILLMENT),
    "fulfillment.sla.manage": ("Manage SLAs", "Set shipping time targets.", ADMIN, FULFILLMENT),
    "fulfillment.sla.override": ("Override SLAs", "Override a shipping time target for an order.", ADMIN, FULFILLMENT),
    # Invoicing & finance
    "invoicing.invoice.list": ("List invoices", "See the company's invoices.", BOTH, INVOICING),
    "invoicing.invoice.read": ("View invoices", "Open an invoice and its lines.", BOTH, INVOICING),
    "invoicing.run.list": ("List invoice runs", "See monthly invoice runs.", BOTH, INVOICING),
    "invoicing.run.read": ("View invoice runs", "See one invoice run.", BOTH, INVOICING),
    "invoicing.reconciliation.read": ("View reconciliation", "See how the vendor's invoices match CIXCI's records.", VENDOR, INVOICING),
    "invoicing.reconciliation.upload": ("Upload invoices and credit memos", "Send invoices and credit memos to CIXCI by file.", VENDOR, INVOICING),
    "invoicing.statement.respond": ("Confirm or dispute statements", "Confirm or dispute the vendor's monthly statement.", VENDOR, INVOICING),
    "invoicing.invoice.create": ("Create invoices", "Create invoices.", ADMIN, INVOICING),
    "invoicing.invoice.update": ("Edit invoices", "Change draft invoices.", ADMIN, INVOICING),
    "invoicing.invoice.issue": ("Issue invoices", "Issue invoices to buyers.", ADMIN, INVOICING),
    "invoicing.invoice.manage": ("Manage all invoices", "Work on any company's invoices.", ADMIN, INVOICING),
    "invoicing.run.create": ("Start invoice runs", "Start a monthly invoice run.", ADMIN, INVOICING),
    "invoicing.run.manage": ("Manage invoice runs", "Work on invoice runs.", ADMIN, INVOICING),
    "invoicing.reconciliation.manage": ("Resolve reconciliation", "Resolve differences found in reconciliation.", ADMIN, INVOICING),
    "invoicing.exception.list": ("List invoicing exceptions", "See invoicing problems to resolve.", ADMIN, INVOICING),
    "invoicing.exception.read": ("View invoicing exceptions", "See one invoicing problem.", ADMIN, INVOICING),
    "invoicing.exception.create": ("Raise invoicing exceptions", "Record an invoicing problem.", ADMIN, INVOICING),
    "invoicing.exception.manage": ("Resolve invoicing exceptions", "Resolve invoicing problems.", ADMIN, INVOICING),
    # Integrations & API
    "integration.connection.list": ("List API keys and storefronts", "See the company's API keys and storefront connections.", BUYER, INTEGRATIONS),
    "integration.connection.read": ("View API keys and storefronts", "See an API key or storefront connection.", BUYER, INTEGRATIONS),
    "integration.connection.manage": ("Manage API keys and storefronts", "Create, rotate and turn off API keys and storefronts.", BUYER, INTEGRATIONS),
    "integration.connection.write": ("Configure vendor connections", "Set up vendor API connections, secrets and webhooks.", ADMIN, INTEGRATIONS),
    "integration.action.list": ("List integration actions", "See integration jobs and their results.", ADMIN, INTEGRATIONS),
    "integration.action.read": ("View integration actions", "See one integration job.", ADMIN, INTEGRATIONS),
    "integration.operations.view": ("View API and vendor activity", "See API Activity and Vendor Activity logs.", ADMIN, INTEGRATIONS),
    # Analytics & launches
    "analytics.summary.read": ("View dashboard summary", "See the dashboard figures for the company.", BOTH, INSIGHTS),
    "analytics.metrics.list": ("List performance metrics", "See performance metrics.", VENDOR, INSIGHTS),
    "analytics.metrics.read": ("View performance metrics", "See one performance metric.", VENDOR, INSIGHTS),
    "analytics.metrics.manage": ("Manage metrics", "Configure performance metrics.", ADMIN, INSIGHTS),
    "launch.event.list": ("List device launches", "See upcoming device launch events.", BOTH, INSIGHTS),
    "launch.event.read": ("View device launches", "See one device launch event.", BOTH, INSIGHTS),
    "launch.event.create": ("Create device launches", "Add device launch events.", ADMIN, INSIGHTS),
    "launch.event.update": ("Edit device launches", "Change device launch events.", ADMIN, INSIGHTS),
    "launch.event.manage": ("Manage device launches", "Work on all device launch events.", ADMIN, INSIGHTS),
    # Marketing Studio (works only while CIXCI has switched the studio on for the company, BR-MKT-001)
    "marketing.studio.view": ("Open Marketing Studio", "See the company's posts, images and connected accounts.", BUYER, MARKETING),
    "marketing.studio.create": ("Create posts and images", "Make images, write captions and save drafts.", BUYER, MARKETING),
    "marketing.studio.approve": ("Approve posts", "Approve a post so it may be published.", BUYER, MARKETING),
    "marketing.studio.publish": ("Publish and schedule posts", "Send an approved post now or at a chosen time.", BUYER, MARKETING),
    "marketing.studio.connect": ("Manage social accounts", "Connect or disconnect the company's social accounts.", BUYER, MARKETING),
    "marketing.studio.brand": ("Edit the brand profile", "Change brand voice, store link and AI assistance.", BUYER, MARKETING),
    # Notifications & platform
    "notifications.request.list": ("List notifications sent", "See notifications the platform sent.", ADMIN, PLATFORM),
    "notifications.request.read": ("View notifications sent", "See one notification.", ADMIN, PLATFORM),
    "notifications.delivery.list": ("List notification deliveries", "See delivery results of notifications.", ADMIN, PLATFORM),
    "notifications.delivery.read": ("View notification deliveries", "See one delivery result.", ADMIN, PLATFORM),
    "notifications.template.list": ("List notification templates", "See notification templates.", ADMIN, PLATFORM),
    "notifications.template.read": ("View notification templates", "See one notification template.", ADMIN, PLATFORM),
    "notifications.template.manage": ("Manage notification templates", "Edit notification templates.", ADMIN, PLATFORM),
    "notifications.config.manage": ("Manage notification settings", "Change notification settings.", ADMIN, PLATFORM),
    "notifications.summary.manage": ("Manage daily summaries", "Configure daily summary emails.", ADMIN, PLATFORM),
}

TEAM_DEFAULTS = [
    "company_user_management.read_users", "company_user_management.manage_invitations",
    "company_user_management.manage_user_access", "company_user_management.manage_user_lifecycle",
    "company_user_management.grant_company_admin",
]
BUYER_DEFAULTS = TEAM_DEFAULTS + [
    "devices.device.list", "devices.device.read", "devices.type.list", "devices.type.read",
    "devices.manufacturer.list", "devices.manufacturer.read", "devices.feature.list", "devices.feature.read",
    "devices.portfolio.self_modify",
    "catalog.product.list", "catalog.product.read", "pricing.buyer_price.list",
    "procurement.po.create", "procurement.po.list", "procurement.po.read", "procurement.po.update",
    "routing.order.list", "routing.order.read",
    "fulfillment.handoff.list", "fulfillment.handoff.read", "fulfillment.handoff.update",
    "fulfillment.return.create", "fulfillment.return.list", "fulfillment.return.read", "fulfillment.return.update",
    "invoicing.invoice.list", "invoicing.invoice.read", "invoicing.run.list", "invoicing.run.read",
    "media.buyer_images.list", "media.buyer_images.download",
    "integration.connection.list", "integration.connection.read", "integration.connection.manage",
    "marketing.studio.view", "marketing.studio.create",
]
# MVNOs and wireless carriers may also ask CIXCI to add devices.
CARRIER_BUYER_TYPES = ("mvno", "wireless_carrier")
CARRIER_DEFAULTS = ["devices.dqe.create", "devices.dqe.read", "devices.dqe.list"]
VENDOR_DEFAULTS = TEAM_DEFAULTS + [
    "catalog.product.list", "catalog.product.read", "catalog.product.create", "catalog.product.update",
    "catalog.product.delete", "catalog.product.manage_selling",
    "media.asset.list", "media.asset.read", "media.asset.upload",
    "devices.device.list", "devices.device.read", "devices.type.list", "devices.type.read",
    "devices.manufacturer.list", "devices.manufacturer.read",
    "routing.order.list", "routing.order.read",
    "fulfillment.handoff.list", "fulfillment.handoff.read", "fulfillment.handoff.update",
    "fulfillment.return.list", "fulfillment.return.read", "fulfillment.return.update",
    "invoicing.invoice.list", "invoicing.invoice.read", "invoicing.run.list", "invoicing.run.read",
    "invoicing.reconciliation.read", "invoicing.reconciliation.upload", "invoicing.statement.respond",
]


# Actions that only show data; every other action of the same resource needs them (BR-TEN-006).
VIEW_ACTIONS = {"list", "read", "read_users", "download", "view"}


def is_view(code):
    return code.rsplit(".", 1)[-1] in VIEW_ACTIONS


def resource_of(code):
    return code.rsplit(".", 1)[0]


def requires(code):
    """View permissions of the same resource that this permission needs to be usable."""
    if is_view(code):
        return []
    resource = resource_of(code)
    return sorted(other for other in CATALOG_ENTRIES if resource_of(other) == resource and is_view(other))


def with_requirements(codes, allowed):
    """``codes`` plus the view permissions they need, among those allowed."""
    result = set(codes)
    for code in list(result):
        result.update(need for need in requires(code) if need in allowed)
    return result


def module_of(code):
    return code.split(".", 1)[0]


def entry(code):
    """(name, description, audience, group); unknown codes are treated as CIXCI-only."""
    found = CATALOG_ENTRIES.get(code)
    if found:
        return found
    return (code, "", ADMIN, PLATFORM)


def buyer_type_of(company):
    import json
    try:
        return (json.loads(company.external_id) or {}).get("buyer_type") if company.external_id else None
    except (ValueError, TypeError, AttributeError):
        return None


def company_kind(company):
    return (company.company_type or "").lower()


def allowed_for(code, company):
    """Whether this capability may be given to this company: only ones meant for its type, and the
    device-request ones only for MVNOs and wireless carriers."""
    kind = company_kind(company)
    if kind == "cixci_internal":
        return True
    audience = entry(code)[2]
    if audience == ADMIN or kind not in (BUYER, VENDOR):
        return False
    if audience not in (kind, BOTH):
        return False
    if code in CARRIER_DEFAULTS and buyer_type_of(company) not in CARRIER_BUYER_TYPES:
        return False
    return True


def defaults_for(company):
    kind = company_kind(company)
    if kind == VENDOR:
        return list(VENDOR_DEFAULTS)
    if kind == BUYER:
        return BUYER_DEFAULTS + (CARRIER_DEFAULTS if buyer_type_of(company) in CARRIER_BUYER_TYPES else [])
    return []


def ensure_catalog_capabilities():
    """Every cataloged capability exists as a row (some were only granted in code before)."""
    from .models import Capability
    existing = set(Capability.objects.values_list("code", flat=True))
    Capability.objects.bulk_create([Capability(code=code, module=module_of(code), description=values[1], is_active=True)
                                    for code, values in CATALOG_ENTRIES.items() if code not in existing])


def describe(capability):
    name, description, audience, group = entry(capability.code)
    return {"code": capability.code, "name": name, "description": description or capability.description,
            "audience": audience, "group": group, "module": capability.module,
            "kind": "view" if is_view(capability.code) else "change", "requires": requires(capability.code),
            "default_for": [kind for kind, codes in ((BUYER, BUYER_DEFAULTS), (VENDOR, VENDOR_DEFAULTS),
                                                     ("carrier", CARRIER_DEFAULTS)) if capability.code in codes]}
