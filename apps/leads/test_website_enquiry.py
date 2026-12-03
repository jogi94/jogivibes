from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.core import signing
from django.utils import timezone

from apps.bookings.enums import TripScheduleStatus
from apps.bookings.models import BookingHold, CapacityPool, TripSchedule
from apps.leads.models import Lead
from apps.trips.enums import TripStatus
from apps.trips.models import Destination, Package, Pricing, SchedulePackage, Trip
from apps.users.models import CustomUser


@override_settings(PUBLIC_SITE_URL="https://example.com", PUBLIC_ENQUIRY_ONLY=True,
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                             "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class WebsiteEnquiryTests(TestCase):
    def setUp(self):
        cache.clear()
        destination = Destination.objects.create(name="Nepal", slug="nepal", country="Nepal")
        self.trip = Trip.objects.create(name="Annapurna Base Camp", slug="annapurna", status=TripStatus.PUBLISHED, destination=destination, duration_days=6)
        day = timezone.localdate() + timedelta(days=30)
        self.schedule = TripSchedule.objects.create(trip=self.trip, joining_point="Pokhara", start_date=day, end_date=day + timedelta(days=6), status=TripScheduleStatus.PUBLISHED)
        self.data = {"full_name": "Traveller", "phone_number": "9876543210", "email": "traveller@example.com", "trip": str(self.trip.pk), "group_size": "1", "joining_point": "Pokhara", "preferred_departure_month": day.strftime("%Y-%m"), "preferred_schedule": str(self.schedule.pk), "consent": "on"}

    def test_anonymous_enquiry_enters_staff_inbox_and_sends_verification(self):
        response = self.client.post(reverse("leads:website_enquiry"), self.data)
        self.assertRedirects(response, reverse("leads:website_enquiry_success"))
        lead = Lead.objects.get()
        self.assertFalse(lead.email_verified)
        self.assertEqual(mail.outbox[0].to, ["traveller@example.com"])
        staff = CustomUser.objects.create_user("9876500000", is_staff=True, username="staff")
        self.client.force_login(staff)
        self.assertContains(self.client.get(reverse("leads:lead_list")), "Traveller")

    def test_consent_is_required(self):
        self.data.pop("consent")
        self.assertEqual(self.client.post(reverse("leads:website_enquiry"), self.data).status_code, 200)
        self.assertFalse(Lead.objects.exists())

    def test_payment_request_is_signed_and_shows_no_personal_details(self):
        self.client.post(reverse("leads:website_enquiry"), self.data)
        lead = Lead.objects.get()
        token = signing.dumps({"lead": lead.pk, "schedule": self.schedule.pk, "group": 1}, salt="leads.manual-payment", compress=True)
        url = reverse("leads:payment_request", kwargs={"token": token})
        self.assertEqual(self.client.get(url).status_code, 404)
        pool = CapacityPool.objects.create(trip=self.trip, name="Shared departure", capacity=10)
        self.schedule.capacity_pool = pool
        self.schedule.save(update_fields=["capacity_pool"])
        package = Package.objects.create(trip=self.trip, name="Standard", slug="standard")
        option = SchedulePackage.objects.create(trip_schedule=self.schedule, package=package)
        price = Pricing.objects.create(
            schedule_package=option, amount=22000, currency="INR", effective_from=timezone.now(),
        )
        response = self.client.get(url)
        self.assertContains(response, "6600.00")
        self.assertNotContains(response, "traveller@example.com")
        self.assertContains(response, "QR is not available")
        self.assertEqual(self.client.get(reverse("leads:payment_request", kwargs={"token": token + "x"})).status_code, 404)
        lead.group_size = 2
        lead.save()
        self.assertEqual(self.client.get(url).status_code, 404)
        lead.group_size = 1
        lead.save()
        price.is_active = False
        price.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(url).status_code, 404)
        price.is_active = True
        price.save(update_fields=["is_active"])
        other_schedule = TripSchedule.objects.create(
            trip=self.trip, capacity_pool=pool, joining_point="Delhi",
            start_date=self.schedule.start_date - timedelta(days=2),
            end_date=self.schedule.end_date, status=TripScheduleStatus.PUBLISHED,
        )
        staff = CustomUser.objects.create_user("9876500000", is_staff=True, username="staff")
        BookingHold.objects.create(
            trip_schedule=other_schedule, quantity=10, created_by=staff,
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.assertEqual(self.client.get(url).status_code, 404)
