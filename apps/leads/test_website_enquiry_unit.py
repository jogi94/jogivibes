from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase

from apps.leads.views import WebsiteEnquiryView


class WebsiteEnquiryViewTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.request = RequestFactory().post("/leads/public-enquiry/", REMOTE_ADDR="192.0.2.1")
        self.view = WebsiteEnquiryView()
        self.view.setup(self.request)
        self.form = Mock()
        self.form.cleaned_data = {
            "website": "", "phone_number": "+919876543210", "full_name": "New Visitor",
            "email": "visitor@example.com", "city": "Delhi", "message": "Hello",
            "trip": object(), "group_size": 2, "preferred_schedule": SimpleNamespace(start_date="2026-12-21"),
            "preferred_departure_month": "2026-12-01", "consent": True,
        }

    @patch("apps.leads.views.send_verification_email")
    @patch("apps.leads.views.Lead.objects.create")
    @patch("apps.leads.views.Contact.objects.get_or_create")
    @patch("apps.leads.views.transaction.atomic", return_value=nullcontext())
    def test_existing_contact_is_not_overwritten_or_emailed_when_address_differs(self, atomic, lookup, create, send):
        contact = SimpleNamespace(full_name="Existing", email="existing@example.com")
        lookup.return_value = (contact, False)
        self.assertEqual(self.view.form_valid(self.form).status_code, 302)
        self.assertEqual(contact.full_name, "Existing")
        self.assertIn("visitor@example.com", create.call_args.kwargs["notes"])
        send.assert_not_called()

    @patch("apps.leads.views.send_verification_email")
    @patch("apps.leads.views.Lead.objects.create")
    @patch("apps.leads.views.Contact.objects.get_or_create")
    @patch("apps.leads.views.transaction.atomic", return_value=nullcontext())
    def test_new_contact_starts_unverified_and_receives_verification(self, atomic, lookup, create, send):
        lookup.return_value = (SimpleNamespace(email="visitor@example.com"), True)
        self.assertEqual(self.view.form_valid(self.form).status_code, 302)
        self.assertNotIn("email_verified", create.call_args.kwargs)
        send.assert_called_once_with(create.return_value)

    @patch("apps.leads.views.Contact.objects.get_or_create")
    def test_honeypot_does_not_create_a_contact(self, lookup):
        self.form.cleaned_data["website"] = "spam"
        self.assertEqual(self.view.form_valid(self.form).status_code, 302)
        lookup.assert_not_called()
