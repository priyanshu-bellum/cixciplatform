from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('invoicing', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='invoiceline',
            name='source_order_reference',
            field=models.UUIDField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name='invoiceline',
            name='source_suborder_reference',
            field=models.UUIDField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name='invoiceline',
            name='buyer_order_number',
            field=models.CharField(blank=True, max_length=200),
        ),
        migrations.AddField(
            model_name='invoiceline',
            name='sku',
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name='invoiceline',
            name='upc',
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name='invoiceline',
            name='delivered_date',
            field=models.DateField(blank=True, null=True),
        ),
    ]
