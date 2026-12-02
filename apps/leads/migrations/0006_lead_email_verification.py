from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("leads", "0005_leadphoneotp_lead"),
    ]

    operations = [
        migrations.AddField(
            model_name="lead",
            name="email_verified",
            field=models.BooleanField(db_index=True, default=False, editable=False),
        ),
        migrations.AddField(
            model_name="lead",
            name="verified_email",
            field=models.EmailField(blank=True, editable=False, max_length=254),
        ),
        migrations.AddField(
            model_name="lead",
            name="email_verification_token",
            field=models.CharField(blank=True, editable=False, max_length=64),
        ),
    ]
