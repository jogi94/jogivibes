from django.db import models
from django.core.validators import FileExtensionValidator

from apps.core.models import TrackedModel
from apps.trips.models.trip import Trip
from apps.trips.storage import PrivateItineraryStorage


class Itinerary(TrackedModel):
    trip = models.OneToOneField(Trip, on_delete=models.CASCADE, related_name="itinerary")
    description = models.TextField(blank=True)
    itinerary_pdf = models.FileField(
        blank=True,
        max_length=255,
        upload_to="trip_itineraries/",
        storage=PrivateItineraryStorage(),
        validators=[FileExtensionValidator(["pdf"])],
    )

    draft_days = models.JSONField(default=list, blank=True)
    published_days = models.JSONField(default=list, blank=True)

    def __str__(self):
        return f"{self.trip.name} - Itinerary"
