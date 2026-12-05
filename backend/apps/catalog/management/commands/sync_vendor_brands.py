"""Register vendors that sell under their own company name as approved brands.

A vendor such as Cell Helmet or Sahara Cases is its own brand, but the name was
missing from the approved brand list, the Brand registry and the vendor's Owned
relationship, so product forms, bulk upload and filters did not offer it.
Dry run by default; --apply writes, with audit records.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalog.models import Brand, DynamicDropdownConfig, Product, VendorBrandRelationship
from apps.tenant.models import Company, User


class Command(BaseCommand):
    help = "Add vendors whose products carry their own company name as brand to the approved brand list (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write the changes (default: only report them).")
        parser.add_argument("--actor", default="", help="Email of the CIXCI admin recorded as approver (default: first active admin).")

    def handle(self, *args, **options):
        actor = User.objects.filter(email__iexact=options["actor"]).first() if options["actor"] else \
            User.objects.filter(is_cixci_admin=True, is_active=True).order_by("pk").first()
        if actor is None or not actor.is_cixci_admin:
            raise CommandError("A CIXCI admin is required as approver (--actor).")
        plans = []
        for vendor in Company.objects.filter(company_type="vendor").exclude(status__in=["retired", "archived"]).order_by("name"):
            name = " ".join(vendor.name.split())
            brand_names = set(Product.objects.filter(vendor_company_reference=vendor.id).exclude(brand="").values_list("brand", flat=True))
            own = sorted(brand for brand in brand_names if " ".join(brand.split()).casefold() == name.casefold())
            if not own:
                continue
            brand_name = own[0]
            dropdown = DynamicDropdownConfig.objects.filter(field_name="brand", value__iexact=brand_name).first()
            brand = Brand.objects.filter(canonical_key=brand_name.casefold()).first()
            link = VendorBrandRelationship.objects.filter(vendor_company=vendor, brand=brand).first() if brand else None
            steps = []
            if dropdown is None:
                steps.append("add to the approved brand list")
            elif dropdown.status != "active":
                steps.append("activate in the approved brand list")
            if brand is None:
                steps.append("create Brand")
            elif not brand.is_active:
                steps.append("activate Brand")
            if link is None:
                steps.append("add Owned relationship")
            elif not link.is_active:
                steps.append("activate relationship")
            if steps:
                plans.append((vendor, brand_name, steps))
        if not plans:
            self.stdout.write("Nothing to do: every vendor that sells under its own name is already an approved brand.")
            return
        for vendor, brand_name, steps in plans:
            self.stdout.write(f"{vendor.name} ({vendor.status}): brand '{brand_name}' -> {', '.join(steps)}")
        if not options["apply"]:
            self.stdout.write(self.style.WARNING(f"Dry run: {len(plans)} vendor(s). Run again with --apply to write."))
            return
        from apps.catalog.compatibility_configuration import audit_configuration, configuration_snapshot
        from apps.integration.catalog_brands_api import log_brand_change
        with transaction.atomic():
            for vendor, brand_name, _steps in plans:
                dropdown = DynamicDropdownConfig.objects.filter(field_name="brand", value__iexact=brand_name).first()
                before = configuration_snapshot(dropdown)
                if dropdown is None:
                    dropdown = DynamicDropdownConfig.objects.create(field_name="brand", value=brand_name, display_name=brand_name, status="active")
                    audit_configuration(dropdown, before, actor)
                elif dropdown.status != "active":
                    dropdown.status = "active"
                    dropdown.save(update_fields=["status"])
                    audit_configuration(dropdown, before, actor)
                brand, created = Brand.objects.get_or_create(canonical_key=brand_name.casefold(), defaults={"name": brand_name})
                if created or not brand.is_active:
                    brand.is_active = True
                    brand.save()
                    log_brand_change(actor, brand, ["name", "is_active"])
                link, created = VendorBrandRelationship.objects.get_or_create(vendor_company=vendor, brand=brand,
                    defaults={"relationship_type": "owned", "approved_by": actor})
                if created or not link.is_active:
                    link.is_active = True
                    link.approved_by = actor
                    link.save()
                    log_brand_change(actor, link, ["relationship_type", "is_active"], vendor.id)
        from apps.catalog.services import invalidate_buyer_projection_cache
        invalidate_buyer_projection_cache("supplier_brand_configuration")
        self.stdout.write(self.style.SUCCESS(f"Applied for {len(plans)} vendor(s)."))
