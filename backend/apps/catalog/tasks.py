import pytz
from django.utils import timezone
from celery import shared_task
from apps.catalog.models import Product, ProductStatus
from apps.catalog.services import log_catalog_audit
from apps.catalog.normalization import format_description_html, format_description_plaintext
from apps.media.utils import media_short_url

@shared_task
def update_product_statuses_by_date():
    """
    Automated job to:
    1. Move eligible products from Inactive to Active when Launch Date is reached (Launch Date <= today_est).
    2. Move eligible products from Active to EOL when EOL Date is reached (EOL Date <= today_est).
    """
    est = pytz.timezone("US/Eastern")
    today_est = timezone.now().astimezone(est).date()
    
    # 1. Inactive -> Active
    inactive_products = Product.objects.filter(status=ProductStatus.INACTIVE, launch_date__lte=today_est)
    from apps.media.readiness import compute_media_readiness
    for prod in inactive_products:
        if prod.launch_date.year == 9999:
            continue
        # Rule §31: a product cannot become Active, buyer-facing, downloadable,
        # exportable or orderable until it has at least one valid, approved,
        # transparent PNG primary image. A product that is still media
        # incomplete stays Inactive until its images are uploaded.
        if not compute_media_readiness(prod).is_ready:
            continue
        prod.status = ProductStatus.ACTIVE
        # Save updating only status to trigger signals and log
        prod.save(update_fields=["status", "updated_at"])
        
    # 2. Active -> EOL
    active_products = Product.objects.filter(status=ProductStatus.ACTIVE, eol_date__lte=today_est)
    for prod in active_products:
        prod.status = ProductStatus.EOL
        prod.save(update_fields=["status", "updated_at"])


@shared_task
def process_buyer_export_job(job_id):
    """Serialize execution and never rewrite a completed historical export."""
    from django.db import transaction
    from .models import BuyerProductExportJob
    try:
        with transaction.atomic():
            job = BuyerProductExportJob.objects.select_for_update().filter(pk=job_id).first()
            if job is None or job.status in ("completed", "cancelled", "canceled"):
                return
            _process_buyer_export_job(job_id)
    except Exception as error:
        BuyerProductExportJob.objects.filter(pk=job_id).exclude(status="completed").update(
            status="failed", failure_details=str(error), completed_at=timezone.now())
        raise


def _process_buyer_export_job(job_id):
    """
    Background Celery task to process and format buyer product exports.
    Saves the output to MEDIA_ROOT and creates a MediaAsset record.
    """
    from apps.catalog.models import BuyerProductExportJob, BuyerProductExportSelectionSnapshot, Product
    from apps.media.models import MediaAsset
    from django.conf import settings
    from django.utils import timezone
    import json
    import csv
    import os
    import uuid

    try:
        job = BuyerProductExportJob.objects.get(id=job_id)
    except BuyerProductExportJob.DoesNotExist:
        return

    job.status = "running"
    job.started_at = timezone.now()
    job.save()

    try:
        # Resolve product_ids
        snapshot = BuyerProductExportSelectionSnapshot.objects.filter(export_job=job).first()
        product_ids = snapshot.product_ids if snapshot else []

        if not product_ids:
            # If no explicit product_ids selected, resolve from the buyer's compatibility projection
            from apps.catalog.models import BuyerScopedCompatibilityProjection
            proj = BuyerScopedCompatibilityProjection.objects.filter(
                buyer_reference=job.buyer_reference,
                company_scope_reference=job.company_scope_reference,
                buyer_entity_reference=job.buyer_entity_reference
            ).first()
            if proj:
                product_ids = list(proj.compatible_product_ids)
                if job.include_incompatible:
                    product_ids.extend(list(proj.incompatible_product_ids))
            
            # Update selection snapshot with resolved product_ids if it exists
            if snapshot:
                BuyerProductExportSelectionSnapshot.objects.filter(id=snapshot.id).update(product_ids=product_ids)

        # Revalidate current scope and existing catalog policies at execution.
        from django.contrib.auth import get_user_model
        from django.core.exceptions import ValidationError
        from .services import ensure_buyer_compatibility_projection
        from .compatibility_contract import entity_portfolio_device_ids
        actor = get_user_model().objects.select_related("entity__company").filter(pk=job.buyer_reference, is_active=True).first()
        if (not actor or not actor.entity or actor.entity.company.company_type != "buyer"
                or actor.entity_id != job.buyer_entity_reference
                or actor.entity.company_id != job.company_scope_reference):
            raise ValidationError("The export's buyer entity is no longer authorized.")
        from apps.tenant.services import check_access
        if not check_access(actor, "catalog.product.read", company_id=job.company_scope_reference).granted:
            raise ValidationError("The buyer no longer has authorized catalog access.")
        projection = ensure_buyer_compatibility_projection(actor, trigger="export_revalidation", force=True)
        allowed_products = set(projection.compatible_product_ids if projection else [])
        if snapshot is None or not snapshot.product_ids:
            product_ids = list(allowed_products)
        portfolio = entity_portfolio_device_ids(job.company_scope_reference, job.buyer_entity_reference)
        # The devices these products are added for (BR-EXP-002); none chosen: every portfolio device.
        from .buyer_added import added_devices, compatible_pairs, job_devices
        chosen = job_devices(job, portfolio)
        if (job.device_references or job.device_reference) and not chosen <= {str(value) for value in portfolio}:
            raise ValidationError("The selected device is outside the current eligible Buyer Entity portfolio.")
        added_for = compatible_pairs(product_ids, chosen)
        products = Product.objects.filter(id__in=[value for value in product_ids if str(value) in allowed_products & set(added_for)])
        from .source_visibility import eligible_vendor_sources
        products = eligible_vendor_sources(products)
        product_ids = [str(value) for value in products.values_list("id", flat=True)]
        # Compatibility sent = the devices each product is added for, now and before, that are still
        # in the portfolio and still fit; never the rest of the portfolio.
        earlier = added_devices(job.company_scope_reference, job.buyer_entity_reference, product_ids, pending=False)
        wanted = {product_id: added_for.get(product_id, set()) | earlier.get(product_id, set()) for product_id in product_ids}
        fits = compatible_pairs(product_ids, {device for devices in wanted.values() for device in devices} & {str(value) for value in portfolio})
        from apps.devices.models import Device
        names = {str(device.id): str(device) for device in Device.objects.filter(id__in=portfolio)}
        device_names = {product_id: {names[device] for device in wanted[product_id] & fits.get(product_id, set()) if device in names}
                        for product_id in product_ids}

        # ── Media readiness gate (Rule §25) ──
        # Buyer exports may include ONLY products whose primary image is a
        # valid, transparent PNG. Products that are media-incomplete are
        # excluded from the export output (unless the buyer's export rules
        # explicitly opt in via allow_media_missing).
        include_media_missing = bool(getattr(job, "include_media_missing", False))
        if not include_media_missing:
            from apps.media.readiness import valid_primary_asset_ids
            valid_ids = valid_primary_asset_ids()
            media_ready_ids = [
                p.id for p in products
                if getattr(p, "primary_image_reference", None) in valid_ids
            ]
            products = products.filter(id__in=media_ready_ids)
            product_ids = [str(pid) for pid in media_ready_ids]

        job.product_count = products.count()

        # Build products snapshot
        from apps.tenant.models import Company
        from apps.media.models import MediaAsset
        from django.conf import settings
        products_snapshot = []
        from .offer_services import freeze_export_selection, mapping_reference
        from apps.tenant.models import CompanyEntity
        export_company = Company.objects.get(pk=job.company_scope_reference)
        export_entity = CompanyEntity.objects.get(pk=job.buyer_entity_reference, company=export_company)
        export_mappings = {p.pk: freeze_export_selection(product=p, company=export_company, entity=export_entity,
            storefront=job.storefront, job=job, actor=actor) for p in products}
        for p in products:
            vendor = Company.objects.filter(id=p.vendor_company_reference).first()
            vendor_name = vendor.name if vendor else "Unknown Vendor"
            
            # Resolve image URL
            image_url = ""
            if p.primary_image_reference:
                try:
                    asset = MediaAsset.objects.get(id=p.primary_image_reference)
                    if asset.status == "ready":
                        image_url = media_short_url(asset.id)
                except Exception:
                    pass
            if not image_url and isinstance(p.media_references, list) and len(p.media_references) > 0:
                image_url = p.media_references[0]

            products_snapshot.append({
                **mapping_reference(export_mappings[p.pk]),
                "product_id": str(p.id),
                "vendor_name": vendor_name,
                "primary_image_url": image_url or "",
                "product_name": p.name,
                "sku": p.sku,
                "upc": p.upc or "",
                "device_compatibility": sorted(device_names.get(str(p.id), set())),
            })

        if snapshot:
            BuyerProductExportSelectionSnapshot.objects.filter(id=snapshot.id).update(
                product_ids=product_ids,
                exported_products_snapshot=products_snapshot
            )

        # Pre-cache vendor data (return address sent once per vendor per spec)
        vendor_cache = {}  # vendor_id -> Company
        vendor_address_emitted = set()  # track which vendors already had address emitted

        def resolve_vendor(vendor_id):
            if vendor_id not in vendor_cache:
                vendor_cache[vendor_id] = Company.objects.filter(id=vendor_id).first()
            return vendor_cache[vendor_id]

        def resolve_image_url(product):
            url = ""
            if product.primary_image_reference:
                try:
                    asset = MediaAsset.objects.get(id=product.primary_image_reference)
                    if asset.status == "ready":
                        url = media_short_url(asset.id)
                except Exception:
                    pass
            if not url and isinstance(product.media_references, list) and len(product.media_references) > 0:
                url = product.media_references[0]
            return url

        def build_product_row(p, output_format="json"):
            vendor = resolve_vendor(p.vendor_company_reference)
            vendor_name = vendor.name if vendor else "Unknown Vendor"
            image_url = resolve_image_url(p)

            # §14: Format description per buyer API contract
            raw_desc = p.description or ""
            if output_format in ("json", "API"):
                formatted_desc = format_description_html(raw_desc)
            else:
                formatted_desc = format_description_plaintext(raw_desc)

            # Vendor return address: sent once per vendor per buyer (per spec)
            vendor_id = str(p.vendor_company_reference)
            emit_address = vendor_id not in vendor_address_emitted
            if emit_address:
                vendor_address_emitted.add(vendor_id)

            return {
                **mapping_reference(export_mappings[p.pk]),
                # Required fields
                "vendor": vendor_name,
                "vendor_name": vendor_name,
                "product_name": p.name,
                "product_type": p.product_type or "",
                "product_category": p.product_category or "",
                "sku": p.sku,
                "upc": p.upc or "",
                "product_status": p.status,
                "selling_status": p.selling_status or "",
                "launch_date": str(p.launch_date) if p.launch_date else "",
                "release_date": str(p.release_date) if p.release_date else "",
                "exported_date": timezone.now().isoformat(),
                "msrp": str(p.msrp) if p.msrp is not None else "",
                "buyer_wholesale_price": str(export_prices[p.pk]) if p.pk in export_prices else (str(p.buyer_wholesale_price) if p.buyer_wholesale_price is not None else ""),
                "vendor_color": p.color or "",
                "system_color": p.system_color or "",
                "device_compatibility": "; ".join(sorted(device_names.get(str(p.id), set()))),
                "product_description": formatted_desc,
                "image_urls": image_url,
                "brand_warranty": p.warranty or "",
                "inventory_level": str(p.inventory_level) if p.inventory_level is not None else "",
                "inventory_threshold": str(p.inventory_threshold) if p.inventory_threshold is not None else "",
                "length": str(p.length) if p.length is not None else "",
                "width": str(p.width) if p.width is not None else "",
                "height": str(p.height) if p.height is not None else "",
                "weight": str(p.weight) if p.weight is not None else "",
                "meta_title": p.meta_title or "",
                "meta_description": p.meta_description or "",
                # Vendor return address (once per vendor)
                "vendor_return_address1": (vendor.return_address_line1 if vendor else "") if emit_address else "",
                "vendor_return_address2": (vendor.return_address_line2 if vendor else "") if emit_address else "",
                "vendor_return_city": (vendor.return_city if vendor else "") if emit_address else "",
                "vendor_return_state": (vendor.return_state if vendor else "") if emit_address else "",
                "vendor_return_zip_code": (vendor.return_zip_code if vendor else "") if emit_address else "",
                # Non-required fields (included if data exists)
                "sale_price": str(p.sale_price) if p.sale_price is not None else "",
                "short_description": p.short_description or "",
                "promotional_information": p.promo_information or "",
                "map_price": str(p.map_price) if p.map_price is not None else "",
            }

        # Format output
        content = ""
        filename = f"export_{job.id}.json" if job.format == "API" else f"export_{job.id}.{job.format}"
        mime_type = "application/json" if job.format == "API" else "text/csv"

        from apps.pricing.models import EffectivePriceSnapshot
        price_by_id = dict(EffectivePriceSnapshot.objects.filter(pk__in=[mapping.pricing_snapshot_reference for mapping in export_mappings.values() if mapping.pricing_snapshot_reference]).values_list('pk', 'buyer_facing_price'))
        export_prices = {pid: price_by_id[mapping.pricing_snapshot_reference] for pid, mapping in export_mappings.items() if mapping.pricing_snapshot_reference in price_by_id}
        export_headers = [
            "export_mapping_id", "supplier_id", "mapping_version", "mapping_status", "integration_scope_id",
            "vendor", "vendor_name", "product_name", "product_type", "product_category", "sku", "upc",
            "product_status", "selling_status", "launch_date", "release_date", "exported_date", "msrp", "buyer_wholesale_price",
            "vendor_color", "system_color", "device_compatibility",
            "product_description", "image_urls", "brand_warranty", "inventory_level", "inventory_threshold",
            "length", "width", "height", "weight",
            "meta_title", "meta_description",
            "vendor_return_address1", "vendor_return_address2",
            "vendor_return_city", "vendor_return_state", "vendor_return_zip_code",
            "sale_price", "short_description", "promotional_information", "map_price",
        ]

        if job.format in ["json", "API"]:
            mime_type = "application/json"
            data_list = [build_product_row(p, output_format="json") for p in products]
            content = json.dumps(data_list, indent=2)
        elif job.format == "xlsx":
            mime_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            content = None
        else:
            import io
            f_out = io.StringIO()
            writer = csv.writer(f_out)
            writer.writerow(export_headers)
            for p in products:
                row_data = build_product_row(p, output_format="csv")
                writer.writerow([row_data.get(h, "") for h in export_headers])
            content = f_out.getvalue()
            mime_type = "text/csv"

        # Create a MediaAsset for the output file
        storage_key = f"exports/{job.company_scope_reference}/{job.id}/{filename}"

        full_path = os.path.join(settings.MEDIA_ROOT, storage_key)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)

        if job.format == "xlsx":
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
            from openpyxl.utils import get_column_letter

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Product Export"

            header_font = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
            header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
            header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
            thin_border = Border(
                left=Side(style="thin", color="B0B0B0"),
                right=Side(style="thin", color="B0B0B0"),
                top=Side(style="thin", color="B0B0B0"),
                bottom=Side(style="thin", color="B0B0B0"),
            )

            display_headers = [h.replace("_", " ").title() for h in export_headers]
            for col_idx, header_name in enumerate(display_headers, start=1):
                cell = ws.cell(row=1, column=col_idx, value=header_name)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = header_align
                cell.border = thin_border
                ws.column_dimensions[get_column_letter(col_idx)].width = max(14, len(header_name) + 4)

            ws.row_dimensions[1].height = 30
            ws.freeze_panes = "A2"

            for row_idx, p in enumerate(products, start=2):
                row_data = build_product_row(p, output_format="xlsx")
                for col_idx, h in enumerate(export_headers, start=1):
                    cell = ws.cell(row=row_idx, column=col_idx, value=row_data.get(h, ""))
                    cell.border = thin_border

            wb.save(full_path)
            file_size = os.path.getsize(full_path)
        else:
            with open(full_path, "w", encoding="utf-8") as f:
                f.write(content)
            file_size = len(content.encode("utf-8"))

        asset = MediaAsset.objects.create(
            id=uuid.uuid4(),
            asset_type="document",
            status="ready",
            owner_module="catalog",
            owner_record_id=job.id,
            company_scope_reference=job.company_scope_reference,
            original_filename=filename,
            file_extension="json" if job.format == "API" else job.format,
            mime_type=mime_type,
            storage_key=storage_key,
            storage_provider="local",
            file_size_bytes=file_size,
            content_hash=uuid.uuid4().hex
        )

        # Update job status
        job.output_file_reference = asset.id
        job.status = "completed"
        job.completed_at = timezone.now()
        job.save()

        # One added record per product and device it was added for (BR-EXP-002).
        from apps.catalog.models import BuyerProductExportDate
        for product_id in product_ids:
            for device_id in sorted(added_for.get(product_id, set())):
                BuyerProductExportDate.objects.update_or_create(
                    company_scope_reference=job.company_scope_reference,
                    buyer_entity_reference=job.buyer_entity_reference,
                    product_id=product_id,
                    device_reference=device_id,
                    defaults={
                        "buyer_reference": job.buyer_reference,
                        "exported_at": job.completed_at,
                    }
                )

    except Exception as e:
        job.status = "failed"
        job.completed_at = timezone.now()
        job.failure_details = str(e)
        job.save()
        raise e

