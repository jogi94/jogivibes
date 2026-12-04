from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.bookings.models import TripSchedule
from apps.leads.email_verification import email_fingerprint
from apps.leads.models import Lead
from apps.leads.selectors import enquiry_schedules_for_trip
from apps.trips.itineraries import DayForms, DepartureForm, itinerary_days, render_pdf
from apps.trips.models import Itinerary, Trip


def require_staff(user):
    if not (user.is_staff or user.is_superuser):
        raise PermissionDenied


@login_required
@permission_required("trips.view_trip", raise_exception=True)
def manage_trips(request):
    require_staff(request.user)
    return render(request, "trips/manage.html", {"trips": Trip.objects.all()})


@login_required
@permission_required("trips.change_trip", raise_exception=True)
@transaction.atomic
def edit_itinerary(request, slug):
    require_staff(request.user)
    trips = Trip.objects.select_for_update() if request.method == "POST" else Trip.objects.all()
    trip = get_object_or_404(trips, slug=slug)
    route = Itinerary.objects.filter(trip=trip).first() or Itinerary(trip=trip)
    forms = DayForms(request.POST if request.method == "POST" else None, initial=route.draft_days)
    preview = None
    schedule = None
    if request.method == "POST" and forms.is_valid():
        days = forms.days()
        action = request.POST.get("action")
        if action == "preview":
            selected = request.POST.get("schedule", "")
            if not selected.isascii() or not selected.isdigit() or len(selected) > 18:
                raise Http404
            schedule = get_object_or_404(trip.schedules, pk=selected)
            preview = itinerary_days(days, schedule)
        elif action in ("save", "publish") and (days or action == "save"):
            route.draft_days = days
            if action == "publish":
                route.published_days = days
            if not route.pk:
                route.created_by = request.user
            route.modified_by = request.user
            route.save()
            messages.success(request, "Itinerary published." if action == "publish" else "Draft saved.")
            return redirect("trips:itinerary_edit", slug=slug)
        else:
            messages.error(request, "Add at least one day before publishing.")
    return render(request, "trips/itinerary_edit.html", {
        "trip": trip, "forms": forms, "schedules": trip.schedules.all(),
        "preview": preview, "schedule": schedule, "published": bool(route.published_days),
    })


@login_required
def departure(request, slug, pk=None):
    require_staff(request.user)
    permission = "bookings.change_tripschedule" if pk else "bookings.add_tripschedule"
    if not request.user.has_perm(permission):
        raise PermissionDenied
    trip = get_object_or_404(Trip, slug=slug)
    instance = get_object_or_404(trip.schedules, pk=pk) if pk else TripSchedule(trip=trip)
    form = DepartureForm(request.POST if request.method == "POST" else None, instance=instance)
    if request.method == "POST" and form.is_valid():
        instance.modified_by = request.user
        if not pk:
            instance.created_by = request.user
        form.save()
        return redirect("trips:itinerary_edit", slug=slug) if request.user.has_perm("trips.change_trip") else redirect("dashboard")
    return render(request, "trips/departure_form.html", {"form": form, "trip": trip})


def verified_itinerary_lead(request, trip_id=None):
    grants = {request.session.get("itinerary_verified_lead"): request.session.get("itinerary_verified_email"),
              request.session.get("website_enquiry_lead_id"): request.session.get("website_enquiry_email_fingerprint")}
    grants.pop(None, None)
    leads = Lead.objects.select_related("contact", "trip", "trip__itinerary").filter(
        pk__in=grants, source="WEBSITE", email_verified=True, verified_email=F("contact__email"),
        trip__status="published",
    ).exclude(verified_email="")
    if trip_id is not None:
        leads = leads.filter(trip_id=trip_id)
    for lead in leads:
        if (email_fingerprint(lead.verified_email) == grants[lead.pk]
                and getattr(lead.trip, "itinerary", None) and lead.trip.itinerary.published_days):
            return lead
    return None


@require_safe
@never_cache
def download_itinerary(request, slug):
    trip = get_object_or_404(Trip, slug=slug, status="published")
    lead = verified_itinerary_lead(request, trip.pk)
    if not lead:
        raise PermissionDenied("Verify your trip enquiry email to download the itinerary.")
    schedules = enquiry_schedules_for_trip(trip.pk)
    selected = request.GET.get("schedule")
    if selected is None:
        return render(request, "trips/download.html", {"trip": trip, "schedules": schedules, "lead": lead})
    if not selected.isascii() or not selected.isdigit() or len(selected) > 18:
        raise Http404
    schedule = get_object_or_404(schedules, pk=selected)
    days = itinerary_days(lead.trip.itinerary.published_days, schedule)
    if not days:
        return render(request, "trips/download.html", {"trip": trip, "schedules": schedules, "lead": lead,
                                                       "unavailable": True})
    return render_pdf(trip, schedule, days)
