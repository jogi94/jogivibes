from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.bookings.models import TripSchedule
from apps.leads.email_verification import email_fingerprint
from apps.leads.models import Contact, Lead
from apps.trips.itineraries import itinerary_days
from apps.trips.models import Destination, Itinerary, Trip


@override_settings(PUBLIC_ENQUIRY_ONLY=True, STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class ItineraryWorkflowTests(TestCase):
    def setUp(self):
        destination = Destination.objects.create(name="Nepal", slug="nepal", country="Nepal")
        self.trip = Trip.objects.create(name="Base Camp", slug="base-camp", destination=destination,
                                        duration_days=4, status="published")
        self.anchor = timezone.localdate() + timedelta(days=30)
        self.days = [{"offset": n, "title": "Travel from {city}", "description": "Meet on {date}."}
                     for n in (-2, -1, 0, 1)]
        self.route = Itinerary.objects.create(trip=self.trip, published_days=self.days, draft_days=self.days)

    def schedule(self, city, offset):
        return TripSchedule.objects.create(trip=self.trip, joining_point=city, status="published",
                                           start_date=self.anchor + timedelta(days=offset),
                                           trek_start_date=self.anchor, end_date=self.anchor + timedelta(days=1))

    def test_three_pickups_join_same_trek(self):
        for city, offset in (("Delhi", -2), ("Gorakhpur", -1), ("Pokhara", 0)):
            schedule = self.schedule(city, offset)
            days = itinerary_days(self.days, schedule)
            self.assertEqual(days[0]["date"], schedule.start_date)
            self.assertEqual(days[-2]["date"], self.anchor)
            self.assertIn(city, days[0]["title"])

    def test_public_download_requires_matching_verified_enquiry(self):
        schedule = self.schedule("Delhi", -2)
        url = reverse("trips:itinerary_download", args=[self.trip.slug])
        contact = Contact.objects.create(full_name="Traveller", phone_number="+919999999999", email="guest@example.com")
        lead = Lead.objects.create(contact=contact, trip=self.trip, source="WEBSITE")
        session = self.client.session
        session["website_enquiry_lead_id"] = lead.pk
        session["website_enquiry_email_fingerprint"] = email_fingerprint(contact.email)
        session.save()
        self.assertEqual(self.client.get(url, {"schedule": schedule.pk}).status_code, 403)
        Lead.objects.filter(pk=lead.pk).update(email_verified=True, verified_email=contact.email)
        self.assertContains(self.client.get(url), "Delhi")
        pdf = self.client.get(url, {"schedule": schedule.pk})
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(b"".join(pdf.streaming_content).startswith(b"%PDF"))
        schedule.status = "draft"
        schedule.save()
        self.assertEqual(self.client.get(url, {"schedule": schedule.pk}).status_code, 404)

    @override_settings(PUBLIC_SITE_URL="https://example.test",
                       EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_verified_link_opens_download_in_both_browsers(self):
        cache.clear()
        schedule = self.schedule("Gorakhpur", -1)
        page = self.trip.get_absolute_url()
        self.assertContains(self.client.get(page), 'data-booking-intent="itinerary"')
        response = self.client.post(page, {
            "full_name": "Visitor", "phone_number": "9876543210", "email": "visitor@example.test",
            "group_size": 1, "joining_point": "Gorakhpur", "preferred_schedule": schedule.pk,
            "preferred_departure_month": schedule.start_date.strftime("%Y-%m"), "consent": "on",
        })
        self.assertRedirects(response, reverse("leads:website_enquiry_success"))
        confirm_url = mail.outbox[0].body.split("https://example.test", 1)[1].split()[0]
        other_browser = Client()
        self.assertContains(other_browser.post(confirm_url), "Download itinerary")
        download = reverse("trips:itinerary_download", args=[self.trip.slug])
        for browser in (self.client, other_browser):
            self.assertContains(browser.get(page), download)
            self.assertEqual(browser.get(download, {"schedule": schedule.pk})["Content-Type"], "application/pdf")

    def test_editor_draft_and_publish_are_separate(self):
        user = get_user_model().objects.create_superuser("+919876543210")
        self.client.force_login(user)
        url = reverse("trips:itinerary_edit", args=[self.trip.slug])
        self.assertContains(self.client.get(url), "Add day")
        data = {"form-TOTAL_FORMS": 1, "form-INITIAL_FORMS": 1, "form-0-title": "Summit",
                "form-0-description": "Walk together.", "form-0-offset": 0, "action": "save"}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.route.refresh_from_db()
        self.assertEqual(self.route.published_days, self.days)
        self.assertEqual(self.client.post(url, {**data, "action": "publish"}).status_code, 302)
        self.route.refresh_from_db()
        self.assertEqual(self.route.published_days[0]["title"], "Summit")


class DepartureDeleteTests(TestCase):
    def setUp(self):
        destination = Destination.objects.create(name="Nepal", slug="nepal", country="Nepal")
        self.trip = Trip.objects.create(name="Base Camp", slug="base-camp", destination=destination, duration_days=4)
        self.anchor = timezone.localdate() + timedelta(days=30)
        self.user = get_user_model().objects.create_superuser("+919876543219")
        self.client.force_login(self.user)
        self.departure = TripSchedule.objects.create(trip=self.trip, joining_point="Delhi", start_date=self.anchor, end_date=self.anchor + timedelta(days=4))
        self.url = reverse("trips:departure_delete", args=[self.trip.slug, self.departure.pk])

    def test_confirmation_and_unpoly_delete(self):
        self.assertContains(self.client.get(self.url), "Delete departure?")
        self.assertTrue(TripSchedule.objects.filter(pk=self.departure.pk).exists())
        response = self.client.post(self.url, HTTP_X_UP_TARGET=".departure-delete-dialog")
        self.assertEqual(response["X-Up-Accept-Layer"], "null")
        self.assertFalse(TripSchedule.objects.filter(pk=self.departure.pk).exists())

    def test_enquiry_prevents_deletion(self):
        contact = Contact.objects.create(full_name="Visitor", phone_number="+919999999991")
        lead = Lead.objects.create(contact=contact, trip=self.trip, preferred_schedule=self.departure)
        response = self.client.post(self.url)
        self.assertContains(response, "linked to enquiries")
        lead.refresh_from_db()
        self.assertEqual(lead.preferred_schedule_id, self.departure.pk)

    def test_linked_hold_prevents_deletion(self):
        from apps.bookings.models import BookingHold
        BookingHold.objects.create(trip_schedule=self.departure, quantity=1,
                                   expires_at=timezone.now(), created_by=self.user)
        response = self.client.post(self.url)
        self.assertContains(response, "linked bookings or other records")
        self.assertTrue(TripSchedule.objects.filter(pk=self.departure.pk).exists())

    def test_permissions_and_wrong_trip(self):
        self.user.is_superuser = False
        self.user.save()
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.user.is_superuser = True
        self.user.save()
        other = Trip.objects.create(name="Other", slug="other", destination=self.trip.destination, duration_days=1)
        self.assertEqual(self.client.post(reverse("trips:departure_delete", args=[other.slug, self.departure.pk])).status_code, 404)
