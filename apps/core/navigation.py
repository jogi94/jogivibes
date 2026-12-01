"""Menu definitions and visibility rules for public and dashboard navigation."""

from django.urls import reverse

from apps.trips.enums import Season, TripStatus
from apps.trips.models.trip import Trip, TripCategory


def published_categories():
    categories = TripCategory.objects.filter(trips__status=TripStatus.PUBLISHED).distinct().order_by("name")
    return [{"label": category.name, "url": "/#trips"} for category in categories]


def seasonal_categories():
    trips = Trip.objects.filter(status=TripStatus.PUBLISHED)
    seasons = (("Winter Holidays", Season.WINTER), ("Summer Holidays", Season.SUMMER))
    return [{"label": label, "url": "/#seasonal"} for label, season in seasons
            if trips.filter(seasons__contains=[season]).exists()]


MENUS = {
    "PUBLIC_MENU": (
        {
            "label": "Trips",
            "url_name": "trips:list",
            "submenu": published_categories
        },
        {
            "label": "Seasonal Trips",
            "url": "#",
            "submenu": seasonal_categories
        },
        {
            "label": "About",
            "url_name": "about"
        },
        {
            "label": "Safety",
            "url": "/#safety"
        },
        {
            "label": "FAQ",
            "url": "/#faq"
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
            "url": "#",
            "icon": "ti ti-mountain",
            "validators": (("permission", "trips.view_trip"),)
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


def get_menu(user, menu_name):
    result = []
    for entry in MENUS.get(menu_name, ()):
        if not all(allowed(user, rule) for rule in entry.get("validators", ())):
            continue
        item = dict(entry)
        item["url"] = reverse(item["url_name"]) if item.get("url_name") else item.get("url", "#")
        item["href"] = item["url"]
        if "submenu" in item:
            item["items"] = item["submenu"]()
        result.append(item)
    return result
