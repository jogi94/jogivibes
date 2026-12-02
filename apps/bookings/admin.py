from django.contrib import admin

from apps.core.admin import TrackedModelAdminMixin
from apps.bookings.models import CapacityPool, TripSchedule


@admin.register(CapacityPool)
class CapacityPoolAdmin(TrackedModelAdminMixin, admin.ModelAdmin):
    list_display = ("name", "trip", "capacity")
    search_fields = ("name", "trip__name")
    autocomplete_fields = ("trip",)
    readonly_fields = ("created", "modified", "created_by", "modified_by")

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "trip", "capacity") if obj else fields


@admin.register(TripSchedule)
class TripScheduleAdmin(TrackedModelAdminMixin, admin.ModelAdmin):
    list_display = (
        "trip",
        "joining_point",
        "capacity_pool",
        "start_date",
        "end_date",
        "effective_capacity",
        "status",
        "modified",
    )
    list_filter = ("status", "start_date")
    search_fields = ("trip__name", "trip__slug", "trip__destination__name")
    autocomplete_fields = ("trip",)
    list_select_related = ("trip", "trip__destination", "capacity_pool")
    ordering = ("start_date",)
    readonly_fields = ("created", "modified", "created_by", "modified_by")

    fieldsets = (
        (
            "Schedule",
            {
                "fields": (
                    "trip",
                    "joining_point",
                    "start_date",
                    "end_date",
                    "status",
                )
            },
        ),
        (
            "Capacity",
            {
                "fields": ("capacity_pool", "capacity"),
                "description": (
                    "When a shared capacity pool is selected, its capacity is the "
                    "effective limit across all schedules in that pool; the individual "
                    "schedule capacity is ignored. Without a pool, the schedule's own "
                    "capacity applies. Pool and schedule capacity cannot be edited here "
                    "after creation."
                ),
            },
        ),
        (
            "Audit",
            {
                "fields": (
                    "created",
                    "modified",
                    "created_by",
                    "modified_by",
                ),
                "classes": ("collapse",),
            },
        ),
    )

    @admin.display(description="Effective capacity")
    def effective_capacity(self, obj):
        if obj.capacity_pool_id:
            return f"{obj.capacity_pool.capacity} (shared)"
        return f"{obj.capacity} (individual)"

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))

        if obj:
            fields.extend(
                field
                for field in ("trip", "start_date", "end_date", "capacity", "capacity_pool")
                if field not in fields
            )

        return tuple(fields)
