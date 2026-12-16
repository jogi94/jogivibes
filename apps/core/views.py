from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic import TemplateView
from django.templatetags.static import static
from apps.trips.selectors import get_trip_categories, get_upcoming_events, show_events
from apps.trips.models import Trip
from apps.trips.enums import TripStatus
from django.db.models import Prefetch
from apps.leads.dashboard import dashboard_data
from django.utils import timezone
from django.urls import reverse
from urllib.parse import urlencode
from apps.trips.models.trip import TripCategory
from apps.bookings.enums import TripScheduleStatus
from apps.bookings.models import TripSchedule
from apps.trips.models import TripImage
from apps.leads.callback import callback_enabled, callback_options, submit_callback


class HomeView(TemplateView):
    template_name = "core/home.html"

    def post(self, request, *args, **kwargs):
        return submit_callback(request)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["callback_enabled"] = callback_enabled()
        if context["callback_enabled"]:
            context["callback_options"] = callback_options()
        slides = list(get_trip_categories())
        gallery = slides[:6]
        context["show_events"] = show_events(self.request)
        if context["show_events"]:
            events = TripCategory.objects.filter(slug="events").first()
            if events:
                slides.insert(0, events)
                gallery.append(events)
        artwork = {"pilgrimage": "pilgrim", "weekend-trips": "river", "events": "river"}
        for category in slides:
            scene = artwork.get(category.slug, "valley")
            category.carousel_image_url = category.image.url if category.image else static(f"core/art/{scene}.webp")
            category.carousel_url = (
                reverse("events") if category.slug == "events"
                else f"{reverse('trips:list')}?{urlencode({'category': category.slug})}"
            )
        context["carousel_categories"] = gallery
        context["carousel_slides"] = slides
        public_trips = Trip.objects.filter(status=TripStatus.PUBLISHED, is_event=False).select_related("destination").prefetch_related(
            Prefetch("images", queryset=TripImage.objects.exclude(image="").order_by("-is_cover", "sort_order", "id"), to_attr="featured_images")
        )
        context["featured_trips"] = public_trips.filter(is_featured=True).reverse()
        trekking = next((category for category in slides
                         if category.name.casefold() == "trekking adventures"), None)
        if trekking:
            context["trek_category"] = trekking
            context["treks"] = public_trips.filter(category=trekking)
        upcoming_schedules = TripSchedule.objects.filter(
            status__in=[TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE],
            end_date__gte=timezone.localdate(),
        ).order_by("start_date", "pk")
        events = get_upcoming_events() if context["show_events"] else Trip.objects.none()
        context["upcoming_events"] = events.select_related("destination").prefetch_related(
            Prefetch("images", queryset=TripImage.objects.exclude(image="").order_by(
                "-is_cover", "sort_order", "id"), to_attr="featured_images"),
            Prefetch("schedules", queryset=upcoming_schedules, to_attr="upcoming_schedules"),
        )
        river_trips = Trip.objects.filter(
            status=TripStatus.PUBLISHED, destination__slug="haridwar-rishikesh"
        )
        context["show_kumbh"] = events.filter(slug="haridwar-kumbh-mela-february-2027").exists()
        context["river_trips"] = (
            river_trips.filter(is_event=False) | river_trips.filter(pk__in=events)
        ).order_by("-name")
        context["light_navigation"] = not context["carousel_slides"]
        return context


class DashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "core/dashboard.html"

    def test_func(self):
        user = self.request.user
        return user.is_active and (user.is_staff or user.is_superuser)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(dashboard_data(self.request.user, self.request.GET.get("days")))
        return context
