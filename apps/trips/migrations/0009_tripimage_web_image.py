from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("trips", "0008_itinerary_itinerary_pdf")]

    operations = [
        migrations.AddField(
            model_name="tripimage",
            name="web_image",
            field=models.ImageField(
                blank=True, editable=False, upload_to="trips/web/%Y/%m/"
            ),
        ),
    ]
