from django.urls import path
from django.contrib.auth.decorators import login_required, permission_required
from apps.trips.views import (
    TripListView,
    TripDetailView,
    TripCreateView,
    TripUpdateView,
    TripDeleteView,
)


app_name = "trips"


urlpatterns = [
    # Keep existing URLs here
    path("", TripListView.as_view(), name="list"),
    path("create/", login_required(TripCreateView.as_view()), name="trip_create"),
    path("<slug:slug>/", TripDetailView.as_view(), name="trip_detail"),
    path("<slug:slug>/edit/", login_required(TripUpdateView.as_view()), name="trip_update"),
    path("<slug:slug>/delete/", login_required(permission_required("trips.delete_trip", raise_exception=True)(TripDeleteView.as_view())), name="trip_delete"),

]
