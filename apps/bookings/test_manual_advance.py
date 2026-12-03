from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.bookings.enums import PaymentStatus, TripScheduleStatus
from apps.bookings.models import Booking, CapacityPool, Payment, TripSchedule
from apps.bookings.services.availability import get_schedule_availability
from apps.bookings.services.create_booking import CapacityError
from apps.bookings.services.manual_advance import confirm_manual_advance
from apps.leads.forms import ManualAdvanceForm
from apps.leads.models import Contact, Lead
from apps.trips.models import Destination, Package, Pricing, SchedulePackage, Trip
from apps.users.models import CustomUser


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                             "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class ManualAdvanceTests(TestCase):
    def setUp(self):
        self.staff = CustomUser.objects.create_user("9876500000", username="staff", is_staff=True, is_superuser=True)
        dest = Destination.objects.create(name="Nepal", slug="nepal", country="Nepal")
        self.trip = Trip.objects.create(name="Annapurna Base Camp", slug="abc", destination=dest, duration_days=6)
        pool = CapacityPool.objects.create(trip=self.trip, name="Group", capacity=10)
        day = timezone.localdate() + timedelta(days=30)
        self.schedule = TripSchedule.objects.create(trip=self.trip, capacity_pool=pool, joining_point="Pokhara", start_date=day, end_date=day + timedelta(days=6), status=TripScheduleStatus.PUBLISHED)
        self.other = TripSchedule.objects.create(trip=self.trip, capacity_pool=pool, joining_point="Delhi", start_date=day, end_date=day + timedelta(days=6), status=TripScheduleStatus.PUBLISHED)
        package = Package.objects.create(trip=self.trip, name="Trek", slug="trek")
        package_for_schedule = SchedulePackage.objects.create(trip_schedule=self.schedule, package=package)
        self.pricing = Pricing.objects.create(schedule_package=package_for_schedule, amount=Decimal("22000"), currency="INR", effective_from=timezone.now()-timedelta(days=1))
        self.lead = self.new_lead("9876543210", self.schedule, 7)

    def new_lead(self, phone, schedule, quantity):
        contact = Contact.objects.create(full_name="Traveller", phone_number=phone, email="traveller@example.com")
        return Lead.objects.create(contact=contact, trip=self.trip, preferred_schedule=schedule, group_size=quantity)

    def confirm(self, lead, amount, tx):
        return confirm_manual_advance(user=self.staff, lead_id=lead.pk, pricing=self.pricing, amount=amount, transaction_id=tx)

    def test_payment_and_shared_capacity(self):
        booking = self.confirm(self.lead, "46200", "UPI-001")
        self.assertEqual(booking.payments.get().status, PaymentStatus.PAID)
        self.assertEqual(get_schedule_availability(self.other.pk).available_quantity, 3)
        self.assertEqual(booking.originating_lead, self.lead)
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, "CONVERTED")
        self.assertEqual(self.lead.status_history.count(), 1)
        self.assertIn(self.pricing, list(ManualAdvanceForm(lead=self.lead).fields["pricing"].queryset))
        with self.assertRaises(ValidationError):
            self.confirm(self.lead, "46200", "UPI-002")
        self.assertEqual(Booking.objects.count(), 1)

    def test_insufficient_advance_does_not_create_booking(self):
        with self.assertRaises(ValidationError):
            self.confirm(self.lead, "46199", "UPI-003")
        self.assertFalse(Booking.objects.exists())

    def test_failed_capacity_check_does_not_record_payment(self):
        self.confirm(self.lead, "46200", "UPI-004")
        another = self.new_lead("9876543211", self.schedule, 4)
        with self.assertRaises(CapacityError):
            self.confirm(another, "26400", "UPI-005")
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(Payment.objects.count(), 1)

    def test_staff_can_confirm_from_lead_page(self):
        self.client.force_login(self.staff)
        url = reverse("leads:confirm_manual_advance", kwargs={"pk": self.lead.pk})
        response = self.client.post(url, {"pricing": self.pricing.pk, "amount": "46200", "transaction_id": "UI-001", "verified": "on"})
        self.assertContains(response, "Payment recorded and booking #")
        page = self.client.get(reverse("leads:lead_detail", kwargs={"pk": self.lead.pk}))
        self.assertContains(page, "Converted")
        history = self.client.get(reverse("leads:lead_transactions", kwargs={"pk": self.lead.pk}))
        self.assertContains(history, "UI-001")
        self.assertEqual(Booking.objects.count(), 1)

    def test_staff_cannot_confirm_without_verification_checkbox(self):
        self.client.force_login(self.staff)
        url = reverse("leads:confirm_manual_advance", kwargs={"pk": self.lead.pk})
        response = self.client.post(url, {"pricing": self.pricing.pk, "amount": "46200", "transaction_id": "UI-002"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Booking.objects.exists())

    def test_duplicate_transaction_rolls_back_second_booking(self):
        self.confirm(self.lead, "46200", "UPI-DUPLICATE")
        another = self.new_lead("9876543212", self.schedule, 1)
        with self.assertRaises(ValidationError):
            self.confirm(another, "6600", "UPI-DUPLICATE")
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(get_schedule_availability(self.other.pk).available_quantity, 3)
