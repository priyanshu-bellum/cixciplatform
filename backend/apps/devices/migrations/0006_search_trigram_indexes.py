"""Trigram indexes for the global search (TASK-082).

PostgreSQL only: SQLite (tests, local runs) skips this. Django's icontains on PostgreSQL
compares UPPER("column"::text), so the indexes are on that expression. If the database user
may not create the pg_trgm extension, the migration logs it and skips the indexes; search
still works, without the index.
"""
import logging

from django.db import migrations

logger = logging.getLogger(__name__)

INDEXES = [
    ("device_device_name_trgm", "device_device", "name"),
    ("device_device_model_number_trgm", "device_device", "model_number"),
]


def create(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        try:
            cursor.execute("SAVEPOINT trgm_extension")
            cursor.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
            cursor.execute("RELEASE SAVEPOINT trgm_extension")
        except Exception as error:  # no permission for the extension: search works without the index
            cursor.execute("ROLLBACK TO SAVEPOINT trgm_extension")
            logger.warning("pg_trgm not available, search indexes skipped: %s", error)
            return
        for name, table, column in INDEXES:
            cursor.execute(f'CREATE INDEX IF NOT EXISTS {name} ON {table} USING gin (UPPER("{column}"::text) gin_trgm_ops)')


def drop(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cursor:
        for name, _table, _column in INDEXES:
            cursor.execute(f"DROP INDEX IF EXISTS {name}")


class Migration(migrations.Migration):
    dependencies = [("devices", "0005_alter_device_lifecycle_status")]
    operations = [migrations.RunPython(create, drop)]
