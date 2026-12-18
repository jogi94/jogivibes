from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("bookings", "0009_tripschedule_trek_start_date")]

    operations = [
        migrations.CreateModel(
            name="PaymentProof",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("modified", models.DateTimeField(auto_now=True)),
                ("image", models.BinaryField(editable=False)),
                ("payment", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,
                                                related_name="proof", to="bookings.payment")),
            ],
        ),
    ]
