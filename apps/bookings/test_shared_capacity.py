from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier

from django.db import close_old_connections
from django.test import TransactionTestCase

from apps.bookings.models import CapacityPool, TripSchedule
from apps.bookings.services.availability import get_schedule_availability
from apps.bookings.services.create_booking import CapacityError
from apps.bookings.services.create_hold import create_hold
from apps.bookings.services.release_hold import release_hold
from apps.trips.models.destination import Destination
from apps.trips.models.trip import Trip
from apps.users.models import CustomUser


class SharedCapacityTests(TransactionTestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(phone_number="+919999999999")
        destination = Destination.objects.create(name="Manali", slug="test-manali", country="India")
        trip = Trip.objects.create(name="Manali", slug="test-manali", destination=destination, duration_days=3)
        self.pool = CapacityPool.objects.create(trip=trip, name="December batch", capacity=20)
        self.first = TripSchedule.objects.create(
            trip=trip, joining_point="Faridabad", capacity_pool=self.pool,
            start_date=date(2027, 12, 24), end_date=date(2027, 12, 28), capacity=20,
        )
        self.second = TripSchedule.objects.create(
            trip=trip, joining_point="Gurgaon", capacity_pool=self.pool,
            start_date=date(2027, 12, 24), end_date=date(2027, 12, 28), capacity=20,
        )

    def test_holds_share_capacity_and_release_restores_it(self):
        hold = create_hold(schedule_id=self.first.pk, quantity=12, created_by=self.user)
        self.assertEqual(get_schedule_availability(self.second.pk).available_quantity, 8)
        with self.assertRaises(CapacityError):
            create_hold(schedule_id=self.second.pk, quantity=9, created_by=self.user)
        release_hold(hold_id=hold.pk)
        self.assertEqual(get_schedule_availability(self.second.pk).available_quantity, 20)

    def test_independent_schedule_keeps_own_capacity(self):
        independent = TripSchedule.objects.create(
            trip=self.first.trip, capacity=5,
            start_date=date(2027, 12, 25), end_date=date(2027, 12, 28),
        )
        create_hold(schedule_id=self.first.pk, quantity=20, created_by=self.user)
        self.assertEqual(get_schedule_availability(independent.pk).available_quantity, 5)

    def test_simultaneous_holds_cannot_exceed_shared_capacity(self):
        barrier = Barrier(2, timeout=10)

        def reserve(schedule_id):
            close_old_connections()
            try:
                barrier.wait()
                create_hold(schedule_id=schedule_id, quantity=12, created_by=self.user)
                return "reserved"
            except CapacityError:
                return "rejected"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(reserve, (self.first.pk, self.second.pk)))
        self.assertCountEqual(results, ["reserved", "rejected"])
        self.assertEqual(get_schedule_availability(self.first.pk).available_quantity, 8)
