"""Dashboard, per-site Power Outage tab, refresh, and Geocode Sites page."""

from datetime import datetime, timezone

from dcim.models import Site
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Max
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View
from netbox.views import generic
from utilities.views import ViewTab, register_model_view

from .collector import _config, run_collection
from .models import Outage, SiteOutage, UtilityFeed
from .summary import (
    DIRECT_SOURCES,
    RADIUS_CHOICES,
    MatchRow,
    feed_is_stale,
    feeds_to_show,
    has_coords,
    parse_radius,
    summarize_site,
)

TAB_WEIGHT = int(_config().get("tab_weight", 9006))


def _now():
    return datetime.now(timezone.utc)


def _row(m: SiteOutage) -> MatchRow:
    o = m.outage
    return MatchRow(m.distance_miles, m.match_kind, o.meters_out, o.utility_name, o.cause, o.estimated_restore_at)


def _outage_json(o: Outage, distance=None) -> dict:
    return {
        "lat": o.latitude,
        "lon": o.longitude,
        "meters": o.meters_out or 0,
        "utility": o.utility_name,
        "cause": o.cause or "",
        "kind": o.location_kind,
        "geometry": o.geometry if o.latitude is None else None,
        "restore": o.estimated_restore_at.isoformat() if o.estimated_restore_at else "",
        "distance": distance,
    }


def _feeds_context(cfg: dict, now: datetime, site=None) -> dict:
    """Only feeds that matter for this scope: utilities matched to the site (or any site), plus direct sources."""
    matches = SiteOutage.objects.filter(outage__ended_at__isnull=True)
    if site is not None:
        matches = matches.filter(site=site)
    matched = set(matches.values_list("outage__source", "outage__utility_id").distinct())
    direct = DIRECT_SOURCES | {f["slug"] for f in cfg["custom_feeds"]}
    feeds = feeds_to_show(list(UtilityFeed.objects.filter(source__in=cfg["sources"])), matched, direct)
    stale_after = int(cfg["stale_after_minutes"])
    for f in feeds:
        f.stale = feed_is_stale(f.last_received, stale_after, now)
    return {
        "feeds": sorted(feeds, key=lambda f: (f.source, f.utility_name)),
        "stale_count": sum(1 for f in feeds if f.stale or f.has_error),
        "last_collected": UtilityFeed.objects.aggregate(m=Max("checked_at"))["m"],
        "stale_after": stale_after,
    }


class DashboardView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "dcim.view_site"

    def get(self, request):
        cfg = _config()
        radius = parse_radius(request.GET.get("radius"), int(cfg["default_radius_miles"]))
        now = _now()
        by_site = {}
        for m in SiteOutage.objects.select_related("site", "outage").filter(outage__ended_at__isnull=True):
            by_site.setdefault(m.site, []).append(m)

        rows, map_sites, map_outages, seen = [], [], [], set()
        for site, matches in by_site.items():
            summary = summarize_site([_row(m) for m in matches], radius)
            if not summary:
                continue
            rows.append({"site": site, "s": summary})
            if has_coords(site):
                map_sites.append(
                    {"id": site.pk, "name": site.name, "lat": float(site.latitude), "lon": float(site.longitude)}
                )
            for m in matches:
                if m.outage_id not in seen and (m.match_kind == "county" or m.distance_miles <= radius):
                    seen.add(m.outage_id)
                    map_outages.append(_outage_json(m.outage))
        rows.sort(key=lambda r: (-r["s"].meters_out, r["site"].name))
        context = {
            "radius": radius,
            "radius_choices": RADIUS_CHOICES,
            "rows": rows,
            "map_data": {
                "center": None,
                "radius_miles": None,
                "sites": map_sites,
                "outages": map_outages,
                "carto_key": cfg["carto_api_key"],
            },
            **_feeds_context(cfg, now),
        }
        return render(request, "netbox_poweroutage/dashboard.html", context)


class RefreshView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = "netbox_poweroutage.change_outage"

    def post(self, request):
        if request.user.is_superuser and request.POST.get("inline") == "1":
            summary = run_collection(force=True)
            messages.success(request, f"Collected: {summary['sources']} · {summary['matches']} site matches")
        else:
            from .jobs import CollectOutagesJob

            CollectOutagesJob.enqueue(user=request.user, force=True)
            messages.info(request, "Collection queued. Refresh in a minute.")
        return redirect(request.POST.get("next") or reverse("plugins:netbox_poweroutage:dashboard"))


@register_model_view(Site, name="poweroutage", path="power-outage")
class SitePowerOutageView(generic.ObjectView):
    queryset = Site.objects.all()
    template_name = "netbox_poweroutage/site_tab.html"
    tab = ViewTab(label="Power Outage", weight=TAB_WEIGHT, permission="dcim.view_site", hide_if_empty=False)

    def get(self, request, pk):
        site = self.get_object(pk=pk)
        cfg = _config()
        radius = parse_radius(request.GET.get("radius"), int(cfg["default_radius_miles"]))
        matches = [
            m
            for m in SiteOutage.objects.select_related("outage").filter(site=site, outage__ended_at__isnull=True)
            if m.match_kind == "county" or m.distance_miles <= radius
        ]
        matches.sort(key=lambda m: (m.distance_miles is None, m.distance_miles or 0))
        site_has_coords = has_coords(site)
        map_data = None
        if site_has_coords:
            map_data = {
                "center": [float(site.latitude), float(site.longitude)],
                "radius_miles": radius,
                "sites": [
                    {"id": site.pk, "name": site.name, "lat": float(site.latitude), "lon": float(site.longitude)}
                ],
                "outages": [_outage_json(m.outage, m.distance_miles) for m in matches],
                "carto_key": cfg["carto_api_key"],
            }
        context = {
            "object": site,
            "tab": self.tab,
            "radius": radius,
            "radius_choices": RADIUS_CHOICES,
            "matches": matches,
            "meters_total": sum(m.outage.meters_out or 0 for m in matches),
            "has_coords": site_has_coords,
            "map_data": map_data,
            **_feeds_context(cfg, _now(), site=site),
        }
        return render(request, self.template_name, context)


class GeocodeView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """Read-only: lists sites lacking coordinates. Geocoding itself runs from the command (takes minutes)."""

    permission_required = "dcim.change_site"
    template_name = "netbox_poweroutage/geocode.html"

    def get(self, request):
        from .models import SiteLocation

        missing = Site.objects.filter(latitude__isnull=True).order_by("name").only("pk", "name", "physical_address")
        with_county = SiteLocation.objects.exclude(county_fips__isnull=True).count()
        total = Site.objects.count()
        return render(
            request,
            self.template_name,
            {"missing": missing, "total": total, "located": total - missing.count(), "with_county": with_county},
        )
