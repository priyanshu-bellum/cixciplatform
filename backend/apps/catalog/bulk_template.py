"""The bulk upload template, shared by the empty template download and the product
export, so an exported file can be edited and imported again without remapping."""
from apps.catalog.models import DynamicDropdownConfig, ProductStatus

# (header, column width). The bulk importer matches these headers by letters and digits.
TEMPLATE_COLUMNS = [
    ("Brand", 22),
    ("Product Name", 35),
    ("Series", 22),
    ("Product Status", 18),
    ("EOL Date", 16),
    ("Product Category", 28),
    ("SKU", 20),
    ("UPC", 18),
    ("Launch Date", 16),
    ("Release Date", 16),
    ("Color", 16),
    ("System Color", 16),
    ("Vendor Wholesale Price", 24),
    ("MSRP", 12),
    ("MAP Price", 14),
    ("Sale Price", 14),
    ("Recommended Accessory", 24),
    ("Inventory Level", 18),
    ("Device Compatibility", 30),
    ("Universal Device Types", 24),
    ("Length", 12),
    ("Width", 12),
    ("Height", 12),
    ("Weight", 12),
    ("Brand Warranty", 18),
    ("Short Description", 30),
    ("Product Description", 40),
    ("Promo Information", 28),
    ("Image URL 1", 30),
    ("Image URL 2", 30),
    ("Image URL 3", 30),
    ("Image URL 4", 30),
    ("Image URL 5", 30),
    ("Meta Title", 30),
    ("Meta Description", 35),
]
VENDOR_STATUSES = {ProductStatus.ACTIVE, ProductStatus.INACTIVE, ProductStatus.EOL, ProductStatus.OUT_OF_STOCK}
# Matches that came from a Universal type or a feature are recalculated, not declared per device.
DERIVED_BASES = {"universal_device_type", "feature_evidence"}


def build_template_workbook(rows=()):
    """The styled template sheet with its dropdowns, followed by ``rows`` (header -> value)."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bulk Upload Template"
    header_font = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    side = Side(style="thin", color="B0B0B0")
    thin_border = Border(left=side, right=side, top=side, bottom=side)
    for col_idx, (col_name, col_width) in enumerate(TEMPLATE_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.font, cell.fill, cell.alignment, cell.border = header_font, header_fill, header_alignment, thin_border
        ws.column_dimensions[get_column_letter(col_idx)].width = col_width
    ws.row_dimensions[1].height = 30
    ws.freeze_panes = "A2"

    col_index = {name: idx for idx, (name, _) in enumerate(TEMPLATE_COLUMNS, start=1)}
    text_columns = {col_index["SKU"], col_index["UPC"]}
    for row_idx, row in enumerate(rows, start=2):
        for name, idx in col_index.items():
            value = row.get(name)
            if value in (None, ""):
                continue
            cell = ws.cell(row=row_idx, column=idx, value=value)
            if idx in text_columns:
                # Keep leading zeros of UPCs and numeric SKUs.
                cell.number_format = "@"
    last_row = max(1000, len(rows) + 1)

    def dropdown(column, values, title, error):
        if not values:
            return
        formula = ",".join(values)
        validation = DataValidation(type="list", formula1=f'"{formula}"', allow_blank=True, showErrorMessage=True,
                                    errorTitle=title, error=error)
        letter = get_column_letter(col_index[column])
        validation.add(f"{letter}2:{letter}{last_row}")
        ws.add_data_validation(validation)

    status_labels = [label for value, label in ProductStatus.choices if value in VENDOR_STATUSES]
    dropdown("Product Status", status_labels, "Invalid Status", f"Please select one of: {','.join(status_labels)}.")
    dropdown("Product Category", list(DynamicDropdownConfig.objects.filter(field_name="product_category", status="active")
             .values_list("value", flat=True).order_by("value")), "Invalid Category", "Please select a valid Product Category.")
    dropdown("System Color", list(DynamicDropdownConfig.objects.filter(field_name="system_color", status="active")
             .values_list("value", flat=True).order_by("value")), "Invalid System Color", "Please select a valid System Color.")
    return wb


def product_image_urls(product):
    """The product's images as served by CIXCI, primary first."""
    from apps.media.utils import media_short_url
    urls = [media_short_url(product.primary_image_reference)] if product.primary_image_reference else []
    for url in product.media_references or []:
        if url and url not in urls:
            urls.append(url)
    return urls


def product_template_rows(products):
    """One template row per product, in the encodings the bulk importer reads back."""
    from collections import defaultdict
    from apps.catalog.models import ProductCompatibilityAssertion, ProductUniversalDeviceTypeScope
    from apps.devices.models import Device

    products = list(products)
    ids = [product.pk for product in products]
    declared = defaultdict(list)
    for product_id, device_id in ProductCompatibilityAssertion.objects.filter(
            product_id__in=ids, is_compatible=True, is_excluded=False).exclude(
            compatibility_basis__in=DERIVED_BASES).values_list("product_id", "device_reference"):
        declared[product_id].append(device_id)
    types = defaultdict(list)
    for product_id, type_name in ProductUniversalDeviceTypeScope.objects.filter(
            product_id__in=ids, is_active=True).values_list("product_id", "device_type__name").order_by("device_type__name"):
        types[product_id].append(type_name)
    # Devices are written by display name ("Apple iPhone 12"); a name that two devices
    # share, or that another device uses as its bare name, is written as the Device ID.
    wanted = {device_id for values in declared.values() for device_id in values}
    labels = {}
    if wanted:
        devices = list(Device.objects.select_related("manufacturer"))
        display_count, bare_names = defaultdict(int), defaultdict(int)
        for device in devices:
            display_count[" ".join(str(device).split()).casefold()] += 1
            bare_names[device.name.casefold()] += 1
        for device in devices:
            if device.pk in wanted:
                key = " ".join(str(device).split()).casefold()
                unique = display_count[key] == 1 and bare_names.get(key, 0) == 0
                labels[device.pk] = str(device) if unique else str(device.pk)
    status_labels = dict(ProductStatus.choices)

    def date(value):
        return value.strftime("%m/%d/%Y") if value else ""

    def number(value):
        return float(value) if value is not None else ""

    rows = []
    for product in products:
        images = product_image_urls(product)
        universal = types.get(product.pk, []) if product.compatibility_mode == "universal_device_type" else []
        devices = [] if universal else sorted(labels[device_id] for device_id in declared.get(product.pk, []) if device_id in labels)
        system_colors = product.system_colors or ([product.system_color] if product.system_color else [])
        row = {
            "Brand": product.brand, "Product Name": product.name, "Series": product.series,
            "Product Status": status_labels.get(product.status, product.status), "EOL Date": date(product.eol_date),
            "Product Category": product.product_category, "SKU": product.sku, "UPC": product.upc,
            "Launch Date": date(product.launch_date), "Release Date": date(product.release_date),
            "Color": product.color, "System Color": "; ".join(system_colors),
            "Vendor Wholesale Price": number(product.vendor_wholesale_price_amount), "MSRP": number(product.msrp),
            "MAP Price": number(product.map_price), "Sale Price": number(product.sale_price),
            "Recommended Accessory": "Yes" if product.recommended_accessory else "No",
            "Inventory Level": product.inventory_level if product.inventory_level is not None else "",
            "Device Compatibility": "; ".join(devices), "Universal Device Types": "; ".join(universal),
            "Length": number(product.length), "Width": number(product.width), "Height": number(product.height),
            "Weight": number(product.weight), "Brand Warranty": product.warranty,
            "Short Description": product.short_description, "Product Description": product.description,
            "Promo Information": product.promo_information, "Meta Title": product.meta_title,
            "Meta Description": product.meta_description,
        }
        for index, url in enumerate(images[:5], start=1):
            row[f"Image URL {index}"] = url
        rows.append(row)
    return rows
