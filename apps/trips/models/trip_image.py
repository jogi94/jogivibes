from pathlib import PurePosixPath

from django.db import models

from apps.core.models import TrackedModel
from apps.trips.image_optimization import make_webp_copy
from apps.trips.models.trip import Trip


class TripImage(TrackedModel):
    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="trips/%Y/%m/")
    web_image = models.ImageField(upload_to="trips/web/%Y/%m/", blank=True, editable=False)
    caption = models.CharField(max_length=255, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_cover = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["trip", "sort_order"], name="trip_image_order_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["trip"], condition=models.Q(is_cover=True),
                name="unique_trip_cover_image",
            ),
        ]

    @property
    def display_url(self):
        return (self.web_image or self.image).url

    def generate_web_image(self):
        if not self.image:
            return False
        filename = PurePosixPath(self.image.name)
        if filename.suffix.lower() not in (".jpg", ".jpeg"):
            return False

        if self.image._committed:
            with self.image.storage.open(self.image.name, "rb") as source:
                optimized = make_webp_copy(source, self.image.size)
        else:
            source = self.image.file
            try:
                source.seek(0)
                optimized = make_webp_copy(source, self.image.size)
            finally:
                source.seek(0)

        if optimized is None:
            return False
        optimized.name = filename.with_suffix(".webp").name
        self.web_image = optimized
        return True

    def save(self, *args, update_fields=None, **kwargs):
        if self.image and not self.image._committed and (
            update_fields is None or "image" in update_fields
        ):
            self.web_image = ""
            self.generate_web_image()
            if update_fields is not None:
                update_fields = {*update_fields, "web_image"}
        super().save(*args, update_fields=update_fields, **kwargs)

    def __str__(self):
        return f"{self.trip.name} - Image {self.sort_order}"
