from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.trips.enums import TripStatus
from apps.trips.models import Destination, Trip
from apps.users.models import CustomUser


@override_settings(PUBLIC_ENQUIRY_ONLY=True)
class StaffUrlPermissionsTests(TestCase):
    def test_anonymous_staff_urls_redirect_to_login(self):
        for name, kwargs in (
            ("dashboard", {}),
            ("leads:lead_list", {}),
            ("leads:lead_detail", {"pk": 1}),
            ("leads:enquiry_email_waiting", {"pk": 1}),
            ("trips:trip_create", {}),
            ("trips:trip_update", {"slug": "test"}),
            ("trips:trip_delete", {"slug": "test"}),
        ):
            with self.subTest(name=name):
                url = reverse(name, kwargs=kwargs)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(reverse("login") + "?next="))

    def test_email_confirmation_remains_accessible_without_login(self):
        response = self.client.get(reverse("leads:confirm_email", kwargs={"token": "invalid"}))
        self.assertEqual(response.status_code, 200)

    def test_logged_in_user_without_delete_permission_cannot_delete_trip(self):
        user = CustomUser.objects.create_user("9876500000", username="staff", is_staff=True)
        destination = Destination.objects.create(name="Himachal", slug="himachal", country="India")
        trip = Trip.objects.create(name="Trek", slug="trek", status=TripStatus.PUBLISHED, destination=destination, duration_days=3)
        self.client.force_login(user)
        response = self.client.post(reverse("trips:trip_delete", kwargs={"slug": trip.slug}))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Trip.objects.filter(pk=trip.pk).exists())
