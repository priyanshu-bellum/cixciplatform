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
    ("catalog_product_name_trgm", "catalog_product", "name"),
    ("catalog_product_sku_trgm", "catalog_product", "sku"),
    ("catalog_product_upc_trgm", "catalog_product", "upc"),
    ("catalog_product_brand_trgm", "catalog_product", "brand"),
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
    dependencies = [("catalog", "0051_vendor_size_mapping")]
    operations = [migrations.RunPython(create, drop)]
