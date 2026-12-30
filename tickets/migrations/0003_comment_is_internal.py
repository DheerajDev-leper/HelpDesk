from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("tickets", "0002_ticket_resolved_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="comment",
            name="is_internal",
            field=models.BooleanField(default=False),
        ),
    ]
