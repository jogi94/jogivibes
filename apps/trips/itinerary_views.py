from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.db.models import F
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.bookings.models import TripSchedule
from apps.leads.email_verification import email_fingerprint
from apps.leads.models import Lead
from apps.leads.selectors import enquiry_schedules_for_trip
from apps.trips.itineraries import (
    DayForms,
    DepartureForm,
    ItineraryPdfForm,
    itinerary_days,
    render_pdf,
)
from apps.trips.models import Itinerary, Trip


def require_staff(user):
    if not (user.is_staff or user.is_superuser):
        raise PermissionDenied


@login_required
@permission_required("trips.view_trip", raise_exception=True)
def manage_trips(request):
    require_staff(request.user)
    return render(request, "trips/manage.html", {"trips": Trip.objects.filter(is_event=False)})


@login_required
@permission_required("trips.view_trip", raise_exception=True)
def manage_events(request):
    require_staff(request.user)
    return render(request, "trips/manage.html", {
        "trips": Trip.objects.filter(is_event=True),
        "is_event_page": True,
    })


@login_required
@permission_required("trips.change_trip", raise_exception=True)
@transaction.atomic
def edit_itinerary(request, slug):
    require_staff(request.user)
    trips = Trip.objects.select_for_update() if request.method == "POST" else Trip.objects.all()
    trip = get_object_or_404(trips, slug=slug)
    route = Itinerary.objects.filter(trip=trip).first() or Itinerary(trip=trip)
    saving_pdf = request.method == "POST" and request.POST.get("action") == "save_pdf"
    forms = DayForms(
        request.POST if request.method == "POST" and not saving_pdf else None,
        initial=route.draft_days,
    )
    pdf_form = ItineraryPdfForm(
        request.POST if saving_pdf else None,
        request.FILES if saving_pdf else None,
    )
    preview = None
    schedule = None
    if saving_pdf and pdf_form.is_valid():
        previous_pdf = route.itinerary_pdf.name if route.itinerary_pdf else ""
        upload = pdf_form.cleaned_data.get("itinerary_pdf")
        if upload:
            route.itinerary_pdf = upload
        elif pdf_form.cleaned_data.get("remove_pdf"):
            route.itinerary_pdf = ""

        if route.itinerary_pdf or route.pk:
            if not route.pk:
                route.created_by = request.user
            route.modified_by = request.user
            route.save()
            new_pdf = route.itinerary_pdf.name if route.itinerary_pdf else ""
            if previous_pdf and previous_pdf != new_pdf:
                storage = route._meta.get_field("itinerary_pdf").storage
                transaction.on_commit(
                    lambda storage=storage, name=previous_pdf: storage.delete(name)
                )
            messages.success(
                request,
                "Itinerary PDF uploaded. It will be used for verified downloads until removed."
                if upload else "Uploaded itinerary PDF removed.",
            )
        else:
            messages.info(request, "There is no uploaded itinerary PDF to remove.")
        return redirect("trips:itinerary_edit", slug=slug)

    if request.method == "POST" and not saving_pdf and forms.is_valid():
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
        "itinerary": route, "pdf_form": pdf_form,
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



@login_required
@permission_required("bookings.delete_tripschedule", raise_exception=True)
def delete_departure(request, slug, pk):
    require_staff(request.user)
    trip = get_object_or_404(Trip, slug=slug)
    schedule = get_object_or_404(trip.schedules, pk=pk)
    if request.method not in ("GET", "POST"):
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(["GET", "POST"])
    error = ""
    if request.method == "POST":
        try:
            with transaction.atomic():
                schedule = get_object_or_404(trip.schedules.select_for_update(), pk=pk)
                if schedule.preferred_leads.exists():
                    error = "This departure is linked to enquiries and cannot be deleted."
                else:
                    schedule.delete()
        except ProtectedError:
            error = "This departure has linked bookings or other records and cannot be deleted."
        if not error:
            messages.success(request, "Departure deleted.")
            if request.headers.get("X-Up-Target"):
                response = HttpResponse("")
                response["X-Up-Accept-Layer"] = "null"
                return response
            return redirect("trips:itinerary_edit", slug=slug)
    return render(request, "trips/departure_confirm_delete.html", {
        "trip": trip, "departure": schedule, "error": error,
    })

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
        itinerary = getattr(lead.trip, "itinerary", None)
        if (email_fingerprint(lead.verified_email) == grants[lead.pk]
                and itinerary and (itinerary.itinerary_pdf or itinerary.published_days)):
            return lead
    return None


def itinerary_download_links(lead):
    """Return the gated download page and a direct URL when the selection is known."""
    download_url = reverse("trips:itinerary_download", kwargs={"slug": lead.trip.slug})
    itinerary = getattr(lead.trip, "itinerary", None)
    if itinerary and itinerary.itinerary_pdf:
        return download_url, download_url

    schedule = enquiry_schedules_for_trip(lead.trip_id).filter(
        pk=lead.preferred_schedule_id
    ).first() if lead.preferred_schedule_id else None
    if itinerary and itinerary.published_days and schedule:
        if itinerary_days(itinerary.published_days, schedule):
            direct_url = f"{download_url}?schedule={schedule.pk}"
            return direct_url, direct_url
    return download_url, ""


@require_safe
@never_cache
def download_itinerary(request, slug):
    trip = get_object_or_404(Trip, slug=slug, status="published")
    lead = verified_itinerary_lead(request, trip.pk)
    if not lead:
        raise PermissionDenied("Verify your trip enquiry email to download the itinerary.")
    itinerary = lead.trip.itinerary
    if itinerary.itinerary_pdf:
        try:
            uploaded_pdf = itinerary.itinerary_pdf.open("rb")
        except (FileNotFoundError, OSError):
            raise Http404("The uploaded itinerary PDF is unavailable.")
        return FileResponse(
            uploaded_pdf,
            as_attachment=True,
            filename=f"{trip.slug}-itinerary.pdf",
            content_type="application/pdf",
        )

    schedules = enquiry_schedules_for_trip(trip.pk)
    selected = request.GET.get("schedule")
    if selected is None and lead.preferred_schedule_id and schedules.filter(
        pk=lead.preferred_schedule_id
    ).exists():
        selected = str(lead.preferred_schedule_id)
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
