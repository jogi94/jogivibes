from django.core.management.base import BaseCommand
from django.db import transaction

from apps.trips.models import TripImage


class Command(BaseCommand):
    help = "Generate smaller WebP copies of existing trip JPEGs."

    def add_arguments(self, parser):
        parser.add_argument("--trip", help="Only process the trip with this slug.")

    def handle(self, *args, **options):
        images = TripImage.objects.filter(web_image="").exclude(image="")
        if options["trip"]:
            images = images.filter(trip__slug=options["trip"])

        created = skipped = missing = 0
        for pk in images.order_by("pk").values_list("pk", flat=True).iterator():
            with transaction.atomic():
                photo = images.select_for_update().filter(pk=pk).first()
                if photo is None:
                    continue
                try:
                    if photo.generate_web_image():
                        photo.save(update_fields={"web_image"})
                        created += 1
                    else:
                        skipped += 1
                except FileNotFoundError:
                    self.stderr.write(f"Original unavailable for trip image {pk}.")
                    missing += 1

        self.stdout.write(
            f"Created {created} WebP copies, skipped {skipped}, "
            f"and found {missing} missing originals."
        )
