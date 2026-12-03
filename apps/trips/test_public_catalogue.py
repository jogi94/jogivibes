from django.test import TestCase, override_settings
from django.urls import reverse

from apps.leads.models import Lead
from apps.trips.models import Destination, Trip
from apps.trips.models.trip import TripCategory


@override_settings(PUBLIC_ENQUIRY_ONLY=True, PUBLIC_SITE_URL="https://example.test",
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                             "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class PublicCatalogueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        place = Destination.objects.create(name="Haridwar", slug="haridwar", country="India")
        cls.category = TripCategory.objects.create(name="Weekend Trips", slug="weekends")
        cls.trip = Trip.objects.create(name="River weekend", destination=place, category=cls.category,
                                      duration_days=2, slug="river-weekend", seasons=["winter"], status="published")

    def test_combined_filters_and_blog_search(self):
        for season, expected in [("winter", [self.trip]), ("summer", [])]:
            response = self.client.get(reverse("seasonal"), {"season": season, "category": "weekends"})
            self.assertEqual(list(response.context["trips"]), expected)
        response = self.client.get(reverse("search"), {"type": "posts", "q": "Gorakhpur"})
        self.assertContains(response, reverse("journal_post", args=["joining-annapurna"]))
        self.assertFalse(response.context["trips"].exists())

    def test_inline_unscheduled_enquiry_is_bound_to_detail_trip(self):
        url = self.trip.get_absolute_url()
        response = self.client.post(url, {"trip": "99999"})
        self.assertContains(response, "This field is required")
        self.assertFalse(Lead.objects.exists())
        response = self.client.post(url, {"trip": "99999", "phone_number": "9876543210", "email": "visitor@example.org",
                                          "full_name": "Visitor", "group_size": 2, "consent": "on"},
                                    REMOTE_ADDR="192.0.2.130")
        self.assertRedirects(response, reverse("leads:website_enquiry_success"))
        self.assertEqual(Lead.objects.get().trip, self.trip)
        self.assertIsNone(Lead.objects.get().preferred_schedule)
