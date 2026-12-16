from django.conf import settings
from django.http import Http404
from django.utils import timezone
from django.urls import Resolver404, resolve


class PublicEnquiryOnlyMiddleware:
    """Expose approved pages and assets to signed-out visitors."""

    public_paths = {
        "/leads/enquiry/",
        "/leads/enquiry/success/",
        "/accounts/login/",
        "/",
        "/trips/",
        "/events/",
        "/about/", "/seasonal-trips/", "/faq/", "/safety/", "/search/", "/accounts/signup/",
        "/contact/",
        "/leads/public-enquiry/",
        "/leads/public-enquiry/received/",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            settings.PUBLIC_ENQUIRY_ONLY
            and not request.user.is_authenticated
            and request.path not in self.public_paths
            and not request.path.startswith("/leads/enquiry/email/confirm/")
            and not request.path.startswith("/leads/payment-request/")
            and not request.path.startswith(settings.STATIC_URL)
        ):
            try:
                match = resolve(request.path_info)
                view = match.func
            except Resolver404:
                raise Http404("Page not found.")
            if match.view_name in {
                "trips:trip_detail", "trips:itinerary_download", "journal_post", "trip_media",
            }:
                return self.get_response(request)
            if not hasattr(view, "login_url"):
                raise Http404("Page not found.")

        return self.get_response(request)


class LeadTimezoneMiddleware:
    """Use Indian calendar days for CRM screens and homepage callbacks."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info.startswith(("/leads/", "/dashboard/", "/admin/leads/")) or (
            request.path_info == "/" and request.method == "POST"
        ):
            with timezone.override("Asia/Kolkata"):
                return self.get_response(request)
        return self.get_response(request)
