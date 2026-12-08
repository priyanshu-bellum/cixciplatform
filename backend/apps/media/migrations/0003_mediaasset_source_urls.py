from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('media', '0002_mediaasset_alt_text_mediaasset_display_order_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='mediaasset',
            name='source_urls',
            field=models.JSONField(blank=True, default=list),
        ),
    ]
