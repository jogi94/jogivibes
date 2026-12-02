from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.bookings.enums import TripScheduleStatus
from apps.bookings.models import TripSchedule
from apps.leads.email_verification import send_verification_email
from apps.leads.models import Contact, Lead
from apps.trips.enums import TripStatus
from apps.trips.models import Destination, Trip
from apps.users.models import CustomUser


@override_settings(
    PUBLIC_SITE_URL="https://staging.example.com",
    PUBLIC_ENQUIRY_ONLY=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
              "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class EmailVerificationTests(TestCase):
    def setUp(self):
        self.staff = CustomUser.objects.create_user("9876500000", is_staff=True, username="staff")
        self.client.force_login(self.staff)
        destination = Destination.objects.create(name="Himachal", slug="himachal", country="India")
        self.trip = Trip.objects.create(name="Trek", slug="trek", status=TripStatus.PUBLISHED, destination=destination, duration_days=3)
        start = timezone.localdate() + timedelta(days=30)
        self.schedule = TripSchedule.objects.create(trip=self.trip, joining_point="Delhi", start_date=start, end_date=start + timedelta(days=2), status=TripScheduleStatus.PUBLISHED)
        self.data = {"full_name": "Asha", "phone_number": "9876543210", "email": "asha@example.com", "trip": str(self.trip.pk), "group_size": "1", "joining_point": "Delhi", "preferred_departure_month": start.strftime("%Y-%m"), "preferred_schedule": str(self.schedule.pk)}

    def test_staff_enquiry_and_anonymous_confirmation(self):
        response = self.client.post(reverse("leads:leads_enquiry"), self.data)
        lead = Lead.objects.get()
        self.assertRedirects(response, reverse("leads:enquiry_email_waiting", kwargs={"pk": lead.pk}))
        self.assertEqual(mail.outbox[0].to, ["asha@example.com"])
        path = mail.outbox[0].body.split("https://staging.example.com", 1)[1].split()[0]
        visitor = Client(enforce_csrf_checks=True)
        confirmation = visitor.get(path)
        self.assertEqual(confirmation.status_code, 200)
        self.assertEqual(confirmation["Referrer-Policy"], "same-origin")
        self.assertContains(confirmation, 'name="referrer" content="same-origin"')
        lead.refresh_from_db()
        self.assertFalse(lead.email_verified)
        csrf = visitor.cookies["csrftoken"].value
        self.assertEqual(visitor.post(path, {"csrfmiddlewaretoken": csrf}, HTTP_ORIGIN="https://other.example").status_code, 403)
        self.assertEqual(visitor.post(path, {"csrfmiddlewaretoken": csrf}, HTTP_ORIGIN="http://testserver").status_code, 200)
        lead.refresh_from_db()
        self.assertTrue(lead.email_verified)
        self.assertFalse(lead.phone_verified)
        self.assertTrue(self.client.get(reverse("leads:enquiry_email_status", kwargs={"pk": lead.pk})).json()["verified"])
        waiting = self.client.get(reverse("leads:enquiry_email_waiting", kwargs={"pk": lead.pk}))
        self.assertContains(waiting, "Email verified")
        self.assertNotContains(waiting, "Resend verification email")
        self.assertNotContains(waiting, "Ask the enquirer to open the link")
        self.assertEqual(visitor.post(path, {"csrfmiddlewaretoken": csrf}).status_code, 400)

    def test_email_change_and_resend_invalidate_old_links(self):
        contact = Contact.objects.create(full_name="Asha", phone_number="9876543210", email="asha@example.com")
        lead = Lead.objects.create(contact=contact, trip=self.trip, created_by=self.staff)
        send_verification_email(lead)
        old_path = mail.outbox[-1].body.split("https://staging.example.com", 1)[1].split()[0]
        send_verification_email(lead)
        self.assertEqual(Client().post(old_path).status_code, 400)
        new_path = mail.outbox[-1].body.split("https://staging.example.com", 1)[1].split()[0]
        contact.email = "new@example.com"
        contact.save()
        self.assertEqual(Client().post(new_path).status_code, 400)

    def test_repeat_enquiry_reuses_matching_verified_email(self):
        self.client.post(reverse("leads:leads_enquiry"), self.data)
        path = mail.outbox[-1].body.split("https://staging.example.com", 1)[1].split()[0]
        self.assertEqual(Client().post(path).status_code, 200)
        response = self.client.post(reverse("leads:leads_enquiry"), self.data)
        self.assertRedirects(response, reverse("leads:lead_list"))
        self.assertEqual(len(mail.outbox), 1)
        new_lead = Lead.objects.order_by("-pk").first()
        self.assertTrue(new_lead.email_verified)
        self.assertEqual(new_lead.verified_email, "asha@example.com")
        self.assertFalse(new_lead.phone_verified)

    def test_different_email_needs_new_verification(self):
        self.client.post(reverse("leads:leads_enquiry"), self.data)
        path = mail.outbox[-1].body.split("https://staging.example.com", 1)[1].split()[0]
        self.assertEqual(Client().post(path).status_code, 200)
        self.data["email"] = "new@example.com"
        self.client.post(reverse("leads:leads_enquiry"), self.data)
        self.assertEqual(len(mail.outbox), 2)
        self.assertFalse(Lead.objects.order_by("-pk").first().email_verified)

    @patch("apps.leads.email_verification.send_mail", side_effect=OSError("unavailable"))
    def test_delivery_failure_keeps_unverified_enquiry(self, send):
        response = self.client.post(reverse("leads:leads_enquiry"), self.data)
        lead = Lead.objects.get()
        self.assertRedirects(response, reverse("leads:enquiry_email_waiting", kwargs={"pk": lead.pk}))
        self.assertFalse(lead.email_verified)
        self.assertEqual(lead.email_verification_token, "")

    def test_email_is_required(self):
        self.data["email"] = ""
        response = self.client.post(reverse("leads:leads_enquiry"), self.data)
        self.assertIn("email", response.context["form"].errors)
        self.assertFalse(Lead.objects.exists())

    def test_expired_link_does_not_verify(self):
        contact = Contact.objects.create(full_name="Asha", phone_number="9876543210", email="asha@example.com")
        lead = Lead.objects.create(contact=contact, trip=self.trip, created_by=self.staff)
        send_verification_email(lead)
        path = mail.outbox[-1].body.split("https://staging.example.com", 1)[1].split()[0]
        with override_settings(EMAIL_VERIFICATION_MAX_AGE=-1):
            self.assertEqual(Client().post(path).status_code, 400)
        lead.refresh_from_db()
        self.assertFalse(lead.email_verified)

    def test_other_staff_cannot_read_status(self):
        contact = Contact.objects.create(full_name="Asha", phone_number="9876543210", email="asha@example.com")
        lead = Lead.objects.create(contact=contact, trip=self.trip, created_by=self.staff)
        other = CustomUser.objects.create_user("9876500001", is_staff=True, username="other")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("leads:enquiry_email_status", kwargs={"pk": lead.pk})).status_code, 404)
