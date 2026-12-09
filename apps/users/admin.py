
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
import phonenumbers
from phonenumbers.geocoder import LOCALE_DATA

from apps.leads.utils import normalize_phone_number
from .models import CustomUser


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    model = CustomUser

    ordering = ("-created",)
    list_display = (
        "phone_number_display",
        "phone_country",
        "email",
        "first_name",
        "last_name",
        "username",
        "phone_verified",
        "is_active",
        "is_staff",
        "is_superuser",
    )

    list_filter = (
        "phone_verified",
        "is_active",
        "is_staff",
        "is_superuser",
        "groups",
    )

    search_fields = (
        "phone_number",
        "email",
        "first_name",
        "last_name",
        "username",
    )

    fieldsets = (
        (None, {"fields": ("phone_number", "phone_country", "email", "password")}),
        (
            _("Personal information"),
            {
                "fields": (
                    "first_name",
                    "last_name",
                    "username",
                    "phone_verified",
                )
            },
        ),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (
            _("Important dates"),
            {"fields": ("last_login", "created", "modified")},
        ),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "phone_number",
                    "email",
                    "first_name",
                    "last_name",
                    "username",
                    "password1",
                    "password2",
                    "is_active",
                    "is_staff",
                    "is_superuser",
                ),
            },
        ),
    )
    readonly_fields = ("last_login", "created", "modified", "phone_country")

    @admin.display(description="Phone country")
    def phone_country(self, obj):
        try:
            region = phonenumbers.region_code_for_number(
                phonenumbers.parse(obj.phone_number, None if obj.phone_number.startswith("+") else "IN")
            )
        except phonenumbers.NumberParseException:
            return "Unknown"
        if not region:
            return "Unknown"

        name = LOCALE_DATA.get(region, {}).get("en", region)
        while name.startswith("*"):
            name = LOCALE_DATA.get(region, {}).get(name[1:], "")
        return name or region

    @admin.display(description="Phone number")
    def phone_number_display(self, obj):
        try:
            return normalize_phone_number(obj.phone_number)
        except ValidationError:
            return obj.phone_number
