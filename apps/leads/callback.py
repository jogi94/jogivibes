from datetime import timedelta

from django import forms
from django.core.cache import cache
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from dynamic_preferences.registries import global_preferences_registry

from apps.leads.models import Contact, Lead
from apps.leads.utils import normalize_phone_number
from apps.trips.enums import TripStatus
from apps.trips.models import Trip


def callback_enabled():
    return global_preferences_registry.manager()["website__homepage_callback"]


def trip_kind(trip):
    name = trip.category.name.casefold() if trip.category_id else ""
    if name == "trekking adventures":
        return "trek"
    if name in {"pilgrimage", "spiritual yatra", "spiritual yatras", "yatra"}:
        return "yatra"
    return "trip"


def callback_trips():
    return Trip.objects.filter(status=TripStatus.PUBLISHED, is_event=False).select_related("category")


def callback_options():
    return [{"id": trip.pk, "name": trip.name, "kind": trip_kind(trip)} for trip in callback_trips()]


class CallbackForm(forms.Form):
    full_name = forms.CharField(max_length=100, min_length=2, label="Name")
    phone_number = forms.CharField(max_length=30)
    kind = forms.ChoiceField(choices=[("trek", "Trek"), ("trip", "Trip"), ("yatra", "Yatra"), ("unsure", "Not sure")])
    trip = forms.ModelChoiceField(queryset=callback_trips(), required=False)

    def clean_phone_number(self):
        return normalize_phone_number(self.cleaned_data["phone_number"])

    def clean(self):
        data = super().clean()
        trip = data.get("trip")
        if data.get("kind") == "unsure":
            data["trip"] = None
        elif not trip or trip_kind(trip) != data.get("kind"):
            self.add_error("trip", "Please choose an available destination.")
        return data


@transaction.atomic
def save_callback(data):
    contact, created = Contact.objects.select_for_update().get_or_create(
        phone_number=data["phone_number"], defaults={"full_name": data["full_name"]}
    )
    requests = Lead.objects.filter(contact=contact, source="HOMEPAGE_POPUP")
    if requests.filter(trip=data["trip"], created__gte=timezone.now() - timedelta(minutes=10)).exists():
        return
    requests.create(
        contact=contact, source="HOMEPAGE_POPUP", trip=data["trip"],
        next_follow_up_action="Call back", next_follow_up_date=timezone.localdate(),
        notes=f"Callback requested by {data['full_name']}. Interest: {data['kind']}.",
    )
    return contact.pk if created else None


def submit_callback(request):
    if not callback_enabled():
        return JsonResponse({"error": "Callbacks are unavailable. Please use Send an enquiry."}, status=403)
    if request.POST.get("website"):
        return JsonResponse({"ok": True})
    form = CallbackForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": next(iter(form.errors.values()))[0]}, status=400)
    key = "callback-rate:" + request.META.get("REMOTE_ADDR", "unknown")
    if not cache.add(key, 1, timeout=60) and cache.incr(key) > 5:
        return JsonResponse({"error": "Please wait a minute before trying again."}, status=429)
    new_contact_id = save_callback(form.cleaned_data)
    if new_contact_id:
        request.session["new_callback_contact"] = new_contact_id
    return JsonResponse({"ok": True})
