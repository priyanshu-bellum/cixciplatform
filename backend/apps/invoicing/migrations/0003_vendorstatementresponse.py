import uuid

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('invoicing', '0002_invoiceline_order_trace'),
    ]

    operations = [
        migrations.CreateModel(
            name='VendorStatementResponse',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('vendor_company_reference', models.UUIDField(db_index=True)),
                ('response', models.CharField(choices=[('confirmed', 'Confirmed'), ('disputed', 'Disputed')], max_length=20)),
                ('note', models.TextField(blank=True)),
                ('references', models.JSONField(blank=True, default=list, help_text="The vendor's own document references")),
                ('statement_status', models.CharField(max_length=30)),
                ('statement_grand_total', models.DecimalField(decimal_places=4, max_digits=14)),
                ('responded_by', models.UUIDField()),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('statement', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='vendor_responses', to='invoicing.invoice')),
            ],
            options={
                'db_table': 'invoice_vendor_statement_response',
                'indexes': [models.Index(fields=['statement', 'created_at'], name='invoice_ven_stateme_ab9701_idx')],
            },
        ),
    ]
