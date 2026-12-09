import hashlib
import logging
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, FormView, TemplateView

from apps.users.forms import TravellerSignupForm


logger = logging.getLogger(__name__)
SIGNUP_EMAIL_SALT = "users.signup-email-verification"
SIGNUP_PENDING_EMAIL_SESSION_KEY = "signup_pending_email"


def signup_email_fingerprint(email):
    return hashlib.sha256(email.casefold().encode()).hexdigest()


def send_signup_verification_email(user):
    origin = settings.PUBLIC_SITE_URL
    parts = urlsplit(origin)
    if parts.scheme not in {"http", "https"} or not parts.netloc or parts.path or parts.query or parts.fragment:
        raise ImproperlyConfigured("DJANGO_PUBLIC_SITE_URL must be an absolute site origin.")
    if not settings.DEBUG and parts.scheme != "https":
        raise ImproperlyConfigured("DJANGO_PUBLIC_SITE_URL must use HTTPS outside debug mode.")

    token = signing.dumps(
        {"user_id": user.pk, "email": signup_email_fingerprint(user.email)},
        salt=SIGNUP_EMAIL_SALT,
        compress=True,
    )
    link = origin + reverse("signup_verify_email", kwargs={"token": token})
    sent = send_mail(
        "Verify your Jogi Vibes account email",
        "Confirm your email address to activate your Jogi Vibes account:\n\n"
        f"{link}\n\nIf you did not create this account, you can ignore this email.",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )
    if sent != 1:
        raise RuntimeError("Email was not accepted by the email backend.")


class SignupView(CreateView):
    form_class = TravellerSignupForm
    template_name = "registration/signup.html"
    extra_context = {"light_navigation": True}

    def form_valid(self, form):
        self.object = form.save(commit=False)
        self.object.is_active = False
        self.object.save()
        self.request.session[SIGNUP_PENDING_EMAIL_SESSION_KEY] = self.object.email
        try:
            send_signup_verification_email(self.object)
        except Exception:
            logger.exception("Unable to send signup verification email for user %s", self.object.pk)
            messages.warning(
                self.request,
                "Your account is created but still inactive. Use the resend form below when email delivery is available.",
            )
        else:
            messages.success(self.request, "Check your email and confirm your address to activate your account.")
        return redirect("signup_pending")


class SignupPendingView(TemplateView):
    template_name = "registration/signup_pending.html"
    extra_context = {"light_navigation": True}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        email = self.request.session.get(SIGNUP_PENDING_EMAIL_SESSION_KEY, "")
        context["pending_email"] = email
        context["resend_form"] = SignupResendForm(initial={"email": email})
        return context


class SignupResendForm(forms.Form):
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "Enter your email address"}),
    )


class ResendSignupVerificationView(FormView):
    template_name = "registration/signup_pending.html"
    form_class = SignupResendForm
    extra_context = {"light_navigation": True}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["resend_form"] = context["form"]
        return context

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        rate_key = "signup-verification-resend:" + signup_email_fingerprint(email)
        if cache.add(rate_key, True, 300):
            user = get_user_model().objects.filter(email__iexact=email, is_active=False).first()
            if user:
                try:
                    send_signup_verification_email(user)
                except Exception:
                    logger.exception("Unable to resend signup verification email for user %s", user.pk)
        messages.success(
            self.request,
            "If that email belongs to a pending account, a verification link will be sent.",
        )
        return redirect("signup_pending")


class VerifySignupEmailView(View):
    template_name = "registration/verify_signup_email.html"

    def get_user_for_token(self, token):
        try:
            data = signing.loads(
                token,
                salt=SIGNUP_EMAIL_SALT,
                max_age=settings.EMAIL_VERIFICATION_MAX_AGE,
            )
        except (signing.BadSignature, TypeError, ValueError):
            return None
        if not isinstance(data, dict) or not data.get("user_id") or not data.get("email"):
            return None
        user = get_user_model().objects.filter(pk=data["user_id"]).first()
        if not user or signup_email_fingerprint(user.email) != data["email"]:
            return None
        return user

    def get(self, request, token):
        user = self.get_user_for_token(token)
        return render(request, self.template_name, {
            "token": token,
            "valid_token": user is not None,
            "already_verified": bool(user and user.is_active),
            "light_navigation": True,
        })

    def post(self, request, token):
        user = self.get_user_for_token(token)
        if not user:
            return render(request, self.template_name, {
                "valid_token": False,
                "light_navigation": True,
            })
        if not user.is_active:
            user.is_active = True
            user.save(update_fields=["is_active", "modified"])
        return render(request, self.template_name, {
            "email_verified": True,
            "light_navigation": True,
        })
