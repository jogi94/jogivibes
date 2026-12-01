from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic import TemplateView
from apps.trips.selectors import get_trip_categories


class HomeView(TemplateView):
    template_name = "core/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["carousel_slides"] = get_trip_categories()
        context["light_navigation"] = not context["carousel_slides"]
        return context


class DashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "layouts/dashboard.html"

    def test_func(self):
        user = self.request.user
        return user.is_active and (user.is_staff or user.is_superuser)
