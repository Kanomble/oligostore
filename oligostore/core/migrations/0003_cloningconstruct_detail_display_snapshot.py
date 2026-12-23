from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0002_alter_sequencefile_file_type"),
    ]

    operations = [
        migrations.AddField(
            model_name="cloningconstruct",
            name="detail_display_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
