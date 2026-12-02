from dataclasses import dataclass

from django.db.models import Sum, Value
from django.db.models.functions import Coalesce

from apps.bookings.enums import BookingHoldStatus, BookingStatus, WaitlistOfferStatus
from apps.bookings.models import Booking, BookingHold, TripSchedule, WaitlistOffer


@dataclass(frozen=True)
class ScheduleAvailability:
    capacity: int
    confirmed_quantity: int
    held_quantity: int
    pending_offer_quantity: int
    available_quantity: int


def get_schedule_availability(schedule_id: int) -> ScheduleAvailability:
    schedule = TripSchedule.objects.select_related("capacity_pool").get(pk=schedule_id)
    if schedule.capacity_pool_id:
        schedule_ids = TripSchedule.objects.filter(capacity_pool_id=schedule.capacity_pool_id).values("pk")
        capacity = schedule.capacity_pool.capacity
    else:
        schedule_ids = [schedule_id]
        capacity = schedule.capacity

    confirmed = Booking.objects.filter(
        trip_schedule_id__in=schedule_ids,
        status=BookingStatus.CONFIRMED,
    ).aggregate(total=Coalesce(Sum("capacity_quantity"), Value(0)))["total"]

    held = BookingHold.objects.filter(
        trip_schedule_id__in=schedule_ids,
        status=BookingHoldStatus.ACTIVE,
    ).aggregate(total=Coalesce(Sum("quantity"), Value(0)))["total"]

    pending_offers = WaitlistOffer.objects.filter(
        waitlist_entry__trip_schedule_id__in=schedule_ids,
        status=WaitlistOfferStatus.PENDING,
    ).aggregate(total=Coalesce(Sum("offered_quantity"), Value(0)))["total"]

    consumed = confirmed + held + pending_offers
    return ScheduleAvailability(
        capacity=capacity,
        confirmed_quantity=confirmed,
        held_quantity=held,
        pending_offer_quantity=pending_offers,
        available_quantity=max(capacity - consumed, 0),
    )
