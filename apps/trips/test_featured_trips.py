from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.trips.forms import TripForm
from apps.trips.models import Destination, Trip


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class FeaturedTripsTests(TestCase):
    def setUp(self):
        self.destination = Destination.objects.create(name="Nepal", slug="nepal", country="Nepal")

    def test_all_featured_published_trips_show_without_six_trip_limit(self):
        for number in range(8):
            Trip.objects.create(name=f"Trip {number}", slug=f"trip-{number}", destination=self.destination,
                                duration_days=2, status="published")
        Trip.objects.create(name="Hidden", slug="hidden", destination=self.destination,
                            duration_days=2, status="published", is_featured=False)
        Trip.objects.create(name="Draft", slug="draft", destination=self.destination,
                            duration_days=2, status="draft")
        Trip.objects.create(name="Event", slug="event", destination=self.destination,
                            duration_days=2, status="published", is_event=True)
        response = self.client.get(reverse("home"))
        self.assertEqual(len(response.context["featured_trips"]), 8)
        self.assertEqual({trip.name for trip in response.context["featured_trips"]},
                         {f"Trip {number}" for number in range(8)})

    def test_featured_option_can_be_disabled_and_reenabled(self):
        trip = Trip.objects.create(name="Trek", slug="trek", destination=self.destination,
                                   duration_days=2, status="published")
        data = {"name": trip.name, "slug": trip.slug, "status": trip.status,
                "destination": self.destination.pk, "duration_days": 2}
        form = TripForm(data, instance=trip)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        trip.refresh_from_db()
        self.assertFalse(trip.is_featured)
        form = TripForm({**data, "is_featured": "on"}, instance=trip)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        trip.refresh_from_db()
        self.assertTrue(trip.is_featured)
        user = get_user_model().objects.create_superuser("+919876543218")
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse("trips:trip_update", args=[trip.slug])),
                            "Show in Featured adventures")
