from rest_framework import serializers

from ..models import Outage, SiteOutage, UtilityFeed


class OutageSerializer(serializers.ModelSerializer):
    active = serializers.BooleanField(source="is_active", read_only=True)

    class Meta:
        model = Outage
        exclude = ["raw", "geometry"]


class UtilityFeedSerializer(serializers.ModelSerializer):
    class Meta:
        model = UtilityFeed
        fields = "__all__"


class SiteOutageSerializer(serializers.ModelSerializer):
    site_name = serializers.CharField(source="site.name", read_only=True)
    outage = OutageSerializer(read_only=True)

    class Meta:
        model = SiteOutage
        fields = ["id", "site", "site_name", "distance_miles", "match_kind", "outage"]
