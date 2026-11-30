import secrets

from django.db import migrations, models
import claims.models


def fill_existing_tokens(apps, schema_editor):
    Case = apps.get_model("claims", "Case")
    for case in Case.objects.using(schema_editor.connection.alias).filter(access_token__isnull=True).iterator():
        case.access_token = secrets.token_urlsafe(32)
        case.save(update_fields=["access_token"])


class Migration(migrations.Migration):
    dependencies = [("claims", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="case",
            name="access_token",
            field=models.CharField(max_length=64, null=True, editable=False),
        ),
        migrations.RunPython(fill_existing_tokens, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="case",
            name="access_token",
            field=models.CharField(default=claims.models.generate_case_access_token, editable=False, max_length=64, unique=True),
        ),
    ]
