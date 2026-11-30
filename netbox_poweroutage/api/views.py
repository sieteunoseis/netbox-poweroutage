"""Read-only API. Permissions: NetBox TokenPermissions (view_<model>)."""

from rest_framework.viewsets import ReadOnlyModelViewSet

from ..models import Outage, SiteOutage, UtilityFeed
from .serializers import OutageSerializer, SiteOutageSerializer, UtilityFeedSerializer


class OutageViewSet(ReadOnlyModelViewSet):
    queryset = Outage.objects.all()
    serializer_class = OutageSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get("source"):
            qs = qs.filter(source=p["source"])
        if p.get("utility_id"):
            qs = qs.filter(utility_id=p["utility_id"])
        if p.get("active") in ("true", "false"):
            qs = qs.filter(ended_at__isnull=p["active"] == "true")
        return qs


class SiteOutageViewSet(ReadOnlyModelViewSet):
    queryset = SiteOutage.objects.select_related("site", "outage")
    serializer_class = SiteOutageSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get("site_id", "").isdigit():
            qs = qs.filter(site_id=int(p["site_id"]))
        try:
            if p.get("max_miles"):
                qs = qs.filter(distance_miles__lte=float(p["max_miles"]))
        except ValueError:
            pass
        return qs


class UtilityFeedViewSet(ReadOnlyModelViewSet):
    queryset = UtilityFeed.objects.all()
    serializer_class = UtilityFeedSerializer
