from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from apps.users.models import CustomUser


class UsernameOrEmailLoginTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            "+919876500001",
            password="correct horse battery staple",
            username="trail.staff",
            email="staff@example.com",
            is_staff=True,
        )
        self.url = reverse("login")

    def test_login_accepts_username_and_password(self):
        response = self.client.post(self.url, {
            "username": "TRAIL.STAFF",
            "password": "correct horse battery staple",
            "next": "/dashboard/",
        })
        self.assertRedirects(response, "/dashboard/")
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_login_accepts_case_insensitive_email_and_password(self):
        response = self.client.post(self.url, {
            "username": "STAFF@EXAMPLE.COM",
            "password": "correct horse battery staple",
            "next": "/dashboard/",
        })
        self.assertRedirects(response, "/dashboard/")
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_existing_phone_and_password_login_remains_valid(self):
        response = self.client.post(self.url, {
            "username": self.user.phone_number,
            "password": "correct horse battery staple",
            "next": "/dashboard/",
        })
        self.assertRedirects(response, "/dashboard/")

    def test_wrong_password_is_rejected(self):
        response = self.client.post(self.url, {
            "username": "staff@example.com",
            "password": "wrong-password",
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_case_insensitive_duplicate_emails_are_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            CustomUser.objects.create_user(
                "+919876500002", username="other", email="STAFF@example.com"
            )
