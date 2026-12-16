from urllib.parse import urlsplit

from django.core.cache import cache
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.users.models import CustomUser


@override_settings(
    PUBLIC_SITE_URL="https://example.com",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class TravellerSignupTests(TestCase):
    def setUp(self):
        cache.clear()
        self.data = {
            "username": "trail.traveller",
            "email": "traveller@example.com",
            "phone_country": "IN",
            "phone_number": "9876543210",
            "password1": "Safe-test-password-93!",
            "password2": "Safe-test-password-93!",
        }

    def test_signup_requires_username_and_email(self):
        response = self.client.get(reverse("signup"))
        self.assertTrue(response.context["form"].fields["username"].required)
        self.assertTrue(response.context["form"].fields["email"].required)
        self.assertContains(response, 'name="username"', html=False)
        self.assertContains(response, 'name="email"', html=False)

    def test_signup_creates_inactive_user_until_email_is_verified(self):
        response = self.client.post(reverse("signup"), self.data)
        self.assertRedirects(response, reverse("signup_pending"))
        user = CustomUser.objects.get(username="trail.traveller")
        self.assertFalse(user.is_active)
        self.assertEqual(user.email, self.data["email"])
        self.assertEqual(mail.outbox[0].to, [self.data["email"]])

        blocked_login = self.client.post(reverse("login"), {
            "username": user.email,
            "password": self.data["password1"],
        })
        self.assertEqual(blocked_login.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

        verification_path = urlsplit(mail.outbox[0].body.split("\n\n", 1)[1].splitlines()[0]).path
        self.assertContains(self.client.get(verification_path), "Confirm your email")
        response = self.client.post(verification_path)
        self.assertContains(response, "<h1>Email verified</h1>", html=True)
        self.assertContains(response, f'<a href="{reverse("login")}">Log in</a>', html=True)
        user.refresh_from_db()
        self.assertTrue(user.is_active)

        response = self.client.post(reverse("login"), {
            "username": user.email,
            "password": self.data["password1"],
            "next": "/",
        })
        self.assertRedirects(response, "/")

    def test_expired_or_changed_email_link_does_not_activate_account(self):
        self.client.post(reverse("signup"), self.data)
        user = CustomUser.objects.get(username="trail.traveller")
        path = urlsplit(mail.outbox[0].body.split("\n\n", 1)[1].splitlines()[0]).path
        user.email = "changed@example.com"
        user.save()

        response = self.client.post(path)

        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertContains(response, "Verification link expired")

    def test_pending_user_can_request_another_verification_email(self):
        self.client.post(reverse("signup"), self.data)
        response = self.client.post(reverse("signup_resend_verification"), {
            "email": self.data["email"],
        })

        self.assertRedirects(response, reverse("signup_pending"))
        self.assertEqual(len(mail.outbox), 2)
        self.assertContains(self.client.get(reverse("signup_pending")), "Check your email")

    def test_username_and_email_are_case_insensitively_unique_at_signup(self):
        CustomUser.objects.create_user(
            "+919876543211", username="Existing.User", email="existing@example.com"
        )
        response = self.client.post(reverse("signup"), {
            **self.data,
            "username": "EXISTING.USER",
            "email": "EXISTING@example.com",
        })

        self.assertEqual(response.status_code, 200)
        self.assertIn("username", response.context["form"].errors)
        self.assertIn("email", response.context["form"].errors)
        self.assertEqual(CustomUser.objects.count(), 1)
