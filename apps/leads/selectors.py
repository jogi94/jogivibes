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


def enquiry_schedules_for_trip(trip_id):
    """Return selectable schedules for a submitted trip ID."""
    schedules = enquiry_departure_queryset().select_related("trip")
    if not str(trip_id or "").isdigit():
        return schedules.none()
    return schedules.filter(trip_id=trip_id)


def enquiry_joining_points(schedules):
    """Return the distinct non-empty joining points for these schedules."""
    return schedules.exclude(joining_point="").order_by().values_list(
        "joining_point", flat=True
    ).distinct().order_by("joining_point")


def get_enquiry_departure_schedules():
    """Return schedule data formatted for the enquiry dropdowns."""
    schedules = enquiry_departure_queryset().values("id", "trip_id", "joining_point", "start_date")
    return [
        {
            "id": schedule["id"],
            "trip_id": schedule["trip_id"],
            "joining_point": schedule["joining_point"],
            "date": schedule["start_date"].isoformat(),
            "label": schedule["start_date"].strftime("%d %B %Y"),
            "month_label": schedule["start_date"].strftime("%B %Y"),
        }
        for schedule in schedules
    ]
