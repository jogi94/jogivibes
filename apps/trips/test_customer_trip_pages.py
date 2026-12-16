from django.test import TestCase, override_settings
from django.urls import reverse

from apps.trips.enums import TripStatus
from apps.trips.models import Destination, Trip, TripImage


@override_settings(PUBLIC_ENQUIRY_ONLY=True,
    STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
              "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class CustomerTripPageTests(TestCase):
    def setUp(self):
        destination = Destination.objects.create(name="Nepal", slug="nepal", country="Nepal")
        self.trip = Trip.objects.create(name="Annapurna Base Camp", slug="abc", destination=destination,
                                        status=TripStatus.PUBLISHED, duration_days=6)

    def test_blank_images_do_not_break_public_pages(self):
        TripImage.objects.create(trip=self.trip, image="", is_cover=True)
        for url in (reverse("home"), reverse("trips:list"), reverse("trips:trip_detail", args=[self.trip.slug])):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        enquiry_url = reverse("leads:website_enquiry")
        self.assertContains(
            self.client.get(self.trip.get_absolute_url()),
            f'href="{enquiry_url}?trip={self.trip.pk}">Enquire</a>',
        )

    def test_unpublished_trip_is_not_public(self):
        self.trip.status = TripStatus.DRAFT
        self.trip.save()
        self.assertEqual(self.client.get(reverse("trips:trip_detail", args=[self.trip.slug])).status_code, 404)
