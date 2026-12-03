from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic import TemplateView
from django.templatetags.static import static
from apps.trips.selectors import get_trip_categories
from apps.trips.models import Trip
from apps.trips.enums import TripStatus
from django.db.models import Prefetch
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
        context["carousel_slides"] = slides
        context["featured_trips"] = Trip.objects.filter(status=TripStatus.PUBLISHED, is_event=False).select_related("destination").prefetch_related(
            Prefetch("images", queryset=TripImage.objects.exclude(image="").order_by("-is_cover", "sort_order", "id"), to_attr="featured_images")
        )[:6]
        context["river_trips"] = Trip.objects.filter(status=TripStatus.PUBLISHED,
                                                  destination__slug="haridwar-rishikesh").order_by("-name")
        context["light_navigation"] = not context["carousel_slides"]
        return context


class DashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "layouts/dashboard.html"

    def test_func(self):
        user = self.request.user
        return user.is_active and (user.is_staff or user.is_superuser)
