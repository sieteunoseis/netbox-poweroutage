"""URL routing for NetBox Power Outage."""

from django.urls import path

from .views import DashboardView, GeocodeView, RefreshView

urlpatterns = [
    path("", DashboardView.as_view(), name="dashboard"),
    path("refresh/", RefreshView.as_view(), name="refresh"),
    path("geocode/", GeocodeView.as_view(), name="geocode"),
]
