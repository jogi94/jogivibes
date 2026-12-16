"""Menu definitions and visibility rules for public and dashboard navigation."""

from django.urls import reverse

from apps.trips.enums import Season
from apps.trips.selectors import get_trip_categories, show_events


def published_categories():
    categories = get_trip_categories()
    return [{"label": category.name, "url": f"{reverse('trips:list')}?category={category.slug}"} for category in categories]


def seasonal_categories():
    return [{"label": label, "url": f"{reverse('seasonal')}?season={season}"}
            for season, label in Season.choices]



MENUS = {
    "PUBLIC_MENU": (
        {
            "label": "Trips",
            "url_name": "trips:list",
            "submenu": published_categories
        },
        {
            "label": "Seasonal Trips",
            "url_name": "seasonal",
            "submenu": seasonal_categories
        },
        {"label": "Events", "url_name": "events"},
        {
            "label": "About",
            "url_name": "about"
        },
        {
            "label": "Contact",
            "url_name": "contact"
        },
        {
            "label": "Dashboard",
            "url_name": "dashboard",
            "validators": ("staff_or_superuser",)
        },
    ),
    "DASHBOARD_MENU": (
        {
            "label": "Dashboard",
            "url_name": "dashboard",
            "icon": "ti ti-layout-dashboard",
            "validators": ("staff_or_superuser",)
        },
        {
            "label": "Trips",
            "url_name": "trips:manage",
            "icon": "ti ti-mountain",
            "validators": ("superuser",)
        },
        {
            "label": "Events",
            "url_name": "trips:event_manage",
            "icon": "ti ti-calendar-star",
            "validators": ("superuser",)
        },
        {
            "label": "Preferences",
            "url_name": "dashboard_preferences",
            "icon": "ti ti-adjustments",
            "validators": ("superuser",)
        },
        {
            "label": "Bookings",
            "url": "#",
            "icon": "ti ti-calendar-event",
            "validators": (("permission", "bookings.view_booking"),)
        },
        {
            "label": "Leads & CRM",
            "url_name": "leads:lead_list",
            "icon": "ti ti-users",
            "validators": ("staff_or_superuser",)
        },
        {
            "label": "Payments",
            "url": "#",
            "icon": "ti ti-wallet",
            "validators": (("permission", "bookings.view_payment"),)
        },
        {
            "label": "View Website",
            "url_name": "home",
            "icon": "ti ti-world",
            "validators": ("staff_or_superuser",)
        },
    ),
}


def allowed(user, validator):
    if validator == "authenticated":
        return user.is_authenticated and user.is_active
    if validator == "superuser":
        return user.is_authenticated and user.is_active and user.is_superuser
    if validator == "staff_or_superuser":
        return user.is_authenticated and user.is_active and (user.is_staff or user.is_superuser)
    if isinstance(validator, tuple) and len(validator) == 2 and validator[0] == "permission":
        return user.is_authenticated and user.is_active and user.has_perm(validator[1])
    raise ValueError(f"Unknown menu validator: {validator!r}")


def get_menu(request, menu_name):
    user = request.user
    result = []
    for entry in MENUS.get(menu_name, ()):
        if entry.get("url_name") == "events" and not show_events(request):
            continue
        if not all(allowed(user, rule) for rule in entry.get("validators", ())):
            continue
        item = dict(entry)
        item["url"] = reverse(item["url_name"]) if item.get("url_name") else item.get("url", "#")
        item["href"] = item["url"]
        if "submenu" in item:
            item["items"] = item["submenu"]()
        result.append(item)
    return result
