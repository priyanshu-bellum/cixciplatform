from datetime import timedelta

from django.db import migrations, models


def every_four_hours(apps, schema_editor):
    """Scheduled connections waiting up to a week now sync within four hours of their last sync."""
    from django.utils import timezone
    Connection = apps.get_model("integration", "VendorCatalogConnection")
    now = timezone.now()
    for connection in Connection.objects.filter(schedule_enabled=True, is_retired=False, next_sync_at__isnull=False):
        sooner = max((connection.last_synced_at or now) + timedelta(hours=connection.sync_interval_hours), now)
        if sooner < connection.next_sync_at:
            connection.next_sync_at = sooner
            connection.save(update_fields=["next_sync_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("integration", "0017_vendor_item_resolved_review"),
    ]

    operations = [
        migrations.AddField(
            model_name="vendorcatalogconnection",
            name="sync_interval_hours",
            field=models.PositiveSmallIntegerField(default=4),
        ),
        migrations.AddField(
            model_name="vendorcatalogsyncrun",
            name="stock_updated_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.RunPython(every_four_hours, migrations.RunPython.noop),
    ]
