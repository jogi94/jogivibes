"""Global preferences registered by the core application."""

from dynamic_preferences.preferences import Section
from dynamic_preferences.registries import global_preferences_registry
from dynamic_preferences.types import BooleanPreference


leads = Section("leads", verbose_name="Leads")


@global_preferences_registry.register
class AllowSuperuserLeadDeletion(BooleanPreference):
    section = leads
    name = "allow_superuser_lead_deletion"
    verbose_name = "Allow superuser lead deletion"
    help_text = (
        "When enabled, superusers can permanently delete leads and their related records."
    )
    default = False


@global_preferences_registry.register
class ShowActiveEvents(BooleanPreference):
    section = Section("website", verbose_name="Website")
    # Preserve the original key so existing disabled settings are respected.
    name = "hide_empty_events"
    verbose_name = "Show Events on the homepage and public menu"
    help_text = (
        "Disable to hide all event promotions. When enabled, show published events "
        "with ongoing or upcoming public departures, or no public dates yet."
    )
    default = True


@global_preferences_registry.register
class HomepageCallback(BooleanPreference):
    section = Section("website", verbose_name="Website")
    name = "homepage_callback"
    verbose_name = "Homepage enquiry popup"
    help_text = "Offer a callback 4 seconds after every homepage load."
    default = True
