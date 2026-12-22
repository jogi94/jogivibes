from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.bookings.models import TripSchedule
from apps.trips.models import Destination, Package, Pricing, SchedulePackage, Trip
from apps.users.models import CustomUser


class PriceDisplayAndReplacementTests(TestCase):
    def setUp(self):
        place = Destination.objects.create(name="Kasol", slug="kasol", country="India")
        self.trip = Trip.objects.create(name="Kasol Tosh", slug="kasol-tosh", destination=place, duration_days=3, status="published")
        day = timezone.localdate() + timedelta(days=3)
        schedule = TripSchedule.objects.create(trip=self.trip, joining_point="Delhi", start_date=day, end_date=day + timedelta(days=3), status="published")
        package = Package.objects.create(trip=self.trip, name="Standard", slug="standard")
        sp = SchedulePackage.objects.create(trip_schedule=schedule, package=package)
        self.price = Pricing.objects.create(schedule_package=sp, amount=Decimal("12999"), currency="INR", effective_from=timezone.now()-timedelta(days=1))

    def test_detail_displays_current_standard_price(self):
        response = self.client.get(self.trip.get_absolute_url())
        self.assertContains(response, "₹12999")
        self.price.is_active = False
        self.price.save()
        self.assertNotContains(self.client.get(self.trip.get_absolute_url()), "₹12999")

    def test_admin_replacement_preserves_old_record(self):
        admin = CustomUser.objects.create_user("9876500000", username="admin", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.post(reverse("admin:trips_pricing_replace_price", args=[self.price.pk]), {"amount": "13999"})
        self.assertEqual(response.status_code, 302)
        self.price.refresh_from_db()
        self.assertFalse(self.price.is_active)
        self.assertEqual(self.price.amount, Decimal("12999"))
        self.assertTrue(Pricing.objects.filter(schedule_package=self.price.schedule_package, amount=13999, is_active=True).exists())
        self.assertContains(self.client.get(self.trip.get_absolute_url()), "₹13999")

    def test_non_annapurna_offer_and_booking_use_saved_price_after_replacement(self):
        from apps.leads.models import Contact, Lead
        from apps.bookings.services.manual_advance import confirm_manual_advance
        admin = CustomUser.objects.create_user("9876500001", username="admin2", is_staff=True, is_superuser=True)
        contact = Contact.objects.create(full_name="Traveller", phone_number="9876543212")
        schedule = self.price.schedule_package.trip_schedule
        schedule.capacity = 10
        schedule.save()
        lead = Lead.objects.create(contact=contact, trip=self.trip, preferred_schedule=schedule, group_size=1)
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("leads:lead_detail", args=[lead.pk])), "Set price")
        response = self.client.post(reverse("leads:lead_offer", args=[lead.pk]), {
            "schedule": schedule.pk, "package": self.price.schedule_package.package_id, "amount": "", "reason": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(lead.offers.get().amount, Decimal("12999"))
        self.client.post(reverse("admin:trips_pricing_replace_price", args=[self.price.pk]), {"amount": "13999"})
        booking = confirm_manual_advance(user=admin, lead_id=lead.pk, pricing=self.price, amount=Decimal("3899.70"), transaction_id="TEST123")
        self.assertEqual(booking.final_amount, Decimal("12999"))
