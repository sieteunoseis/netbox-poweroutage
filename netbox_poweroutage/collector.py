"""Pull outages from every enabled source, store them, and rebuild site matches.

`plan_collection` is pure (unit-tested). `run_collection` applies it with the ORM.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .matching import MAX_MATCH_MILES, SitePoint, match_sites, suppressed_utilities
from .records import FeedRecord, OutageRecord

DETAILS_MAX_AGE = timedelta(minutes=15)

UPDATE_FIELDS = [
    "utility_id",
    "utility_name",
    "location_kind",
    "latitude",
    "longitude",
    "geometry",
    "state_fips",
    "county_fips",
    "census_tract",
    "meters_out",
    "meters_served",
    "cause",
    "status",
    "started_at",
    "estimated_restore_at",
    "last_seen",
    "ended_at",
    "raw",
]


@dataclass
class CollectionPlan:
    upsert: list[OutageRecord] = field(default_factory=list)
    end_ids: set[tuple[str, str]] = field(default_factory=set)
    feeds: list[FeedRecord] = field(default_factory=list)
    failed_sources: dict[str, str] = field(default_factory=dict)
    ran: set[str] = field(default_factory=set)


def plan_collection(
    results: dict[str, "tuple[list[FeedRecord], list[OutageRecord]] | Exception"],
    active_ids: set[tuple[str, str]],
) -> CollectionPlan:
    plan = CollectionPlan()
    for source, result in results.items():
        plan.ran.add(source)
        if isinstance(result, Exception):
            plan.failed_sources[source] = str(result)
            continue
        feeds, records = result
        seen = {r.key for r in records}
        plan.feeds.extend(feeds)
        plan.upsert.extend({r.key: r for r in records}.values())  # duplicate keys break ON CONFLICT
        plan.end_ids |= {k for k in active_ids if k[0] == source and k not in seen}
    return plan


def diff_matches(existing: dict, desired: dict) -> tuple[dict, set, dict]:
    """(site_id, outage_id) -> (distance, kind). Returns (insert, delete, update) so a run only writes changes."""
    insert = {k: v for k, v in desired.items() if k not in existing}
    delete = {k for k in existing if k not in desired}
    update = {k: v for k, v in desired.items() if k in existing and existing[k] != v}
    return insert, delete, update


def details_candidates(sites: list[SitePoint], records: list[OutageRecord], radius_miles: float) -> set[str]:
    """PGE outages close enough to a site to be worth one detail call each."""
    return {m.external_id for m in match_sites(sites, records, radius_miles)}


def fetch_source(adapter):
    """adapter.fetch(), with ANY exception returned as a failure so other sources still save."""
    try:
        return adapter.fetch()
    except Exception as exc:  # noqa: BLE001 - one broken source must not abort the run
        return exc


def _config() -> dict:
    from django.conf import settings

    from . import config
    from .sources import with_custom_feeds

    merged = dict(config.default_settings)
    merged.update(settings.PLUGINS_CONFIG.get("netbox_poweroutage", {}))
    return with_custom_feeds(merged)


def site_points() -> list[SitePoint]:
    from dcim.models import Site

    from .models import SiteLocation

    counties = dict(SiteLocation.objects.values_list("site_id", "county_fips"))
    return [
        SitePoint(
            pk, float(lat) if lat is not None else None, float(lon) if lon is not None else None, counties.get(pk)
        )
        for pk, lat, lon in Site.objects.values_list("pk", "latitude", "longitude")
    ]


def _due(source: str, interval_minutes: int, now: datetime) -> bool:
    from django.db.models import Max

    from .models import UtilityFeed

    last = UtilityFeed.objects.filter(source=source).aggregate(m=Max("checked_at"))["m"]
    return last is None or now - last >= timedelta(minutes=interval_minutes) - timedelta(seconds=30)


def _with_pge_details(
    adapter, records: list[OutageRecord], sites: list[SitePoint], now: datetime, radius_miles: float
) -> list:
    from .models import Outage

    near = details_candidates(sites, records, radius_miles)
    existing = {
        o.external_id: o.raw
        for o in Outage.objects.filter(source="pge", external_id__in=near).only("external_id", "raw")
    }
    todo, out = [], []
    for rec in records:
        old = existing.get(rec.external_id) or {}
        fetched = old.get("details_fetched_at")
        fresh = fetched and now - datetime.fromisoformat(fetched) < DETAILS_MAX_AGE
        if rec.external_id not in near:
            out.append(rec)
        elif fresh:
            rec.raw["details"] = old.get("details", {})
            rec.raw["details_fetched_at"] = fetched
            d = rec.raw["details"]
            rec.cause, rec.status = d.get("cause"), d.get("eventStatus")
            out.append(rec)
        else:
            todo.append(rec)
    for rec in adapter.fetch_details(todo):
        if rec.raw.get("details"):
            rec.raw["details_fetched_at"] = now.isoformat()
        out.append(rec)
    return out


def _restore_detail_times(records: list[OutageRecord]):
    from .sources.base import parse_time

    for rec in records:
        d = rec.raw.get("details")
        if d and rec.source == "pge":
            rec.started_at = rec.started_at or parse_time(d.get("estimatedTimeOut"))
            rec.estimated_restore_at = rec.estimated_restore_at or parse_time(d.get("estimatedTimeOn"))


def _save_feeds(plan: CollectionPlan, now: datetime):
    from .models import UtilityFeed

    for f in plan.feeds:
        UtilityFeed.objects.update_or_create(
            source=f.source,
            utility_id=f.utility_id,
            defaults={
                "utility_name": f.utility_name,
                "resolution": f.resolution,
                "last_received": f.last_received,
                "has_error": f.has_error,
                "error_message": "",
                "total_outages": f.total_outages,
                "checked_at": now,
            },
        )
    # Successful sources: drop feed rows (and failure placeholders) not reported this run.
    for source in {f.source for f in plan.feeds} | (set(plan.ran) - set(plan.failed_sources)):
        current = {f.utility_id for f in plan.feeds if f.source == source}
        UtilityFeed.objects.filter(source=source).exclude(utility_id__in=current).delete()
    for source, message in plan.failed_sources.items():
        updated = UtilityFeed.objects.filter(source=source).update(
            has_error=True, error_message=message[:2000], checked_at=now
        )
        if not updated:
            UtilityFeed.objects.create(
                source=source, utility_id="", utility_name=source, has_error=True, error_message=message, checked_at=now
            )


def _upsert(records: list[OutageRecord], now: datetime):
    from .models import Outage

    rows = [
        Outage(
            source=r.source,
            external_id=r.external_id,
            utility_id=r.utility_id,
            utility_name=r.utility_name,
            location_kind=r.location_kind,
            latitude=r.latitude,
            longitude=r.longitude,
            geometry=r.geometry,
            state_fips=r.state_fips,
            county_fips=r.county_fips,
            census_tract=r.census_tract,
            meters_out=r.meters_out,
            meters_served=r.meters_served,
            cause=(r.cause or "")[:200] or None,
            status=(r.status or "")[:64] or None,
            started_at=r.started_at,
            estimated_restore_at=r.estimated_restore_at,
            first_seen=now,
            last_seen=now,
            ended_at=None,
            raw=r.raw,
        )
        for r in records
    ]
    Outage.objects.bulk_create(
        rows,
        batch_size=500,
        update_conflicts=True,
        unique_fields=["source", "external_id"],
        update_fields=UPDATE_FIELDS,
    )


def _rebuild_matches(sites: list[SitePoint], cfg: dict, now: datetime) -> int:
    from .models import Outage, SiteOutage, UtilityFeed

    feeds = [
        FeedRecord(f.source, f.utility_id, f.utility_name, f.resolution, f.last_received, f.has_error, f.total_outages)
        for f in UtilityFeed.objects.all()
    ]
    suppressed = suppressed_utilities(feeds, cfg["sources"], int(cfg["stale_after_minutes"]), now)
    active = list(Outage.objects.filter(ended_at__isnull=True, source__in=cfg["sources"]))
    by_key = {(o.source, o.external_id): o for o in active}
    records = [
        OutageRecord(
            o.source,
            o.external_id,
            o.utility_id,
            o.utility_name,
            o.location_kind,
            o.latitude,
            o.longitude,
            county_fips=o.county_fips,
        )
        for o in active
    ]
    matches = match_sites(sites, records, MAX_MATCH_MILES, suppressed)
    from dcim.models import Site

    from .models import SiteLocation

    # Site FKs have no DB constraint (shared DB with prod); drop rows for sites deleted elsewhere.
    live_sites = Site.objects.values("pk")
    SiteLocation.objects.exclude(site_id__in=live_sites).delete()
    SiteOutage.objects.exclude(site_id__in=live_sites).delete()

    desired = {}
    for m in matches:
        outage = by_key[(m.source, m.external_id)]
        desired[(m.site_id, outage.pk)] = (m.distance_miles, m.match_kind)
    rows = SiteOutage.objects.values_list("pk", "site_id", "outage_id", "distance_miles", "match_kind")
    existing = {(s_id, o_id): (d, k) for _, s_id, o_id, d, k in rows}
    pk_of = {(s_id, o_id): pk for pk, s_id, o_id, _, _ in rows}
    insert, delete, update = diff_matches(existing, desired)
    if delete:
        SiteOutage.objects.filter(pk__in=[pk_of[k] for k in delete]).delete()
    if update:
        changed = [
            SiteOutage(pk=pk_of[k], site_id=k[0], outage_id=k[1], distance_miles=v[0], match_kind=v[1])
            for k, v in update.items()
        ]
        SiteOutage.objects.bulk_update(changed, ["distance_miles", "match_kind"], batch_size=1000)
    SiteOutage.objects.bulk_create(
        [SiteOutage(site_id=k[0], outage_id=k[1], distance_miles=v[0], match_kind=v[1]) for k, v in insert.items()],
        batch_size=1000,
    )
    return len(matches)


def run_collection(now: datetime | None = None, force: bool = False, logger=None) -> dict:
    from django.db import transaction

    from .models import Outage
    from .sources import get_adapter

    logger = logger or logging.getLogger(__name__)
    now = now or datetime.now(timezone.utc)
    cfg = _config()
    sites = site_points()

    results = {}
    for slug in cfg["sources"]:
        adapter = get_adapter(slug, cfg)
        if not adapter:
            logger.warning("Unknown outage source %r ignored", slug)
            continue
        if not force and not _due(slug, adapter.min_interval_minutes(), now):
            continue
        result = fetch_source(adapter)
        if isinstance(result, Exception):
            logger.error("%s failed: %s", slug, result)
            results[slug] = result
            continue
        feeds, records = result
        if slug == "pge" and cfg.get("pge_details"):
            try:
                records = _with_pge_details(adapter, records, sites, now, float(cfg["pge_details_radius_miles"]))
                _restore_detail_times(records)
            except Exception as exc:  # noqa: BLE001 - details are optional
                logger.warning("PGE details skipped: %s", exc)
        results[slug] = (feeds, records)
        logger.info("%s: %d outages", slug, len(records))

    summary = {"sources": {}, "matches": 0}
    with transaction.atomic():
        active_ids = set(Outage.objects.filter(ended_at__isnull=True).values_list("source", "external_id"))
        plan = plan_collection(results, active_ids)
        _save_feeds(plan, now)
        if plan.upsert:
            _upsert(plan.upsert, now)
        for source, ext in plan.end_ids:
            Outage.objects.filter(source=source, external_id=ext, ended_at__isnull=True).update(ended_at=now)
        purged, _ = Outage.objects.filter(ended_at__lt=now - timedelta(days=int(cfg["retention_days"]))).delete()
        summary["matches"] = _rebuild_matches(sites, cfg, now)

    for slug, result in results.items():
        summary["sources"][slug] = (
            {"outages": 0, "error": str(result)}
            if isinstance(result, Exception)
            else {"outages": len(result[1]), "error": None}
        )
    summary["ended"] = len(plan.end_ids)
    summary["purged"] = purged
    return summary
