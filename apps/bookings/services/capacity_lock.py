"""Lock shared capacity before modifying a schedule's reservations."""

from django.db import transaction

from apps.bookings.models import CapacityPool, TripSchedule


def lock_schedule_capacity(schedule_id):
    """Lock the pool first, then the schedule; caller must use an atomic transaction."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Capacity locks require an atomic transaction.")

    pool_id = TripSchedule.objects.values_list("capacity_pool_id", flat=True).get(pk=schedule_id)
    if pool_id is not None:
        CapacityPool.objects.select_for_update().get(pk=pool_id)
    schedule = TripSchedule.objects.select_for_update().get(pk=schedule_id)
    if schedule.capacity_pool_id != pool_id:
        raise RuntimeError("Schedule capacity pool changed; retry the transaction.")
    return schedule
