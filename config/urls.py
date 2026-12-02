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


urlpatterns = [
    path('admin/', admin.site.urls),
    path("leads/", include("apps.leads.urls", namespace="leads")),
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(template_name="registration/login.html"),
        name="login",
    ),
    path(
        "accounts/logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),
    path("", HomeView.as_view(), name="home"),
    path("about/", TemplateView.as_view(template_name="core/coming_soon.html", extra_context={"page_title": "About", "light_navigation": True}), name="about"),
    path("contact/", TemplateView.as_view(template_name="core/coming_soon.html", extra_context={"page_title": "Contact", "light_navigation": True}), name="contact"),
    path("dashboard/", login_required(DashboardView.as_view()), name="dashboard"),
    path("trips/", include("apps.trips.urls", namespace="trips")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT,)
    #
    import debug_toolbar
    urlpatterns += [
        path("__debug__/", include(debug_toolbar.urls)),
    ]
