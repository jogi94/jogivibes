"""Read-only queries for the lead enquiry workflow."""

from django.utils import timezone

from apps.bookings.enums import TripScheduleStatus
from apps.bookings.models import TripSchedule
from apps.trips.enums import TripStatus


def enquiry_departure_queryset():
    """Return upcoming selectable schedules for published trips."""
    return TripSchedule.objects.filter(
        trip__status=TripStatus.PUBLISHED,
        status__in=[TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE],
        start_date__gte=timezone.localdate(),
    ).order_by("start_date", "pk")


def get_enquiry_departure_schedules():
    """Return schedule data formatted for the enquiry dropdowns."""
    schedules = enquiry_departure_queryset().values("id", "trip_id", "start_date")
    return [
        {
            "id": schedule["id"],
            "trip_id": schedule["trip_id"],
            "date": schedule["start_date"].isoformat(),
            "label": schedule["start_date"].strftime("%d %B %Y"),
            "month_label": schedule["start_date"].strftime("%B %Y"),
        }
        for schedule in schedules
    ]
