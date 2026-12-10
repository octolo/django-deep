from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("testapp", "0003_email_metadata"),
    ]

    operations = [
        migrations.AddField(
            model_name="email",
            name="amount",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=10, null=True
            ),
        ),
        migrations.AddField(
            model_name="email",
            name="score",
            field=models.FloatField(blank=True, null=True),
        ),
    ]
