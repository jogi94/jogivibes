from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.bookings.enums import TripScheduleStatus
from apps.bookings.models import TripSchedule
from apps.leads.models import EnquiryLink, Lead
from apps.trips.enums import TripStatus
from apps.trips.models import Destination, Trip
from apps.users.models import CustomUser


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PUBLIC_SITE_URL="https://example.com",
    STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
              "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class EnquiryLinkTests(TestCase):
    def setUp(self):
        cache.clear()
        destination = Destination.objects.create(name="Nepal", slug="nepal", country="Nepal")
        self.trip = Trip.objects.create(name="Annapurna", slug="annapurna", status=TripStatus.PUBLISHED, destination=destination, duration_days=6)
        day = timezone.localdate() + timedelta(days=30)
        self.schedule = TripSchedule.objects.create(trip=self.trip, joining_point="Pokhara", start_date=day, end_date=day + timedelta(days=6), status=TripScheduleStatus.PUBLISHED)
        self.staff = CustomUser.objects.create_user("9876500000", is_staff=True, username="staff")
        self.data = {"full_name":"Traveller", "phone_number":"9876543210", "email":"traveller@example.com", "trip":str(self.trip.pk), "group_size":"1", "joining_point":"Pokhara", "preferred_departure_month":day.strftime("%Y-%m"), "preferred_schedule":str(self.schedule.pk), "consent":"on"}

    def test_staff_creates_link_and_anonymous_enquiry_preserves_attribution(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse("leads:create_enquiry_link"), {"trip":self.trip.pk, "campaign_name":"Winter", "reference_name":"Guide"})
        self.assertEqual(response.status_code, 200)
        link = EnquiryLink.objects.get()
        url = reverse("leads:website_enquiry") + "?ref=" + str(link.token)
        self.assertContains(response, url)
        visitor = Client()
        page = visitor.get(url)
        self.assertEqual(page.context["form"]["trip"].value(), self.trip.pk)
        self.assertContains(page, 'data-start-step="2"')
        self.assertNotContains(page, "Change trip")
        wizard_data = {**self.data, "travel_timing": "flexible"}
        del wizard_data["trip"]
        result = visitor.post(url, wizard_data)
        self.assertEqual(result.status_code, 302)
        lead = Lead.objects.get()
        self.assertEqual(lead.trip, self.trip)
        self.assertEqual(lead.created_by, self.staff)
        self.assertEqual(lead.assigned_to, self.staff)
        self.assertEqual(lead.enquiry_link.campaign_name, "Winter")
        self.assertEqual(lead.enquiry_link.reference_name, "Guide")
        self.assertIsNone(lead.preferred_departure_month)
        self.assertIsNone(lead.preferred_departure_date)
        self.assertIsNone(lead.preferred_schedule)

    @override_settings(PUBLIC_ENQUIRY_ONLY=True)
    def test_legacy_link_preserves_query_and_works_without_login(self):
        link = EnquiryLink.objects.create(trip=self.trip, created_by=self.staff)
        query = f"?ref={link.token}&trip={self.trip.pk}"
        old = reverse("leads:leads_enquiry") + query
        public = reverse("leads:website_enquiry") + query
        redirect_response = self.client.get(old)
        self.assertIn(redirect_response.status_code, [301, 302, 307, 308])
        self.assertURLEqual(redirect_response.url, public)
        response = self.client.get(redirect_response.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"]["trip"].value(), self.trip.pk)

    def test_one_referral_link_accepts_two_travellers_with_the_same_name(self):
        link = EnquiryLink.objects.create(trip=self.trip, created_by=self.staff, reference_name="Guide")
        url = reverse("leads:website_enquiry") + f"?ref={link.token}"
        receipt = reverse("leads:website_enquiry_success")
        first = Client(REMOTE_ADDR="192.0.2.1")
        second = Client(REMOTE_ADDR="192.0.2.2")
        self.assertRedirects(first.post(url, self.data), receipt)
        self.assertRedirects(second.post(url, {
            **self.data, "phone_number": "9876543211", "email": "another@example.com",
        }), receipt)
        self.assertEqual(Lead.objects.filter(
            enquiry_link=link, created_by=self.staff, assigned_to=self.staff,
            contact__full_name=self.data["full_name"],
        ).count(), 2)
        self.assertEqual(len(mail.outbox), 2)
        self.assertRedirects(first.post(receipt), receipt)
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(mail.outbox[-1].to, [self.data["email"]])

    def test_repeat_enquiry_from_another_referral_keeps_both_credits(self):
        other_staff = CustomUser.objects.create_user("9876500022", is_staff=True, username="second-staff")
        first_link = EnquiryLink.objects.create(trip=self.trip, created_by=self.staff, reference_name="Guide A")
        second_link = EnquiryLink.objects.create(trip=self.trip, created_by=other_staff, reference_name="Guide B")
        url = reverse("leads:website_enquiry")
        first = Client(REMOTE_ADDR="192.0.2.10")
        second = Client(REMOTE_ADDR="192.0.2.11")
        self.assertRedirects(first.post(f"{url}?ref={first_link.token}", self.data),
                             reverse("leads:website_enquiry_success"))
        response = second.post(f"{url}?ref={second_link.token}", self.data)
        self.assertRedirects(response, reverse("leads:website_enquiry_success"))
        leads = list(Lead.objects.order_by("created", "pk"))
        self.assertEqual(len(leads), 2)
        self.assertEqual(leads[0].contact_id, leads[1].contact_id)
        self.assertEqual(leads[0].enquiry_link, first_link)
        self.assertEqual(leads[0].created_by, self.staff)
        self.assertEqual(leads[1].enquiry_link, second_link)
        self.assertEqual(leads[1].created_by, other_staff)
        self.assertEqual(len(mail.outbox), 2)

    def test_direct_link_leaves_attribution_blank_even_for_staff(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse("leads:website_enquiry"), self.data)
        self.assertRedirects(response, reverse("leads:website_enquiry_success"))
        lead = Lead.objects.get()
        self.assertIsNone(lead.created_by_id)
        self.assertIsNone(lead.enquiry_link_id)
        self.assertIsNone(lead.assigned_to_id)

    def test_invalid_link_and_trip_tampering_are_rejected(self):
        visitor = Client()
        for token in ("invalid", ""):
            with self.subTest(token=token):
                url = reverse("leads:website_enquiry") + "?ref=" + token
                self.assertContains(visitor.get(url), "This link is invalid")
                visitor.post(url, self.data)
                self.assertFalse(Lead.objects.exists())
        other = Trip.objects.create(name="Other", slug="other", status=TripStatus.PUBLISHED, destination=self.trip.destination, duration_days=2)
        link = EnquiryLink.objects.create(trip=other, created_by=self.staff)
        response = visitor.post(reverse("leads:website_enquiry") + "?ref=" + str(link.token), self.data)
        self.assertContains(response, "Please use the trip selected for this link.")
        self.assertFalse(Lead.objects.exists())

    def test_only_staff_can_create_links(self):
        url = reverse("leads:create_enquiry_link")
        self.assertEqual(self.client.get(url).status_code, 302)
        user = CustomUser.objects.create_user("9876500001", is_staff=False, username="visitor")
        self.client.force_login(user)
        self.assertEqual(self.client.get(url).status_code, 403)
