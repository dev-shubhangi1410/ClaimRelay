from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("claims", "0002_case_access_token")]

    operations = [
        migrations.AddField(
            model_name="case",
            name="demo_key",
            field=models.CharField(blank=True, editable=False, max_length=32, null=True, unique=True),
        ),
    ]
