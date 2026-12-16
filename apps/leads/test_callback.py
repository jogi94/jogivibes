from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from dynamic_preferences.registries import global_preferences_registry

from apps.bookings.services.manual_advance import quote_for_payment_request
from apps.leads.models import Contact, Lead
from apps.trips.enums import TripStatus
from apps.trips.models.destination import Destination
from apps.trips.models.trip import Trip, TripCategory


@override_settings(PUBLIC_ENQUIRY_ONLY=True)
class CallbackTests(TestCase):
    def setUp(self):
        cache.clear()
        self.prefs = global_preferences_registry.manager()
        self.prefs["website__homepage_callback"] = True
        self.addCleanup(self.prefs.__setitem__, "website__homepage_callback", True)
        self.url = reverse("home")
        self.trip = Trip.objects.create(
            name="Trail", slug="trail", status=TripStatus.PUBLISHED, duration_days=3,
            destination=Destination.objects.create(name="Valley", slug="valley", country="India"),
            category=TripCategory.objects.create(name="Trekking Adventures", slug="treks"),
        )
        self.data = dict(full_name="Test Visitor", phone_number="9876543210", kind="trek", trip=self.trip.pk)

    def test_switch(self):
        self.assertContains(self.client.get(self.url), 'id="callback"')
        self.prefs["website__homepage_callback"] = False
        self.assertNotContains(self.client.get(self.url), 'id="callback"')
        self.assertEqual(self.client.post(self.url, self.data).status_code, 403)
        self.assertFalse(Lead.objects.exists())

    def test_deduplicates_and_preserves_contact(self):
        contact = Contact.objects.create(full_name="Existing", email="test@example.org", phone_number="+919876543210")
        for _ in range(2):
            self.assertEqual(self.client.post(self.url, self.data).json(), {"ok": True})
        lead = Lead.objects.get()
        self.assertEqual(lead.source, "HOMEPAGE_POPUP")
        self.assertEqual(lead.trip, self.trip)
        self.assertEqual(lead.contact, contact)
        self.assertEqual(lead.contact.full_name, "Existing")
        self.assertFalse(lead.phone_verified)

    def test_recommendation(self):
        self.data.pop("trip")
        self.data["kind"] = "unsure"
        self.assertEqual(self.client.post(self.url, self.data).status_code, 200)
        lead = Lead.objects.get()
        self.assertIsNone(lead.trip)
        self.assertIn("recommendation", str(lead))
        self.assertIsNone(quote_for_payment_request(lead))

    def test_spiritual_yatras(self):
        self.trip.category.name = "Spiritual Yatras"
        self.trip.category.save()
        response = self.client.get(self.url)
        self.assertEqual(response.context["callback_options"][0]["kind"], "yatra")
        self.assertEqual(self.client.post(self.url, self.data | {"kind": "yatra"}).status_code, 200)

    def test_invalid_requests(self):
        for change in [dict(phone_number="123"), dict(kind="trip"), dict(trip="")]:
            self.assertEqual(self.client.post(self.url, self.data | change).status_code, 400)
        for change in [dict(is_event=True), dict(is_event=False, status=TripStatus.DRAFT)]:
            Trip.objects.filter(pk=self.trip.pk).update(**change)
            self.assertEqual(self.client.post(self.url, self.data).status_code, 400)
        self.assertFalse(Lead.objects.exists())
