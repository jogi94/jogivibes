from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase

from apps.leads.forms import PublicEnquiryWizardForm
from apps.leads.views import WebsiteEnquiryView


class WebsiteEnquiryViewTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.request = RequestFactory().post("/leads/public-enquiry/", REMOTE_ADDR="192.0.2.1")
        self.request.session = {}
        self.view = WebsiteEnquiryView()
        self.view.setup(self.request)
        self.form = Mock(fields=PublicEnquiryWizardForm.base_fields)
        self.form.cleaned_data = {
            "website": "", "phone_number": "+919876543210", "full_name": "New Visitor",
            "email": "visitor@example.com", "city": "Delhi", "message": "Hello",
            "trip": object(), "group_size": 2, "preferred_schedule": SimpleNamespace(start_date="2026-12-21"),
            "preferred_departure_month": "2026-12-01", "consent": True,
        }

    @patch("apps.leads.views.send_verification_email")
    @patch("apps.leads.views.create_website_enquiry")
    def test_existing_contact_is_not_overwritten_or_emailed_when_address_differs(self, lookup, send):
        lookup.side_effect = ValidationError({"phone_number": "This phone number is already linked to a contact."})
        with patch.object(self.view, "form_invalid") as invalid:
            self.view.form_valid(self.form)
            invalid.assert_called_once_with(self.form)
        self.form.add_error.assert_called_once_with("phone_number", lookup.side_effect.error_dict["phone_number"])
        send.assert_not_called()

    @patch("apps.leads.views.send_verification_email")
    @patch("apps.leads.views.create_website_enquiry")
    def test_new_contact_starts_unverified_and_receives_verification(self, lookup, send):
        lookup.return_value = SimpleNamespace(pk=1, contact=SimpleNamespace(email="visitor@example.com"))
        self.assertEqual(self.view.form_valid(self.form).status_code, 302)
        send.assert_called_once_with(lookup.return_value)

    @patch("apps.leads.views.create_website_enquiry")
    def test_honeypot_does_not_create_a_contact(self, lookup):
        self.form.cleaned_data["website"] = "spam"
        self.assertEqual(self.view.form_valid(self.form).status_code, 302)
        lookup.assert_not_called()
