from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic import TemplateView
from django.templatetags.static import static
from apps.trips.selectors import get_trip_categories
from apps.trips.models import Trip
from apps.trips.enums import TripStatus
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.utils import timezone
from django.urls import reverse
from urllib.parse import urlencode
from types import SimpleNamespace
from apps.bookings.enums import TripScheduleStatus
from apps.bookings.models import TripSchedule
from apps.trips.models import TripImage


class HomeView(TemplateView):
    template_name = "core/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        slides = list(get_trip_categories())
        artwork = {"pilgrimage": "pilgrim", "weekend-trips": "river"}
        for category in slides:
            scene = artwork.get(category.slug, "valley")
            category.carousel_image_url = category.image.url if category.image else static(f"core/art/{scene}.webp")
            category.carousel_url = f"{reverse('trips:list')}?{urlencode({'category': category.slug})}"
        context["carousel_categories"] = slides.copy()
        slides.append(SimpleNamespace(name="Events", description="Discover upcoming events and shared experiences.", carousel_image_url=static("core/art/river.webp"), carousel_url=reverse("events")))
        context["carousel_slides"] = slides
        context["featured_trips"] = Trip.objects.filter(status=TripStatus.PUBLISHED, is_event=False, is_featured=True).select_related("destination").prefetch_related(
            Prefetch("images", queryset=TripImage.objects.exclude(image="").order_by("-is_cover", "sort_order", "id"), to_attr="featured_images")
        )
        upcoming_schedules = TripSchedule.objects.filter(
            status__in=[TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE],
            end_date__gte=timezone.localdate(),
        ).order_by("start_date", "pk")
        public_schedules = TripSchedule.objects.filter(
            trip_id=OuterRef("pk"),
            status__in=[TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE],
        )
        context["upcoming_events"] = Trip.objects.filter(
            status=TripStatus.PUBLISHED, is_event=True,
        ).annotate(
            has_public_schedule=Exists(public_schedules),
            has_upcoming_schedule=Exists(public_schedules.filter(end_date__gte=timezone.localdate())),
        ).filter(
            Q(has_public_schedule=False) | Q(has_upcoming_schedule=True),
        ).select_related("destination").prefetch_related(
            Prefetch("images", queryset=TripImage.objects.exclude(image="").order_by(
                "-is_cover", "sort_order", "id"), to_attr="featured_images"),
            Prefetch("schedules", queryset=upcoming_schedules, to_attr="upcoming_schedules"),
        )
        context["river_trips"] = Trip.objects.filter(status=TripStatus.PUBLISHED,
                                                  destination__slug="haridwar-rishikesh").order_by("-name")
        context["light_navigation"] = not context["carousel_slides"]
        return context


class DashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "layouts/dashboard.html"

    def test_func(self):
        user = self.request.user
        return user.is_active and (user.is_staff or user.is_superuser)
