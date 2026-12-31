"""Vendor region setup (BR-REG-002): the onboarding distribution center and the Add Region flow.

A vendor ships from a distribution center and takes returns at the same place. The address
given at onboarding is kept as the vendor's primary center; its country is the vendor's home
region. Every further region is added together with the center that ships to it and the
shipping fee charged for it.
"""
import json

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework.exceptions import ValidationError

from .country_regions import country_region, normalize_country_code
from .models import DistributionCenter, DistributionCenterStatus, OperatingRegion
from .services import handle_vendor_region_change, log_tenant_audit

NEW_CENTER_FIELDS = ("name", "address_line1", "address_line2", "city", "state", "zip_code", "country_code",
                     "contact_name", "contact_email", "contact_phone")
NEW_CENTER_REQUIRED = ("name", "address_line1", "contact_name", "contact_email", "contact_phone")


def onboarding_address(company):
    """The distribution center address saved at vendor onboarding; {} when none was given."""
    raw = (company.return_address or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        # Older records hold the address as one line of text.
        return {"address_line1": raw}
    if not isinstance(data, dict) or not str(data.get("address_line1") or "").strip():
        return {}
    return data


def link_region(center, region_code, actor_id=None):
    """Record that this center ships to the region. Returns False when it already did."""
    if region_code in (center.served_regions or []):
        return False
    center.served_regions = [*(center.served_regions or []), region_code]
    center.region_configuration_required = False
    center.save(update_fields=["served_regions", "region_configuration_required", "updated_at"])
    log_tenant_audit(
        event_code="tenant.distribution_center.region_linked",
        description=json.dumps({"region_code": region_code, "served_regions": center.served_regions}),
        company_id=center.vendor_company_id, actor_id=actor_id,
        source_record_type="DistributionCenter", source_record_id=center.id,
    )
    return True


@transaction.atomic
def sync_primary_distribution_center(company, actor_id=None, *, grant_home_region=False):
    """Keep the vendor's primary center in step with its onboarding address.

    With grant_home_region (vendor creation only) the center's country becomes the vendor's
    first region. Existing vendors are never given a region here.
    """
    if company.company_type != "vendor":
        return None
    address = onboarding_address(company)
    if not address:
        return None

    def text(*keys, limit):
        for key in keys:
            value = str(address.get(key) or "").strip()
            if value:
                return value[:limit]
        return ""

    country = normalize_country_code(address.get("country_code") or address.get("country") or company.country_code) or ""
    values = {
        "address_line1": text("address_line1", limit=255), "address_line2": text("address_line2", limit=255),
        "city": text("city", limit=100), "state": text("region_code", "region", "state", limit=50),
        "zip_code": text("zip", "zip_code", limit=20), "country_code": country, "region_code": country,
    }
    center = DistributionCenter.objects.filter(vendor_company=company, is_primary=True).first()
    created = center is None
    if created:
        center = DistributionCenter(
            vendor_company=company, is_primary=True, status=DistributionCenterStatus.ACTIVE,
            name=f"{company.display_name or company.name} Distribution Center"[:255],
            contact_name=company.primary_contact_name, contact_email=company.primary_contact_email,
            contact_phone=company.phone_number,
        )
    changed = sorted(field for field, value in values.items() if getattr(center, field) != value)
    if created or changed:
        for field, value in values.items():
            setattr(center, field, value)
        center.save()
        log_tenant_audit(
            event_code="tenant.distribution_center.created" if created else "tenant.distribution_center.updated",
            description=json.dumps({"source": "vendor onboarding address", "changed_fields": changed}),
            company_id=company.id, actor_id=actor_id,
            source_record_type="DistributionCenter", source_record_id=center.id,
        )
    if grant_home_region and country:
        try:
            region = country_region(country, company_id=company.id, actor_id=actor_id)
        except DjangoValidationError:
            region = None
        # A retired region is not reopened by onboarding a vendor.
        if region and region.is_active:
            if region.code not in (company.approved_regions or []):
                handle_vendor_region_change(
                    company.id, region.code, "activate", actor_reference=actor_id,
                    reason="Home region: country of the distribution center given at onboarding",
                    require_fee=False,
                )
                company.refresh_from_db()
            link_region(center, region.code, actor_id)
    return center


def _center_for_region(company, data, request):
    if not isinstance(data, dict):
        raise ValidationError({"distribution_center": "Select the distribution center that ships to this region, or add a new one."})
    if data.get("id"):
        try:
            center = DistributionCenter.objects.filter(pk=data["id"], vendor_company=company).exclude(
                status=DistributionCenterStatus.RETIRED).first()
        except (ValueError, DjangoValidationError):
            center = None
        if center is None:
            raise ValidationError({"distribution_center": "Select one of this vendor's distribution centers."})
        return center
    missing = {field: "Required for a new distribution center." for field in NEW_CENTER_REQUIRED
               if not str(data.get(field) or "").strip()}
    if missing:
        raise ValidationError({"distribution_center": missing})
    from .serializers import DistributionCenterSerializer
    serializer = DistributionCenterSerializer(
        data={**{field: data.get(field) or "" for field in NEW_CENTER_FIELDS},
              "vendor_company": str(company.id), "status": DistributionCenterStatus.ACTIVE},
        context={"request": request},
    )
    if not serializer.is_valid():
        raise ValidationError({"distribution_center": serializer.errors})
    center = serializer.save()
    log_tenant_audit(
        event_code="tenant.distribution_center.created",
        description=f"Distribution center '{center.name}' created for {company.name}",
        company_id=company.id, actor_id=request.user.id,
        source_record_type="DistributionCenter", source_record_id=center.id,
    )
    return center


def _fee_for_region(company, region_code, data, request):
    from apps.pricing.api import VendorRegionalShippingFeeSerializer
    from .regional_visibility import effective_regional_fees
    if not isinstance(data, dict):
        raise ValidationError({"shipping_fee": "Enter the shipping fee for this region."})
    current = list(effective_regional_fees([company.id], region_code)[:2])
    if data.get("keep_existing"):
        if len(current) != 1:
            raise ValidationError({"shipping_fee": "There is no single active shipping fee for this region to keep. Enter the fee."})
        return current[0]
    if current:
        raise ValidationError({"shipping_fee": "This vendor already has an active shipping fee for this region. Keep it, or change it under Shipping Fees first."})
    payload = {key: data[key] for key in ("fee_type", "fee_amount", "currency", "product_fees") if key in data}
    serializer = VendorRegionalShippingFeeSerializer(
        data={**payload, "region_code": region_code, "vendor_company_reference": str(company.id), "status": "active"},
        context={"request": request},
    )
    if not serializer.is_valid():
        raise ValidationError({"shipping_fee": serializer.errors})
    return serializer.save(created_by=request.user.id)


@transaction.atomic
def add_vendor_region(company, payload, request):
    """Add a region to a vendor in one step: the center that ships to it, its shipping fee, then
    the region itself. Nothing is kept when any part is refused."""
    if company.company_type != "vendor":
        raise ValidationError({"region_code": "Regions are added to Vendor companies."})
    region_code = payload.get("region_code")
    if not isinstance(region_code, str) or not OperatingRegion.objects.filter(code=region_code, is_active=True).exists():
        raise ValidationError({"region_code": "Select an active canonical Operating Region."})
    if region_code in (company.approved_regions or []):
        raise ValidationError({"region_code": "This vendor already has this region."})
    center = _center_for_region(company, payload.get("distribution_center"), request)
    link_region(center, region_code, request.user.id)
    fee = _fee_for_region(company, region_code, payload.get("shipping_fee"), request)
    event = handle_vendor_region_change(
        company.id, region_code, "activate", actor_reference=request.user.id,
        reason=str(payload.get("reason") or ""),
    )
    return event, center, fee
