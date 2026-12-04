"""Dropdowns list their values alphabetically; edits and new values used to land at the end."""
import pytest

from apps.catalog.compatibility_values import NEGATIVE, value_catalog
from apps.catalog.models import DynamicDropdownConfig
from apps.devices.models import DeviceType, Manufacturer

pytestmark = pytest.mark.django_db


def test_dropdown_configs_are_alphabetical_within_each_field(admin_client):
    for value in ("Wireless Chargers", "cases", "Mount Holders", "Audio"):
        DynamicDropdownConfig.objects.create(field_name="product_category", value=value, display_name=value, status="active")
    # An edit must not move the row.
    DynamicDropdownConfig.objects.filter(value="Audio").update(status="inactive")
    rows = admin_client.get("/api/v1/catalog/dropdown-configs/", {"paginate": "false"}).data
    rows = rows.get("results", rows) if isinstance(rows, dict) else rows
    categories = [row["value"] for row in rows if row["field_name"] == "product_category"]
    assert categories == sorted(categories, key=str.casefold)
    assert categories.index("Mount Holders") < categories.index("Wireless Chargers")


def test_compatibility_values_sorted_with_not_compatible_last():
    DynamicDropdownConfig.objects.create(field_name="compatible_charging_interface", value="Apple Connector",
                                         display_name="Apple Connector", status="active")
    fields = value_catalog()["fields"]
    charging = [option["value"] for option in fields["compatible_charging_interface"]]
    assert charging[-1] == NEGATIVE
    assert charging[:-1] == sorted(charging[:-1], key=str.casefold)
    sizes = [option["value"] for option in fields["compatible_watch_case_size"]][:-1]
    assert sizes == sorted(sizes, key=lambda size: int(size.rstrip("m")))
    capacities = [option["value"] for option in fields["memory_capacity"]]
    assert capacities.index("16GB") < capacities.index("128GB") < capacities.index("1TB")


def test_device_types_and_manufacturers_are_alphabetical(admin_client):
    for name in ("Tablet", "earbuds", "Phone"):
        DeviceType.objects.create(name=name, code=name.lower(), status="active")
    for name in ("Samsung", "apple", "Google"):
        Manufacturer.objects.create(name=name)
    for url in ("/api/v1/devices/types/", "/api/v1/devices/manufacturers/"):
        data = admin_client.get(url, {"paginate": "false"}).data
        rows = data.get("results", data) if isinstance(data, dict) else data
        names = [row["name"] for row in rows]
        assert names == sorted(names, key=str.casefold), url
