"""Stored outages, utility feed freshness, and site matches.

Plain Django models (not NetBoxModel): the collector rewrites these every few minutes
and must not flood the NetBox changelog.
"""

from django.db import models


class Outage(models.Model):
    source = models.CharField(max_length=32)
    external_id = models.CharField(max_length=200)
    utility_id = models.CharField(max_length=32, db_index=True)
    utility_name = models.CharField(max_length=200, blank=True)
    location_kind = models.CharField(max_length=16)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    geometry = models.JSONField(null=True, blank=True)
    state_fips = models.CharField(max_length=2, null=True, blank=True)
    county_fips = models.CharField(max_length=5, null=True, blank=True, db_index=True)
    census_tract = models.CharField(max_length=11, null=True, blank=True)
    meters_out = models.IntegerField(null=True, blank=True)
    meters_served = models.IntegerField(null=True, blank=True)
    cause = models.CharField(max_length=200, null=True, blank=True)
    status = models.CharField(max_length=64, null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    estimated_restore_at = models.DateTimeField(null=True, blank=True)
    first_seen = models.DateTimeField()
    last_seen = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True, db_index=True)
    raw = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-meters_out"]
        constraints = [models.UniqueConstraint(fields=["source", "external_id"], name="poweroutage_outage_unique")]

    def __str__(self):
        return f"{self.utility_name} {self.external_id}"

    @property
    def is_active(self):
        return self.ended_at is None


class UtilityFeed(models.Model):
    source = models.CharField(max_length=32)
    utility_id = models.CharField(max_length=32)
    utility_name = models.CharField(max_length=200, blank=True)
    resolution = models.CharField(max_length=16, null=True, blank=True)
    last_received = models.DateTimeField(null=True, blank=True)
    has_error = models.BooleanField(default=False)
    error_message = models.TextField(blank=True)
    total_outages = models.IntegerField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["source", "utility_name"]
        constraints = [models.UniqueConstraint(fields=["source", "utility_id"], name="poweroutage_feed_unique")]

    def __str__(self):
        return f"{self.source}:{self.utility_name}"


class SiteOutage(models.Model):
    # db_constraint=False on Site FKs: prod shares this DB but may not load the plugin, so Django's
    # Python-side CASCADE never runs there and a DB FK would block every Site delete. Orphans are
    # cleaned up by the collector.
    # related_name="+": NetBox's Site page counts every reverse relation with .restrict() and a list view;
    # these plain models have neither, so hide the reverse accessor.
    site = models.ForeignKey("dcim.Site", on_delete=models.CASCADE, related_name="+", db_constraint=False)
    outage = models.ForeignKey(Outage, on_delete=models.CASCADE, related_name="site_matches")
    distance_miles = models.FloatField(null=True, blank=True)
    match_kind = models.CharField(max_length=16)

    class Meta:
        ordering = ["distance_miles"]
        constraints = [models.UniqueConstraint(fields=["site", "outage"], name="poweroutage_siteoutage_unique")]


class SiteLocation(models.Model):
    site = models.OneToOneField("dcim.Site", on_delete=models.CASCADE, related_name="+", db_constraint=False)
    county_fips = models.CharField(max_length=5, null=True, blank=True)
    matched_address = models.CharField(max_length=300, blank=True)
    geocode_source = models.CharField(max_length=32, blank=True)
    geocoded_at = models.DateTimeField(null=True, blank=True)
