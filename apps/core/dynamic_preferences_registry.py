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
