from django.db import migrations


def seed_events(apps, schema_editor):
    category = apps.get_model("trips", "TripCategory")
    category.objects.using(schema_editor.connection.alias).get_or_create(
        slug="events",
        defaults={
            "name": "Events",
            "description": "Discover upcoming events and shared experiences.",
        },
    )


class Migration(migrations.Migration):
    dependencies = [("trips", "0011_trip_is_featured")]
    operations = [migrations.RunPython(seed_events, migrations.RunPython.noop)]
