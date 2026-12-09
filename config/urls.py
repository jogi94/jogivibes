"""
URL configuration for config project.
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.views.generic import TemplateView
from apps.core.views import HomeView, DashboardView
from apps.core.preferences_views import DashboardPreferencesView


from apps.core.public_views import journal_post
from apps.trips.views import TripListView
from apps.trips.media_views import trip_media
from apps.users.forms import UsernameOrEmailAuthenticationForm
from apps.users.views import (
    ResendSignupVerificationView,
    SignupPendingView,
    SignupView,
    VerifySignupEmailView,
)


urlpatterns = [
    path("accounts/signup/", SignupView.as_view(), name="signup"),
    path("accounts/signup/pending/", SignupPendingView.as_view(), name="signup_pending"),
    path("accounts/signup/resend-verification/", ResendSignupVerificationView.as_view(), name="signup_resend_verification"),
    path("accounts/verify-email/<str:token>/", VerifySignupEmailView.as_view(), name="signup_verify_email"),
    path("events/", TripListView.as_view(page="events"), name="events"),
    path("seasonal-trips/", TripListView.as_view(page="seasonal"), name="seasonal"),
    path("search/", TripListView.as_view(page="search"), name="search"),
    path("journal/<slug:slug>/", journal_post, name="journal_post"),
    path('admin/', admin.site.urls),
    path("leads/", include("apps.leads.urls", namespace="leads")),
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html",
            authentication_form=UsernameOrEmailAuthenticationForm,
        ),
        name="login",
    ),
    path(
        "accounts/logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),
    path("", HomeView.as_view(), name="home"),
    *[
        path(f"{page}/", TemplateView.as_view(template_name=f"core/{page}.html",
             extra_context={"light_navigation": True}), name=page)
        for page in ("about", "contact", "safety", "faq")
    ],
    path("dashboard/", login_required(DashboardView.as_view()), name="dashboard"),
    path("dashboard/preferences/", DashboardPreferencesView.as_view(), name="dashboard_preferences"),
    path("media/<path:path>", trip_media, name="trip_media"),
    path("trips/", include("apps.trips.urls", namespace="trips")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT,)
    #
    import debug_toolbar
    urlpatterns += [
        path("__debug__/", include(debug_toolbar.urls)),
    ]
