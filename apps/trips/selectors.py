from django.db.models import Exists, OuterRef, Prefetch, Q
from django.utils import timezone
from dynamic_preferences.registries import global_preferences_registry

from apps.bookings.enums import TripScheduleStatus
from apps.bookings.models import TripSchedule

from apps.trips.models.trip import Trip, TripCategory
from apps.trips.models import TripImage
from apps.trips.enums import TripStatus


def get_homepage_carousel_trips():
    return Trip.objects.filter(status=TripStatus.PUBLISHED, images__is_cover=True).distinct().prefetch_related(
            Prefetch("images",
                queryset=(TripImage.objects.exclude(image="").order_by("-is_cover","sort_order","id",)),
                     to_attr="carousel_images",))


def get_homepage_carousel_slides():
    carousel_slides = []
    for trip in get_homepage_carousel_trips():
        trip_image = next(iter(trip.carousel_images), None)
        if trip_image is None:
            continue
        trip.carousel_image_url = trip_image.image.url
        trip.carousel_image_alt = (trip_image.caption or trip.name)
        carousel_slides.append(trip)
    return carousel_slides


def get_trip_categories():
    return TripCategory.objects.filter(trips__status=TripStatus.PUBLISHED, trips__is_event=False).exclude(slug="events").distinct().order_by("name")


def get_upcoming_events():
    public_schedules = TripSchedule.objects.filter(
        trip_id=OuterRef("pk"),
        status__in=[TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE],
    )
    return Trip.objects.filter(
        status=TripStatus.PUBLISHED, is_event=True,
    ).annotate(
        has_public_schedule=Exists(public_schedules),
        has_upcoming_schedule=Exists(public_schedules.filter(end_date__gte=timezone.localdate())),
    ).filter(
        Q(has_public_schedule=False) | Q(has_upcoming_schedule=True),
    )


def show_events(request):
    if not hasattr(request, "_show_events"):
        preferences = global_preferences_registry.manager()
        request._show_events = (
            preferences["website__hide_empty_events"] and get_upcoming_events().exists()
        )
    return request._show_events
