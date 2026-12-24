from django.db import migrations, models


def mark_existing_archives(apps, schema_editor):
    construct = apps.get_model("core", "CloningConstruct")
    # Copy an explicit version only. Preserve incomplete evidence as unknown
    # and leave historical display-only snapshots and all source data intact.
    construct.objects.using(schema_editor.connection.alias).filter(
        archive_version__isnull=True,
        detail_display_snapshot__has_any_keys=["review", "genbank", "snapshot_sha256"],
    ).update(
        archive_version=models.Case(
            models.When(detail_display_snapshot__review__version=1, then=1),
            models.When(detail_display_snapshot__review__version=2, then=2),
            default=0,
            output_field=models.PositiveSmallIntegerField(),
        )
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0009_construct_submission_id")]

    operations = [
        migrations.AddField(
            model_name="cloningconstruct",
            name="archive_version",
            field=models.PositiveSmallIntegerField(editable=False, null=True),
        ),
        migrations.RunPython(mark_existing_archives, migrations.RunPython.noop),
    ]
