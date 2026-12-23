from django.forms import HiddenInput
from django.views.generic.detail import SingleObjectMixin
from apps.leads.forms import KumbhEnquiryForm, WebsiteEnquiryForm
from apps.leads.views import WebsiteEnquiryView
from django.urls import reverse_lazy
from django.views.generic import (
    ListView,
    CreateView,
    UpdateView,
    DeleteView,
)
from django.db.models import Max, Prefetch, Q
from django.utils import timezone
from apps.core.journal import POSTS
from apps.bookings.enums import TripScheduleStatus
from apps.trips.enums import PricingType, Season
from apps.trips.selectors import get_trip_categories
from apps.trips.forms import TripForm
from apps.trips.models import Pricing, Trip
from apps.trips.enums import TripStatus
from apps.trips.models.trip_image import TripImage
from apps.core.mixins import PermissionRequiredMixin
from apps.trips.itinerary_views import itinerary_download_links, verified_itinerary_lead


class TripListView(ListView):
    model = Trip
    template_name = "trips/trip_list.html"
    context_object_name = "trips"

    page = "trips"

    def get_queryset(self):
        params = self.request.GET
        trips = Trip.objects.filter(status=TripStatus.PUBLISHED).select_related(
            "category", "destination"
        ).prefetch_related(Prefetch("images", queryset=TripImage.objects.exclude(
            image=""
        ).order_by("-is_cover", "sort_order", "id"), to_attr="cover_images"))
        query = params.get("q", "").strip()
        if query:
            trips = trips.filter(Q(name__icontains=query) | Q(description__icontains=query)
                                 | Q(destination__name__icontains=query) | Q(category__name__icontains=query))
        if params.get("category"):
            trips = trips.filter(category__slug=params["category"])
        season = params.get("season")
        months = {"winter": [12, 1, 2], "spring": [3, 4], "summer": [5, 6],
                  "monsoon": [7, 8, 9], "autumn": [10, 11]}
        if season in months:
            trips = trips.filter(Q(seasons__contains=[season]) | Q(
                schedules__status="published", schedules__start_date__month__in=months[season]
            )).distinct()
        if self.page == "search" and params.get("type") == "posts":
            return trips.none()
        if self.page == "events" or (self.page == "search" and params.get("type") == "events"):
            return trips.filter(is_event=True)
        if self.page != "search" or params.get("type") == "trips":
            return trips.filter(is_event=False)
        return trips

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        query = params.get("q", "").strip().casefold()
        posts = {}
        if self.page == "search" and params.get("type") not in {"trips", "events"} and not (
            params.get("category") or params.get("season")
        ):
            posts = {slug: post for slug, post in POSTS.items() if query in " ".join(
                [post["title"], post["summary"], *post["paragraphs"]]
            ).casefold()}
        trips = list(context.get("trips", []))
        trip_ids = [trip.pk for trip in trips]
        now = timezone.now()
        offers = Pricing.objects.filter(
            schedule_package__trip_schedule__trip_id__in=trip_ids,
            schedule_package__trip_schedule__status__in=(
                TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE,
            ),
            schedule_package__trip_schedule__start_date__gte=timezone.localdate(),
            schedule_package__is_available=True,
            schedule_package__retired_at__isnull=True,
            schedule_package__package__is_active=True,
            schedule_package__package__retired_at__isnull=True,
            pricing_type=PricingType.STANDARD,
            is_active=True,
            retired_at__isnull=True,
            effective_from__lte=now,
        ).filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now)).values(
            "schedule_package__trip_schedule__trip_id",
            "amount",
            "currency",
        )
        offers_by_trip = {}
        for offer in offers:
            offers_by_trip.setdefault(offer["schedule_package__trip_schedule__trip_id"], []).append(offer)
        for trip in trips:
            trip_offers = offers_by_trip.get(trip.pk, [])
            inr_offers = [offer for offer in trip_offers if offer["currency"] == "INR"]
            currencies = {offer["currency"] for offer in trip_offers}
            comparable_offers = inr_offers or (trip_offers if len(currencies) == 1 else [])
            if comparable_offers:
                lowest_offer = min(comparable_offers, key=lambda offer: offer["amount"])
                trip.card_price = lowest_offer["amount"]
                trip.card_currency = lowest_offer["currency"]
        context["trips"] = trips
        context.update({"light_navigation": True, "page": self.page, "posts": posts,
                        "seasons": Season.choices, "categories": get_trip_categories()})
        return context


class TripDetailView(SingleObjectMixin, WebsiteEnquiryView):
    model = Trip
    form_class = WebsiteEnquiryForm
    template_name = "trips/trip_detail.html"
    context_object_name = "trip"
    slug_field = "slug"
    slug_url_kwarg = "slug"

    def dispatch(self, request, *args, **kwargs):
        self.object = self.get_object()
        return super().dispatch(request, *args, **kwargs)

    def get_form_class(self):
        if self.object.is_event and self.object.slug == "haridwar-kumbh-mela-february-2027":
            return KumbhEnquiryForm
        return super().get_form_class()

    def get_initial(self):
        return {**super().get_initial(), "trip": self.object.pk}

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if self.request.method == "POST":
            kwargs["data"] = self.request.POST.copy()
            kwargs["data"]["trip"] = str(self.object.pk)
        return kwargs

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["trip"].widget = HiddenInput()
        return form

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        itinerary = getattr(self.object, "itinerary", None)
        if not self.object.is_event:
            context["departure_points"] = sorted({
                schedule["joining_point"] for schedule in context["departure_schedules"]
                if schedule["trip_id"] == self.object.pk and schedule["joining_point"]
            })
            trip_departures = [
                schedule for schedule in context["departure_schedules"]
                if schedule["trip_id"] == self.object.pk and schedule["joining_point"]
            ]
            if self.object.slug == "annapurna-base-camp":
                departure_order = {"pokhara": 0, "delhi": 1, "gorakhpur": 2}
                trip_departures = [
                    schedule for schedule in trip_departures
                    if schedule["joining_point"].strip().casefold() in departure_order
                ]
                trip_departures.sort(key=lambda schedule: (
                    departure_order[schedule["joining_point"].strip().casefold()],
                    schedule["date"],
                ))
            context["trip_departures"] = trip_departures
            context["public_route_days"] = [
                {key: str(day.get(key, "")).replace("{city}", "your departure city").replace("{date}", "your travel date")
                 for key in ("title", "description")}
                for day in (itinerary.published_days if itinerary else [])
            ]
            packages = self.object.packages.filter(
                is_active=True, retired_at__isnull=True
            ).prefetch_related("items")
            context["detail_packages"] = [
                {"name": package.name, "description": package.description,
                 "included": [item for item in package.items.all() if item.is_included],
                 "excluded": [item for item in package.items.all() if not item.is_included]}
                for package in packages if package.items.all()
            ]
            related_trips = list(Trip.objects.filter(
                status=TripStatus.PUBLISHED, is_event=False
            ).exclude(pk=self.object.pk).select_related("destination", "category").prefetch_related(
                Prefetch("images", queryset=TripImage.objects.exclude(image="").order_by(
                    "-is_cover", "sort_order", "id"), to_attr="cover_images")
            )[:3])
            related_ids = [related.pk for related in related_trips]
            now = timezone.now()
            offers = Pricing.objects.filter(
                schedule_package__trip_schedule__trip_id__in=related_ids,
                schedule_package__trip_schedule__status__in=(
                    TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE,
                ),
                schedule_package__trip_schedule__start_date__gte=timezone.localdate(),
                schedule_package__is_available=True,
                schedule_package__retired_at__isnull=True,
                schedule_package__package__is_active=True,
                schedule_package__package__retired_at__isnull=True,
                pricing_type=PricingType.STANDARD,
                is_active=True,
                retired_at__isnull=True,
                effective_from__lte=now,
            ).filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now)).values(
                "schedule_package__trip_schedule__trip_id",
                "schedule_package__trip_schedule__joining_point",
                "amount",
                "currency",
            )
            offers_by_trip = {}
            for offer in offers:
                offers_by_trip.setdefault(offer["schedule_package__trip_schedule__trip_id"], []).append(offer)
            for related in related_trips:
                related.next_departure = next((
                    schedule for schedule in context["departure_schedules"]
                    if schedule["trip_id"] == related.pk
                ), None)
                trip_offers = offers_by_trip.get(related.pk, [])
                inr_offers = [offer for offer in trip_offers if offer["currency"] == "INR"]
                currencies = {offer["currency"] for offer in trip_offers}
                comparable_offers = inr_offers or (trip_offers if len(currencies) == 1 else [])
                if comparable_offers:
                    lowest_offer = min(comparable_offers, key=lambda offer: offer["amount"])
                    related.card_price = lowest_offer["amount"]
                    related.card_currency = lowest_offer["currency"]
                    related.card_price_point = lowest_offer["schedule_package__trip_schedule__joining_point"]
            context["related_trips"] = related_trips
        context["has_downloadable_itinerary"] = bool(
            itinerary and (itinerary.itinerary_pdf or itinerary.published_days)
        )
        if context["has_downloadable_itinerary"]:
            lead = verified_itinerary_lead(self.request, self.object.pk)
            context["can_download"] = bool(lead)
            if lead:
                fallback_url, direct_url = itinerary_download_links(lead)
                context["itinerary_download_url"] = direct_url or fallback_url
        now = timezone.now()
        offers = list(Pricing.objects.filter(
            schedule_package__trip_schedule__trip=self.object,
            schedule_package__trip_schedule__status__in=(TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE),
            schedule_package__trip_schedule__start_date__gte=timezone.localdate(),
            schedule_package__is_available=True, schedule_package__retired_at__isnull=True,
            schedule_package__package__is_active=True, schedule_package__package__retired_at__isnull=True,
            pricing_type=PricingType.STANDARD, is_active=True, retired_at__isnull=True,
            effective_from__lte=now,
        ).filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now)).values(
            "amount", "currency", "schedule_package__trip_schedule__joining_point"
        ))
        inr_offers = [offer for offer in offers if offer["currency"] == "INR"]
        comparable = inr_offers or (offers if len({offer["currency"] for offer in offers}) == 1 else [])
        if comparable:
            offer = min(comparable, key=lambda item: item["amount"])
            context["display_price"] = offer["amount"]
            context["display_currency"] = offer["currency"]
            context["display_price_point"] = offer["schedule_package__trip_schedule__joining_point"]
        return context

    def get_queryset(self):
        queryset = super().get_queryset()
        if not self.request.user.is_staff:
            queryset = queryset.filter(status=TripStatus.PUBLISHED)
        return (
            queryset
            .prefetch_related(
                Prefetch(
                    "images",
                    queryset=TripImage.objects.exclude(image="").order_by(
                        "-is_cover",
                        "sort_order",
                        "id",
                    ),
                    to_attr="detail_images",
                )
            )
        )


class TripEditorMixin(PermissionRequiredMixin):
    def test_func(self):
        user = self.request.user
        return (user.is_staff or user.is_superuser) and super().test_func()

    def get_success_url(self):
        if isinstance(self, TripUpdateView):
            name = "trips:event_update" if self.event_type else "trips:trip_update"
            return reverse_lazy(name, kwargs={"slug": self.object.slug})
        if self.request.user.has_perm("trips.change_trip"):
            return reverse_lazy("trips:itinerary_edit", kwargs={"slug": self.object.slug})
        return reverse_lazy("dashboard")

    def save_uploaded_images(self, trip):
        uploaded_images = self.request.FILES.getlist("images")
        if not uploaded_images:
            return

        max_order = trip.images.aggregate(max_order=Max("sort_order"))["max_order"]
        next_order = max_order + 1 if max_order is not None else 0
        has_cover = trip.images.filter(is_cover=True).exists()
        for index, image in enumerate(uploaded_images):
            TripImage.objects.create(
                trip=trip,
                image=image,
                sort_order=next_order + index,
                is_cover=not has_cover and index == 0,
            )


class TripCreateView(TripEditorMixin, CreateView):
    required_permission = "trips.add_trip"
    model = Trip
    form_class = TripForm
    template_name = "trips/trip_form.html"
    success_url = reverse_lazy("trips:list")
    event_type = False

    def form_valid(self, form):
        form.instance.is_event = self.event_type
        response = super().form_valid(form)
        self.save_uploaded_images(self.object)
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_event_form"] = self.event_type
        context["existing_images"] = (
            self.object.images.exclude(image="").order_by("-is_cover", "sort_order", "id")
            if self.object and self.object.pk else []
        )
        return context


class TripUpdateView(TripEditorMixin, UpdateView):
    required_permission = "trips.change_trip"
    model = Trip
    form_class = TripForm
    template_name = "trips/trip_form.html"
    slug_field = "slug"
    slug_url_kwarg = "slug"
    success_url = reverse_lazy("trips:list")
    event_type = False

    def get_queryset(self):
        return super().get_queryset().filter(is_event=self.event_type)

    def form_valid(self, form):
        response = super().form_valid(form)
        self.save_uploaded_images(self.object)
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_event_form"] = self.event_type
        context["existing_images"] = self.object.images.exclude(image="").order_by(
            "-is_cover", "sort_order", "id"
        )
        if not self.object.is_event:
            context["editable_packages"] = self.object.packages.filter(retired_at__isnull=True)
        return context


class EventCreateView(TripCreateView):
    event_type = True


class EventUpdateView(TripUpdateView):
    event_type = True


class TripDeleteView(DeleteView):
    model = Trip
    template_name = "trips/trip_confirm_delete.html"
    slug_field = "slug"
    slug_url_kwarg = "slug"
    success_url = reverse_lazy("trips:list")
