from django.db import migrations, models
from django.db.models import OuterRef, Subquery


def set_existing_versions(apps, schema_editor):
    request = apps.get_model("core", "Request")
    item = apps.get_model("core", "RequestItem")
    database = schema_editor.connection.alias
    version = request.objects.using(database).filter(pk=OuterRef("request_id"))
    item.objects.using(database).update(
        submission_version=Subquery(version.values("version")[:1]),
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0002_request_submission")]

    operations = [
        migrations.AddField(
            model_name="resource",
            name="is_active",
            field=models.BooleanField(
                default=True,
                verbose_name="доступен для новых заявок",
            ),
        ),
        migrations.AddField(
            model_name="requestitem",
            name="submission_version",
            field=models.PositiveIntegerField(default=0, verbose_name="версия подачи"),
        ),
        migrations.RunPython(set_existing_versions, migrations.RunPython.noop),
    ]
