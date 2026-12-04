"""Dashboard views for registered global preferences."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.http import Http404
from django.shortcuts import redirect, render
from django.views import View
from dynamic_preferences.registries import global_preferences_registry
from dynamic_preferences.types import BooleanPreference


def registered_boolean_preferences():
    return [
        preference
        for preference in global_preferences_registry.preferences()
        if isinstance(preference, BooleanPreference)
    ]


class DashboardPreferencesView(LoginRequiredMixin, UserPassesTestMixin, View):
    template_name = "core/preferences.html"

    def test_func(self):
        user = self.request.user
        return user.is_active and user.is_superuser

    def get(self, request):
        manager = global_preferences_registry.manager()
        preferences = [
            {
                "identifier": preference.identifier(),
                "name": (
                    getattr(preference, "verbose_name", "")
                    or preference.name.replace("_", " ").title()
                ),
                "section": (
                    getattr(preference.section, "verbose_name", "")
                    or preference.section.name
                    or "General"
                ),
                "help_text": getattr(preference, "help_text", ""),
                "enabled": manager[preference.identifier()],
            }
            for preference in registered_boolean_preferences()
        ]
        return render(request, self.template_name, {"preferences": preferences})

    def post(self, request):
        identifier = request.POST.get("preference", "")
        preference = next(
            (
                item
                for item in registered_boolean_preferences()
                if item.identifier() == identifier
            ),
            None,
        )
        if preference is None:
            raise Http404

        enabled = request.POST.get("enabled")
        if enabled not in {"true", "false"}:
            raise Http404

        global_preferences_registry.manager()[identifier] = enabled == "true"
        state = "enabled" if enabled == "true" else "disabled"
        preference_name = (
            getattr(preference, "verbose_name", "")
            or preference.name.replace("_", " ").title()
        )
        messages.success(request, f"{preference_name} {state}.")
        return redirect("dashboard_preferences")
