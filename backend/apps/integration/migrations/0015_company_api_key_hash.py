"""Company API keys are stored as a SHA-256 hash; the plain key column is removed.

Existing keys keep working: each is hashed in place before its plain value is dropped.
Not reversible: a plain key cannot be recovered from its hash.
"""
import hashlib

from django.db import migrations, models


def hash_existing_keys(apps, schema_editor):
    CompanyAPIKey = apps.get_model("integration", "CompanyAPIKey")
    for key in CompanyAPIKey.objects.all().iterator():
        key.token_hash = hashlib.sha256(key.token.encode("utf-8")).hexdigest()
        key.token_prefix = key.token[:14]
        key.save(update_fields=["token_hash", "token_prefix"])


class Migration(migrations.Migration):

    dependencies = [
        ("integration", "0014_finance_switch_versions_currency"),
    ]

    operations = [
        migrations.AddField(
            model_name="companyapikey",
            name="token_hash",
            field=models.CharField(max_length=64, null=True),
        ),
        migrations.AddField(
            model_name="companyapikey",
            name="token_prefix",
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.RunPython(hash_existing_keys, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="companyapikey",
            name="token_hash",
            field=models.CharField(max_length=64, unique=True),
        ),
        migrations.RemoveField(
            model_name="companyapikey",
            name="token",
        ),
    ]
