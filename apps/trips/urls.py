from django.urls import path
from django.contrib.auth.decorators import login_required, permission_required
from apps.trips.views import (
    TripListView,
    TripDetailView,
    TripCreateView,
    TripUpdateView,
    EventCreateView,
    EventUpdateView,
    TripDeleteView,
)


from apps.trips import itinerary_views, package_views, pricing_views

app_name = "trips"


urlpatterns = [
    path("manage/trips/", itinerary_views.manage_trips, name="manage"),
    path("manage/events/", itinerary_views.manage_events, name="event_manage"),
    path("events/create/", login_required(EventCreateView.as_view()), name="event_create"),
    path("events/<slug:slug>/edit/", login_required(EventUpdateView.as_view()), name="event_update"),
    path("<slug:slug>/packages/<int:package_pk>/items/", package_views.edit_package_items, name="package_items"),
    path("<slug:slug>/itinerary/edit/", itinerary_views.edit_itinerary, name="itinerary_edit"),
    path("<slug:slug>/prices/edit/", pricing_views.edit_prices, name="pricing_edit"),
    path("<slug:slug>/departures/new/", itinerary_views.departure, name="departure_add"),
    path("<slug:slug>/departures/<int:pk>/delete/", itinerary_views.delete_departure, name="departure_delete"),
    path("<slug:slug>/departures/<int:pk>/", itinerary_views.departure, name="departure_edit"),
    path("<slug:slug>/itinerary/download/", itinerary_views.download_itinerary, name="itinerary_download"),
    path("", TripListView.as_view(), name="list"),
    path("create/", login_required(TripCreateView.as_view()), name="trip_create"),
    path("<slug:slug>/", TripDetailView.as_view(), name="trip_detail"),
    path("<slug:slug>/edit/", login_required(TripUpdateView.as_view()), name="trip_update"),
    path("<slug:slug>/delete/", login_required(permission_required("trips.delete_trip", raise_exception=True)(TripDeleteView.as_view())), name="trip_delete"),

]
