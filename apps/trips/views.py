from django.forms import HiddenInput
from django.views.generic.detail import SingleObjectMixin
from apps.leads.forms import KumbhEnquiryForm
from apps.leads.views import WebsiteEnquiryView
from django.urls import reverse_lazy
from django.views.generic import (
    ListView,
    CreateView,
    UpdateView,
    DeleteView,
)
from django.db.models import Prefetch, Q
from apps.core.journal import POSTS
from apps.trips.enums import Season
from apps.trips.selectors import get_trip_categories
from apps.trips.models import Trip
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
        return {**context, "light_navigation": True, "page": self.page, "posts": posts,
                "seasons": Season.choices, "categories": get_trip_categories()}


class TripDetailView(SingleObjectMixin, WebsiteEnquiryView):
    model = Trip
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
        context["has_downloadable_itinerary"] = bool(
            itinerary and (itinerary.itinerary_pdf or itinerary.published_days)
        )
        if context["has_downloadable_itinerary"]:
            lead = verified_itinerary_lead(self.request, self.object.pk)
            context["can_download"] = bool(lead)
            if lead:
                fallback_url, direct_url = itinerary_download_links(lead)
                context["itinerary_download_url"] = direct_url or fallback_url
        if "annapurna base camp" in self.object.name.casefold():
            from apps.trips.annapurna_offer import ANNAPURNA_PRICES, annapurna_quote
            context["annapurna_prices"] = [annapurna_quote(city) for city in ANNAPURNA_PRICES]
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
        if self.request.user.has_perm("trips.change_trip"):
            return reverse_lazy("trips:itinerary_edit", kwargs={"slug": self.object.slug})
        return reverse_lazy("dashboard")


class TripCreateView(TripEditorMixin, CreateView):
    required_permission = "trips.add_trip"
    model = Trip
    fields = (
        "name", "slug", "category", "status", "description", "destination",
        "difficulty", "seasons", "duration_days", "max_altitude_m",
    )
    template_name = "trips/trip_form.html"
    success_url = reverse_lazy("trips:list")
    event_type = False

    def form_valid(self, form):
        form.instance.is_event = self.event_type
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_event_form"] = self.event_type
        return context


class TripUpdateView(TripEditorMixin, UpdateView):
    required_permission = "trips.change_trip"
    model = Trip
    fields = TripCreateView.fields
    template_name = "trips/trip_form.html"
    slug_field = "slug"
    slug_url_kwarg = "slug"
    success_url = reverse_lazy("trips:list")
    event_type = False

    def get_queryset(self):
        return super().get_queryset().filter(is_event=self.event_type)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_event_form"] = self.event_type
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
