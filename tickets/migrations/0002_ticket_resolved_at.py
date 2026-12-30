from django.db import migrations, models
from django.db.models import F


def set_existing_resolution_dates(apps, schema_editor):
    Ticket = apps.get_model("tickets", "Ticket")
    Ticket.objects.filter(status__in=["resolved", "closed"], resolved_at__isnull=True).update(
        resolved_at=F("updated_at")
    )


class Migration(migrations.Migration):
    dependencies = [
        ("tickets", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="ticket",
            name="resolved_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(set_existing_resolution_dates, migrations.RunPython.noop),
    ]
