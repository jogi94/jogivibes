import apps.trips.storage
import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("trips", "0007_itinerary_draft_days_itinerary_published_days"),
    ]

    operations = [
        migrations.AddField(
            model_name="itinerary",
            name="itinerary_pdf",
            field=models.FileField(
                blank=True,
                max_length=255,
                storage=apps.trips.storage.PrivateItineraryStorage(),
                upload_to="trip_itineraries/",
                validators=[django.core.validators.FileExtensionValidator(["pdf"])],
            ),
        ),
    ]
