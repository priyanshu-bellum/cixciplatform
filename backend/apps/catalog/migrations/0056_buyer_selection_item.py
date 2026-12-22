import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive: the buyer team's shared selection of products to add (user decision, 2026-12-22)."""

    dependencies = [
        ("catalog", "0055_pre_rule_added_devices"),
    ]

    operations = [
        migrations.CreateModel(
            name="BuyerSelectionItem",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("company_scope_reference", models.UUIDField(db_index=True)),
                ("buyer_entity_reference", models.UUIDField(db_index=True)),
                ("device_reference", models.UUIDField(blank=True, null=True)),
                ("chosen_devices", models.JSONField(blank=True, null=True)),
                ("added_by", models.UUIDField()),
                ("updated_by", models.UUIDField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("product", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="buyer_selections", to="catalog.product")),
            ],
            options={
                "db_table": "catalog_buyer_selection_item",
                "ordering": ["created_at"],
                "constraints": [models.UniqueConstraint(fields=("buyer_entity_reference", "product"), name="unique_buyer_selection_product")],
            },
        ),
    ]
