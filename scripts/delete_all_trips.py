"""Delete trip-related development data. Run from the project root with Poetry."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.conf import settings
from django.db import connections, transaction
from apps.bookings.models import (
    Booking, BookingHold, BookingTraveler, Cancellation, CancellationPolicy,
    CancellationPolicyRule, CapacityOverride, Payment, Refund, TripSchedule,
    WaitlistEntry, WaitlistOffer,
)
from apps.leads.models import Lead, LeadInteraction, LeadPhoneOTP, LeadStatusHistory
from apps.trips.models.itinerary import Itinerary
from apps.trips.models.package import Package
from apps.trips.models.package_item import PackageItem
from apps.trips.models.pricing import Pricing
from apps.trips.models.schedule_package import SchedulePackage
from apps.trips.models.trip import Trip, TripCategory
from apps.trips.models.trip_image import TripImage


def main():
    database = settings.DATABASES["default"]
    if database["ENGINE"] != "django.db.backends.postgresql" or database.get("HOST") not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Refusing: default database must be PostgreSQL on an explicit loopback host.")

    with connections["default"].cursor() as cursor:
        cursor.execute("SELECT current_database(), inet_server_addr()::text, inet_server_port()")
        db_name, address, port = cursor.fetchone()
    if address not in {"127.0.0.1/32", "::1/128", "127.0.0.1", "::1"}:
        raise SystemExit("Refusing: the database server is not a loopback address.")

    # Delete dependants first. Django still enforces any unlisted PROTECT relations.
    models = (
        Refund, Cancellation, Payment, BookingTraveler, Booking,
        WaitlistOffer, WaitlistEntry, BookingHold, CapacityOverride,
        CancellationPolicyRule, CancellationPolicy, LeadInteraction,
        LeadStatusHistory, LeadPhoneOTP, Lead, Pricing, SchedulePackage,
        PackageItem, Package, Itinerary, TripImage, TripSchedule, Trip, TripCategory,
    )
    print(f"Database: {db_name} at {address}:{port}")
    print("This permanently deletes ALL trips, categories and listed related records.")
    print("Users, contacts, destinations, travelers and campaigns are retained.")
    for model in models:
        print(f"  {model._meta.label}: {model.objects.count()}")
    print("A local address alone cannot prove that a database is safe: a proxy may forward it elsewhere.")
    expected = f"DELETE ALL TRIPS FROM {db_name}"
    if input(f"Type {expected} to confirm: ") != expected:
        print("Cancelled. Nothing deleted.")
        return

    with transaction.atomic():
        for model in models:
            model.objects.all().delete()
    print("Cleanup complete.")


if __name__ == "__main__":
    main()
