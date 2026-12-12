"""Delete vendor companies completely, so their names leave every vendor list.

    python manage.py purge_vendor_company --vendor Apple --vendor "New Vendor"           # dry run
    python manage.py purge_vendor_company --vendor Apple --vendor "New Vendor" --apply   # delete

Dry run performs every delete inside a transaction and rolls it back. A vendor that still has
products is refused: run purge_vendor_products first. A vendor named on an order, purchase order,
invoice or vendor finance record is refused unless --allow-orders; those records are kept and
then name a vendor that no longer exists.

Deleted: buyer relationships, memberships, entities, catalog connections (with their sync runs,
feed items and budgets), then the company and everything that cascades from it. Users whose only
company was the deleted vendor are deactivated, not deleted (their past actions stay linked).
Anything else that blocks the delete is listed and nothing is changed.
"""
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models.deletion import ProtectedError, RestrictedError


class DryRun(Exception):
    pass


class Command(BaseCommand):
    help = "Delete vendor companies and their links (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--vendor", action="append", required=True,
                            help="Vendor company name (exact, case-insensitive); repeat for several")
        parser.add_argument("--apply", action="store_true", help="Delete for real")
        parser.add_argument("--allow-orders", action="store_true",
                            help="Delete a vendor even when orders, purchase orders or invoices name it")

    def handle(self, *args, **options):
        from apps.tenant.models import Company
        vendors = []
        for name in options["vendor"]:
            matches = list(Company.objects.filter(name__iexact=name.strip(), company_type="vendor"))
            if len(matches) != 1:
                raise CommandError(f"Expected one vendor named {name!r}, found {len(matches)}.")
            vendors.append(matches[0])

        blocked = False
        for vendor in vendors:
            history = self._history(vendor)
            self.stdout.write(f"Vendor: {vendor.name} ({vendor.id})")
            for label, count in history.items():
                self.stdout.write(f"  {label}: {count}")
            if history.get("products"):
                self.stdout.write(self.style.ERROR("  REFUSED: products remain; run purge_vendor_products first."))
                blocked = True
            elif any(count for label, count in history.items() if label != "products") and not options["allow_orders"]:
                self.stdout.write(self.style.ERROR("  REFUSED: orders/invoices name this vendor; add --allow-orders."))
                blocked = True
        if blocked:
            return

        try:
            with transaction.atomic():
                for vendor in vendors:
                    for label, count in self._delete(vendor).items():
                        self.stdout.write(f"  {vendor.name}: {label}: {count}")
                if not options["apply"]:
                    raise DryRun()
        except DryRun:
            self.stdout.write(self.style.WARNING("DRY RUN: nothing deleted. Add --apply to delete."))
            return
        except (ProtectedError, RestrictedError) as error:
            objects = error.protected_objects if isinstance(error, ProtectedError) else error.restricted_objects
            self.stdout.write(self.style.ERROR("BLOCKED, nothing changed. Still linked: " + ", ".join(
                f"{label} x{count}" for label, count in Counter(o._meta.label for o in objects).items())))
            return
        self.stdout.write(self.style.SUCCESS("Deleted: " + ", ".join(v.name for v in vendors)))

    # Order, shipping, procurement, invoicing and vendor-finance records: history that names the vendor.
    HISTORY_APPS = {"routing", "procurement", "invoicing", "fulfillment"}
    HISTORY_MODELS = {"integration.SupplierOrderDispatch", "integration.VendorFinanceRecord",
                      "integration.VendorReturnRecord", "integration.VendorFinanceRecordVersion"}

    def _history(self, vendor):
        from django.apps import apps
        from apps.catalog.models import Product
        counts = {"products": Product.objects.filter(vendor_company_reference=vendor.id).count()}
        for model in apps.get_models():
            label = model._meta.label
            if model._meta.app_label not in self.HISTORY_APPS and label not in self.HISTORY_MODELS:
                continue
            for field in model._meta.concrete_fields:
                if field.name == "vendor_company_reference" or (field.is_relation and field.name == "vendor_company"):
                    count = model.objects.filter(**{field.attname: vendor.id}).count()
                    if count:
                        counts[label] = counts.get(label, 0) + count
        return counts

    @staticmethod
    def _delete(vendor):
        from apps.integration.models import (VendorCatalogBudget, VendorCatalogConnection, VendorCatalogItem,
                                             VendorCatalogSyncRun)
        from apps.tenant.models import Company, CompanyEntity, CompanyRelationship, CompanyUserMembership, User
        from apps.tenant.services import log_tenant_audit

        counts = {}
        log_tenant_audit("TENANT_VENDOR_PURGED", f"Vendor company {vendor.name} deleted with its links "
                         "(purge_vendor_company).", vendor.id, None)
        member_ids = set(CompanyUserMembership.objects.filter(company=vendor).values_list("user_id", flat=True))
        entities = CompanyEntity.objects.filter(company=vendor)
        member_ids |= set(User.objects.filter(entity__in=entities).values_list("id", flat=True))

        connections = VendorCatalogConnection.objects.filter(vendor_company=vendor)
        counts["catalog feed items"] = VendorCatalogItem.objects.filter(connection__in=connections).delete()[0]
        counts["catalog sync runs"] = VendorCatalogSyncRun.objects.filter(connection__in=connections).delete()[0]
        counts["catalog connections"] = connections.delete()[0]
        counts["catalog budgets"] = VendorCatalogBudget.objects.filter(vendor_company=vendor).delete()[0]
        counts["buyer relationships"] = CompanyRelationship.objects.filter(vendor_company=vendor).delete()[0]
        counts["memberships"] = CompanyUserMembership.objects.filter(company=vendor).delete()[0]
        # Users of this vendor with no other company left lose access; their rows stay for history.
        # CIXCI admins are never touched.
        orphaned = (User.objects.filter(id__in=member_ids, is_active=True, is_cixci_admin=False)
                    .exclude(company_memberships__isnull=False)
                    .exclude(entity__isnull=False, entity__in=CompanyEntity.objects.exclude(company=vendor)))
        counts["users deactivated"] = User.objects.filter(id__in=orphaned.values("id")).update(is_active=False)
        User.objects.filter(entity__in=entities).update(entity=None)
        counts["entities"] = entities.delete()[0]
        counts["company (with cascaded rows)"] = Company.objects.filter(pk=vendor.pk).delete()[0]
        return counts
