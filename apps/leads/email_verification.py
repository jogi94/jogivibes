"""Issue and redeem email verification links for enquiries."""
import hashlib
import secrets
from urllib.parse import urlsplit

from django.conf import settings
from django.core import signing
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import send_mail
from django.urls import reverse

from apps.leads.models import Lead


SALT = "leads.email-verification"


def email_fingerprint(email):
    return hashlib.sha256(email.casefold().encode()).hexdigest()


def send_verification_email(lead):
    origin = settings.PUBLIC_SITE_URL
    parts = urlsplit(origin)
    if parts.scheme not in {"http", "https"} or not parts.netloc or parts.path or parts.query or parts.fragment:
        raise ImproperlyConfigured("DJANGO_PUBLIC_SITE_URL must be an absolute site origin.")
    if not settings.DEBUG and parts.scheme != "https":
        raise ImproperlyConfigured("DJANGO_PUBLIC_SITE_URL must use HTTPS outside debug mode.")
    recipient = lead.contact.email
    pending_lead = Lead.objects.filter(pk=lead.pk, contact__email=recipient, email_verified=False)
    previous_digest = pending_lead.values_list("email_verification_token", flat=True).first()
    if not recipient or previous_digest is None:
        return

    secret = secrets.token_urlsafe(32)
    digest = hashlib.sha256(secret.encode()).hexdigest()
    token = signing.dumps({
        "lead": lead.pk,
        "secret": secret,
        "recipient": email_fingerprint(recipient),
    }, salt=SALT, compress=True)
    link = origin + reverse("leads:confirm_email", kwargs={"token": token})
    if not pending_lead.filter(email_verification_token=previous_digest).update(email_verification_token=digest):
        return
    try:
        sent = send_mail(
            "Verify your Jogi Vibes enquiry email",
            f"Open this link and select Verify email to confirm your Jogi Vibes enquiry email address:\n\n{link}\n\nIf you did not request this, ignore this email.",
            settings.DEFAULT_FROM_EMAIL,
            [recipient],
            fail_silently=False,
        )
        if sent != 1:
            raise RuntimeError("Email was not accepted by the email backend.")
    except Exception:
        pending_lead.filter(email_verification_token=digest).update(email_verification_token=previous_digest)
        raise


def verify_email_token(token):
    try:
        data = signing.loads(token, salt=SALT, max_age=settings.EMAIL_VERIFICATION_MAX_AGE)
        if not isinstance(data, dict) or not isinstance(data.get("secret"), str):
            return False
        digest = hashlib.sha256(data["secret"].encode()).hexdigest()
        lead = Lead.objects.select_related("contact").filter(pk=data["lead"], email_verification_token=digest).first()
        if not lead:
            return False
        email = lead.contact.email
        if "recipient" in data and data["recipient"] != email_fingerprint(email):
            return False
        updated = Lead.objects.filter(
            pk=data["lead"], contact__email=email, email_verification_token=digest,
            email_verified=False,
        ).update(email_verified=True, verified_email=email, email_verification_token="")
        return lead if updated else False
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return False
