from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, Client, override_settings
from unittest.mock import patch
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from apps.bookings.models import TripSchedule
from apps.bookings.enums import TripScheduleStatus

from apps.leads.enums import AcquisitionSource, LeadStatus
from apps.leads.models import Contact, Lead, LeadPhoneOTP
from apps.leads.utils import normalize_phone_number
from apps.trips.enums import TripStatus
from apps.trips.models import Destination, Trip
from apps.users.models import CustomUser


class PhoneNumberNormalizationTests(TestCase):

    def test_normalizes_indian_number(self):
        result = normalize_phone_number("9876543210")
        self.assertEqual(result, "+919876543210")

    def test_accepts_international_number(self):
        result = normalize_phone_number("+14155552671")
        self.assertEqual(result, "+14155552671")

    def test_rejects_invalid_number(self):
        with self.assertRaises(ValidationError):
            normalize_phone_number("12345")


class ContactModelTests(TestCase):

    def test_create_contact(self):
        contact = Contact.objects.create(
            full_name="Rahul Sharma",
            phone_number="9876543210",
            email="rahul@example.com",
            city="Delhi",
        )

        self.assertEqual(contact.phone_number, "+919876543210")
        self.assertEqual(contact.full_name, "Rahul Sharma")

    def test_duplicate_phone_number_is_rejected(self):
        Contact.objects.create(
            full_name="Rahul Sharma",
            phone_number="9876543210",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Contact.objects.create(
                    full_name="Amit Sharma",
                    phone_number="+919876543210",
                )

    def test_optional_fields_can_be_blank(self):
        contact = Contact.objects.create(
            full_name="Rahul Sharma",
            phone_number="9876543210",
        )

        self.assertEqual(contact.email, "")
        self.assertEqual(contact.city, "")


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
})
class PublicEnquiryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.staff = CustomUser.objects.create_user(
            "9876500000", is_staff=True, username="staff"
        )
        self.client.force_login(self.staff)
        self.destination = Destination.objects.create(
            name="Himachal", slug="himachal", country="India"
        )
        self.published_trip = self.make_trip("Published Trek", TripStatus.PUBLISHED)
        self.draft_trip = self.make_trip("Draft Trek", TripStatus.DRAFT)
        self.archived_trip = self.make_trip("Archived Trek", TripStatus.ARCHIVED)
        start = timezone.localdate() + timedelta(days=30)
        self.schedule = TripSchedule.objects.create(trip=self.published_trip, joining_point="Delhi", start_date=start, end_date=start + timedelta(days=2), status=TripScheduleStatus.PUBLISHED)

    def make_trip(self, name, status):
        slug = name.lower().replace(" ", "-")
        return Trip.objects.create(
            name=name,
            slug=slug,
            status=status,
            destination=self.destination,
            duration_days=3,
        )

    def post_data(self, **overrides):
        data = {
            "full_name": "Asha Rao",
            "phone_number": "9876543210",
            "email": "asha@example.com",
            "city": "Pune",
            "trip": str(self.published_trip.pk),
            "group_size": "3",
            "joining_point": "Delhi",
            "preferred_departure_month": self.schedule.start_date.strftime("%Y-%m"),
            "preferred_schedule": str(self.schedule.pk),
            "message": "Vegetarian meals, please.",
            "consent": "on",
        }
        data.update(overrides)
        return data

    def test_get_shows_public_enquiry_form_and_only_published_trips(self):
        response = self.client.get(reverse("leads:website_enquiry"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Published Trek")
        self.assertNotContains(response, "Draft Trek")
        self.assertNotContains(response, "Archived Trek")

    def test_old_enquiry_url_opens_public_form_and_preserves_query(self):
        self.client.logout()
        query = f"?trip={self.published_trip.pk}&utm_source=group"
        response = self.client.get(reverse("leads:leads_enquiry") + query, follow=True)
        self.assertEqual(response.redirect_chain, [(reverse("leads:website_enquiry") + query, 302)])
        self.assertTemplateUsed(response, "leads/website_enquiry.html")
        self.assertContains(response, "<title>Enquiry | Jogi Vibes</title>")

    @patch("apps.leads.views.send_verification_email")
    def test_old_post_preserves_the_form_body_and_uses_public_receipt(self, send):
        self.client.logout()
        response = self.client.post(reverse("leads:leads_enquiry"), self.post_data(), follow=True)
        self.assertEqual(response.redirect_chain, [
            (reverse("leads:website_enquiry"), 307),
            (reverse("leads:website_enquiry_success"), 302),
        ])
        self.assertIsNone(Lead.objects.get().created_by_id)
        send.assert_called_once()

    @patch("apps.leads.views.send_verification_email")
    def test_valid_post_creates_unverified_lead_then_sends_email(self, send_email):
        response = self.client.post(reverse("leads:website_enquiry"), self.post_data())

        contact = Contact.objects.get(phone_number="+919876543210")
        lead = Lead.objects.get(contact=contact)
        self.assertRedirects(response, reverse("leads:website_enquiry_success"))
        self.assertEqual(lead.trip, self.published_trip)
        self.assertEqual(lead.source, AcquisitionSource.WEBSITE)
        self.assertEqual(lead.status, LeadStatus.NEW)
        self.assertEqual(lead.group_size, 3)
        self.assertEqual(lead.preferred_departure_month, self.schedule.start_date.replace(day=1))
        self.assertEqual(lead.notes, "Vegetarian meals, please.")
        self.assertIsNone(lead.created_by)
        self.assertFalse(lead.phone_verified)
        send_email.assert_called_once()

    @patch("apps.leads.views.send_verification_email")
    def test_repeated_enquiry_reuses_contact_and_partial_matches_are_rejected(self, send_email):
        url = reverse("leads:website_enquiry")
        self.client.post(url, self.post_data())
        cache.clear()
        duplicate = self.client.post(url, self.post_data())
        self.assertRedirects(duplicate, reverse("leads:website_enquiry_success"))
        self.assertEqual(Contact.objects.count(), 1)
        self.assertEqual(Lead.objects.count(), 2)

        for overrides in (
            {"phone_number": "+919876543210", "email": "different@example.com"},
            {"phone_number": "9876543211", "email": "ASHA@example.com"},
        ):
            with self.subTest(overrides=overrides):
                cache.clear()
                response = self.client.post(url, self.post_data(**overrides))
                if overrides["email"] == "different@example.com":
                    self.assertFormError(response.context["form"], "phone_number",
                        "This phone number is already associated with a different email address. Please use the matching email or contact our team.")
                else:
                    self.assertFormError(response.context["form"], "email",
                        "This email address is already associated with a different phone number. Please use the matching phone number or contact our team.")
                self.assertEqual(Lead.objects.count(), 2)
                self.assertEqual(Contact.objects.count(), 1)
        self.assertEqual(send_email.call_count, 2)

    @patch("apps.leads.views.send_verification_email")
    def test_staff_email_page_hides_enquiry_buttons(self, send_email):
        self.client.post(reverse("leads:website_enquiry"), self.post_data())
        response = self.client.get(reverse("leads:website_enquiry_success"))
        self.assertContains(response, "Resend verification email")
        self.assertNotContains(response, "View enquiries")
        self.assertNotContains(response, "New enquiry")

    def test_unpublished_trip_ids_are_rejected_without_records(self):
        for trip in (self.draft_trip, self.archived_trip):
            with self.subTest(status=trip.status):
                response = self.client.post(
                    reverse("leads:website_enquiry"), self.post_data(trip=str(trip.pk))
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn("trip", response.context["form"].errors)
                self.assertEqual(Contact.objects.count(), 0)
                self.assertEqual(Lead.objects.count(), 0)

    def test_invalid_phone_and_group_size_do_not_create_partial_records(self):
        for overrides, field in (
            ({"phone_number": "12345"}, "phone_number"),
            ({"group_size": "0"}, "group_size"),
        ):
            with self.subTest(field=field):
                response = self.client.post(
                    reverse("leads:website_enquiry"), self.post_data(**overrides)
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)
                self.assertEqual(Contact.objects.count(), 0)
                self.assertEqual(Lead.objects.count(), 0)

    def test_required_fields_are_validated_without_records(self):
        response = self.client.post(
            reverse("leads:website_enquiry"),
            {"full_name": "", "phone_number": "", "trip": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            {"full_name", "phone_number", "trip"}.issubset(
                response.context["form"].errors
            )
        )
        self.assertEqual(Contact.objects.count(), 0)
        self.assertEqual(Lead.objects.count(), 0)

    @patch("apps.leads.views.send_verification_email")
    def test_returning_contact_can_create_another_lead(self, send_email):
        self.client.post(reverse("leads:website_enquiry"), self.post_data())
        cache.clear()
        self.client.post(
            reverse("leads:website_enquiry"),
            self.post_data(full_name="Asha R.", trip=str(self.published_trip.pk)),
        )

        self.assertEqual(Contact.objects.count(), 1)
        self.assertEqual(Lead.objects.count(), 2)

    @patch("apps.leads.views.send_verification_email")
    def test_lead_list_groups_multiple_trip_enquiries_under_one_contact(self, send_email):
        self.client.post(reverse("leads:website_enquiry"), self.post_data())
        cache.clear()
        self.client.post(reverse("leads:website_enquiry"), self.post_data())

        response = self.client.get(reverse("leads:lead_list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["contact_groups"]), 1)
        self.assertEqual(len(response.context["contact_groups"][0].visible_leads), 2)
        group = response.context["contact_groups"][0]
        self.assertContains(response, f'aria-label="2 enquiries for {group.full_name}"', count=1)
        self.assertContains(response, 'class="lead-group-enquiry"', count=2)
        for lead in group.visible_leads:
            self.assertContains(response, f'id="enquiry-{lead.pk}"', count=1)

    @patch("apps.leads.views.send_verification_email")
    def test_lead_detail_links_to_other_enquiries_for_same_contact(self, send_email):
        self.client.post(reverse("leads:website_enquiry"), self.post_data())
        cache.clear()
        self.client.post(reverse("leads:website_enquiry"), self.post_data())
        first, second = Lead.objects.order_by("created", "pk")

        response = self.client.get(reverse("leads:lead_detail", args=[first.pk]))

        self.assertContains(response, "Other trip enquiries")
        self.assertContains(response, reverse("leads:lead_detail", args=[second.pk]))

    def test_filled_honeypot_returns_success_without_crm_records(self):
        response = self.client.post(
            reverse("leads:website_enquiry"), self.post_data(website="spam.example")
        )

        self.assertRedirects(response, reverse("leads:website_enquiry_success"), fetch_redirect_response=False)
        self.assertEqual(Contact.objects.count(), 0)
        self.assertEqual(Lead.objects.count(), 0)




    def test_changing_contact_phone_clears_lead_verification(self):
        contact = Contact.objects.create(full_name="Verified", phone_number="9876543210")
        lead = Lead.objects.create(
            contact=contact,
            trip=self.published_trip,
            phone_verified=True,
            verified_phone_number=contact.phone_number,
        )

        contact.phone_number = "9876543211"
        contact.save()
        lead.refresh_from_db()

        self.assertFalse(lead.phone_verified)
        self.assertEqual(lead.verified_phone_number, "")
