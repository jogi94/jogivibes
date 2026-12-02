# Enquiry email verification

Staff submit an enquiry and the lead confirms the emailed link on any device. The lead does not need an account. The staff page checks the status automatically; enquiries remain saved if sending fails. Links expire after 24 hours by default, can be used once, and are invalidated by a new email or a changed contact address.

Local development can use Django's console backend. Set `DJANGO_PUBLIC_SITE_URL` to the local site origin (for example `http://127.0.0.1:8000`); the link printed in the console is only reachable from that computer unless a reachable development origin is configured.

For staging, configure the following environment variables or secrets in the staging service, using a verified sender from the chosen email provider:

```text
DJANGO_PUBLIC_SITE_URL=https://your-staging-host
DJANGO_EMAIL_HOST=your-smtp-host
DJANGO_EMAIL_PORT=587
DJANGO_EMAIL_HOST_USER=your-smtp-username
DJANGO_EMAIL_HOST_PASSWORD=your-smtp-password
DJANGO_EMAIL_USE_TLS=True
DJANGO_DEFAULT_FROM_EMAIL=verified-sender@example.com
```

The public origin must be HTTPS when debug is off and must match the actual staging host. Ensure Django's allowed hosts and CSRF trusted origins are configured for that host. Store the SMTP password in a secret manager, not in source control. Apply the migrations to the staging database before routing traffic to the new version. Verify delivery, confirmation on a separate device, status refresh, resend and an invalid or expired link after configuring the provider.
