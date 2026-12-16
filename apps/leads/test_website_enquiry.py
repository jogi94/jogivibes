from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.core import signing
from django.utils import timezone

from apps.bookings.enums import TripScheduleStatus
from apps.bookings.models import BookingHold, CapacityPool, TripSchedule
from apps.leads.models import Contact, Lead
from apps.leads.views import WEBSITE_ENQUIRY_EMAIL_KEY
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

    def test_only_original_callback_session_can_complete_phone_only_contact(self):
        callback = {"kind": "unsure", "phone_number": self.data["phone_number"], "full_name": "Traveller"}
        self.assertEqual(self.client.post(reverse("home"), callback).status_code, 200)
        url = reverse("leads:website_enquiry")
        self.assertIn("phone_number", Client().post(url, self.data, REMOTE_ADDR="192.0.2.1").context["form"].errors)
        self.assertEqual(Contact.objects.get().email, "")
        self.assertEqual(self.client.post(url, self.data).status_code, 302)
        self.assertEqual(Contact.objects.get().email, self.data["email"])
        self.assertEqual(Lead.objects.count(), 2)
        self.assertEqual(len(mail.outbox), 1)

    def test_wizard_preselects_trip_and_schedule_without_locking_trip(self):
        form_url = reverse("leads:website_enquiry")
        response = self.client.get(form_url)
        self.assertContains(response, 'data-start-step="1"')
        url = f"{form_url}?trip={self.trip.pk}&preferred_schedule={self.schedule.pk}"
        response = self.client.get(url)
        self.assertContains(response, 'data-start-step="2"')
        self.assertNotContains(response, "Change trip")
        self.assertFalse(response.context["form"]["travel_timing"].value())
        self.assertContains(response, 'data-timing-field="scheduled" hidden')
        self.assertContains(response, 'data-timing-field="date" hidden')
        other = Trip.objects.create(
            name="Other Trek", slug="other-trek", status=TripStatus.PUBLISHED,
            destination=self.trip.destination, duration_days=3,
        )
        self.assertRedirects(self.client.post(url, {
            **self.data, "trip": other.pk, "travel_timing": "date",
            "travel_date": self.schedule.start_date.isoformat(),
        }), reverse("leads:website_enquiry_success"))
        lead = Lead.objects.get()
        self.assertEqual(lead.trip, other)
        self.assertIsNone(lead.preferred_schedule)
        self.assertEqual(lead.preferred_departure_date, self.schedule.start_date)

    def test_wizard_lists_and_saves_published_departures_for_the_selected_trip(self):
        form_url = reverse("leads:website_enquiry")
        url = f"{form_url}?trip={self.trip.pk}&preferred_schedule={self.schedule.pk}"
        response = self.client.get(url)
        self.assertContains(response, "Upcoming departures")
        self.assertContains(response, "Select your own date")
        self.assertContains(response, 'type="date"')
        self.assertNotContains(response, "I know the month")
        self.assertNotContains(response, "My dates are flexible")
        self.assertContains(response, f"{self.schedule.start_date:%d %B %Y} · Pokhara")
        self.assertEqual(response.context["form"]["scheduled_departure"].value(), self.schedule.pk)

        other = Trip.objects.create(
            name="Other Trek", slug="other-trek", status=TripStatus.PUBLISHED,
            destination=self.trip.destination, duration_days=3,
        )
        data = {**self.data, "travel_timing": "scheduled", "scheduled_departure": self.schedule.pk}
        result = self.client.post(url, {**data, "trip": other.pk})
        self.assertIn("scheduled_departure", result.context["form"].errors)
        self.assertFalse(Lead.objects.exists())

        self.assertRedirects(self.client.post(url, data), reverse("leads:website_enquiry_success"))
        lead = Lead.objects.get()
        self.assertEqual(lead.preferred_schedule, self.schedule)
        self.assertEqual(lead.preferred_departure_date, self.schedule.start_date)
        self.assertEqual(lead.preferred_departure_month, self.schedule.start_date.replace(day=1))

    def test_wizard_requires_a_date_only_for_fixed_date_mode(self):
        form_url = reverse("leads:website_enquiry")
        no_choice = self.client.post(form_url, {**self.data, "travel_timing": ""})
        self.assertIn("travel_timing", no_choice.context["form"].errors)
        response = self.client.post(form_url, {**self.data, "travel_timing": "date"})
        self.assertContains(response, 'data-start-step="2"')
        self.assertIn("travel_date", response.context["form"].errors)
        self.assertFalse(Lead.objects.exists())

        self.assertRedirects(self.client.post(form_url, {
            **self.data, "travel_timing": "month",
            "travel_month": self.schedule.start_date.strftime("%Y-%m"),
        }), reverse("leads:website_enquiry_success"))
        lead = Lead.objects.get()
        self.assertEqual(lead.preferred_departure_month, self.schedule.start_date.replace(day=1))
        self.assertIsNone(lead.preferred_departure_date)
        self.assertIsNone(lead.preferred_schedule)

    def test_anonymous_enquiry_enters_staff_inbox_and_sends_verification(self):
        response = self.client.post(reverse("leads:website_enquiry"), self.data)
        self.assertRedirects(response, reverse("leads:website_enquiry_success"))
        lead = Lead.objects.get()
        self.assertFalse(lead.email_verified)
        self.assertEqual(mail.outbox[0].to, ["traveller@example.com"])
        staff = CustomUser.objects.create_user("9876500000", is_staff=True, username="staff")
        self.client.force_login(staff)
        self.assertContains(self.client.get(reverse("leads:lead_list")), "Traveller")

    def test_receipt_shows_success_after_email_confirmation_in_another_browser(self):
        receipt_url = reverse("leads:website_enquiry_success")
        status_url = f"{receipt_url}?status=1"
        self.client.post(reverse("leads:website_enquiry"), self.data)

        pending_receipt = self.client.get(receipt_url)
        self.assertContains(pending_receipt, "Verify your email</h1>")
        self.assertContains(pending_receipt, "Our team will contact you about your trip.")
        self.assertContains(pending_receipt, f'<bdi>{self.data["email"]}</bdi>')
        self.assertContains(pending_receipt, f'href="{reverse("leads:website_enquiry")}">New enquiry</a>')
        self.assertNotContains(pending_receipt, "Go to homepage")
        self.assertNotContains(Client().get(receipt_url), self.data["email"])
        self.assertEqual(self.client.get(status_url).json(), {"verified": False})

        confirmation_url = mail.outbox[0].body.split("https://example.com", 1)[1].split()[0]
        email_browser = Client()
        self.assertContains(email_browser.get(confirmation_url), "Verify email")
        self.assertEqual(self.client.get(status_url).json(), {"verified": False})
        confirmation = email_browser.post(confirmation_url)
        self.assertContains(confirmation, "Thank you for your enquiry!")
        self.assertContains(confirmation, f'href="{reverse("home")}">Go to homepage</a>')

        status = self.client.get(status_url)
        self.assertEqual(status.json(), {"verified": True})
        self.assertIn("no-store", status.headers["Cache-Control"])
        receipt = self.client.get(receipt_url)
        self.assertContains(receipt, "Email verified</h1>")
        self.assertContains(receipt, f'href="{reverse("home")}">Go to homepage</a>')
        self.assertContains(receipt, "Our team will contact you about your trip.")
        self.assertContains(receipt, f'href="{reverse("leads:website_enquiry")}"')
        self.assertNotContains(receipt, "Resend verification email")
        self.assertNotContains(receipt, self.data["email"])
        self.assertEqual(email_browser.get(status_url).json(), {"verified": False})

    def test_public_resend_requires_session_and_csrf_and_is_rate_limited(self):
        form_url = reverse("leads:website_enquiry")
        receipt_url = reverse("leads:website_enquiry_success")
        browser = Client(enforce_csrf_checks=True)
        browser.get(form_url)
        csrf = browser.cookies["csrftoken"].value
        browser.post(form_url, {**self.data, "csrfmiddlewaretoken": csrf})

        self.assertContains(browser.get(receipt_url), "Resend verification email")
        self.assertNotContains(Client().get(receipt_url), "Resend verification email")
        self.assertRedirects(Client().post(receipt_url), form_url)
        self.assertEqual(browser.post(receipt_url).status_code, 403)
        self.assertEqual(len(mail.outbox), 1)

        self.assertRedirects(
            browser.post(receipt_url, {"csrfmiddlewaretoken": csrf}),
            receipt_url,
            fetch_redirect_response=False,
        )
        self.assertContains(browser.get(receipt_url), "Resend requested.")
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[-1].to, [self.data["email"]])
        session = browser.session
        session.pop(WEBSITE_ENQUIRY_EMAIL_KEY)
        session.save()
        self.assertContains(browser.get(receipt_url), self.data["email"])
        browser.post(receipt_url, {"csrfmiddlewaretoken": csrf})
        self.assertEqual(len(mail.outbox), 2)

    @patch("apps.leads.views.send_verification_email")
    def test_resend_cannot_send_to_an_existing_contact_with_a_different_email(self, send):
        Contact.objects.create(
            full_name="Existing contact", phone_number=self.data["phone_number"], email="other@example.com",
        )
        receipt_url = reverse("leads:website_enquiry_success")
        response = self.client.post(reverse("leads:website_enquiry"), self.data)
        self.assertIn("phone_number", response.context["form"].errors)
        self.assertNotContains(response, "other@example.com")
        self.assertFalse(Lead.objects.exists())
        self.assertRedirects(self.client.post(receipt_url), reverse("leads:website_enquiry"))
        send.assert_not_called()

    def test_failed_resend_preserves_the_original_link(self):
        self.client.post(reverse("leads:website_enquiry"), self.data)
        confirmation_url = mail.outbox[0].body.split("https://example.com", 1)[1].split()[0]
        with patch("apps.leads.email_verification.send_mail", side_effect=OSError("unavailable")) as send:
            self.client.post(reverse("leads:website_enquiry_success"))
            send.assert_called_once()

        self.assertContains(Client().post(confirmation_url), "Email verified</h1>")

    def test_exact_phone_and_email_match_reuses_contact_and_creates_another_lead(self):
        other_trip = Trip.objects.create(
            name="Manali Trek", slug="manali-trek", status=TripStatus.PUBLISHED,
            destination=self.trip.destination, duration_days=4,
        )
        start = timezone.localdate() + timedelta(days=45)
        other_schedule = TripSchedule.objects.create(
            trip=other_trip, joining_point="Delhi", start_date=start,
            end_date=start + timedelta(days=4), status=TripScheduleStatus.PUBLISHED,
        )
        url = reverse("leads:website_enquiry")
        self.client.post(url, self.data)
        cache.clear()
        self.client.post(url, {
            **self.data,
            "full_name": "Traveller Rao",
            "email": self.data["email"].upper(),
            "trip": str(other_trip.pk),
            "joining_point": "Delhi",
            "preferred_departure_month": start.strftime("%Y-%m"),
            "preferred_schedule": str(other_schedule.pk),
        })

        self.assertEqual(Contact.objects.count(), 1)
        self.assertEqual(Lead.objects.count(), 2)
        self.assertEqual(set(Lead.objects.values_list("trip_id", flat=True)), {self.trip.pk, other_trip.pk})
        contact = Contact.objects.get()
        self.assertEqual(contact.full_name, "Traveller")
        self.assertEqual(Lead.objects.filter(contact=contact).count(), 2)
        self.assertEqual(len(mail.outbox), 2)

    def test_partial_matches_identify_the_conflicting_field_without_exposing_contact_details(self):
        url = reverse("leads:website_enquiry")
        self.client.post(url, self.data)
        for change, matched_field in (
            ({"email": "different@example.com"}, "phone_number"),
            ({"phone_number": "9876501234"}, "email"),
        ):
            cache.clear()
            response = self.client.post(url, {**self.data, **change, "full_name": "Rohit"})
            self.assertEqual(set(response.context["form"].errors), {matched_field})
            for field in change:
                self.assertNotContains(response, self.data[field])
            self.assertNotContains(response, 'value="Traveller"')
        self.assertEqual(Lead.objects.get().contact.full_name, "Traveller")
        self.assertEqual(Contact.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(MIDDLEWARE=[m for m in settings.MIDDLEWARE if not m.startswith("debug_toolbar.")],
                     DEBUG=True, EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
    def test_local_resends_write_verification_messages_to_console(self):
        from contextlib import redirect_stdout
        from io import StringIO
        output = StringIO()
        with redirect_stdout(output):
            self.client.post(reverse("leads:website_enquiry"), self.data)
            for _ in range(2):
                self.client.post(reverse("leads:website_enquiry_success"))
        self.assertEqual(output.getvalue().count("Subject: Verify your Jogi Vibes enquiry email"), 3)

    @override_settings(DEBUG=True, MIDDLEWARE=[m for m in settings.MIDDLEWARE if not m.startswith("debug_toolbar.")])
    def test_local_enquiries_can_be_submitted_back_to_back(self):
        url = reverse("leads:website_enquiry")
        receipt = reverse("leads:website_enquiry_success")
        self.assertRedirects(self.client.post(url, self.data), receipt)
        duplicate = self.client.post(url, self.data)
        self.assertRedirects(duplicate, receipt)
        second = {**self.data, "phone_number": "9876501234",
                  "email": "second@example.com"}
        self.assertRedirects(self.client.post(url, second), receipt)
        self.assertEqual(Lead.objects.count(), 3)
        self.assertEqual(len(mail.outbox), 3)

    @override_settings(DEBUG=False)
    def test_deployed_enquiry_limit_still_applies(self):
        url = reverse("leads:website_enquiry")
        self.client.post(url, self.data)
        self.assertContains(self.client.post(url, self.data), "Please wait a minute")
        self.assertEqual(Lead.objects.count(), 1)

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
