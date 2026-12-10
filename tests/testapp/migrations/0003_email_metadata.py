from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("testapp", "0002_alter_email_created_at_alter_email_date_at_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="email",
            name="metadata",
            field=models.JSONField(blank=True, null=True),
        ),
    ]
