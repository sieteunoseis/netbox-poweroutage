"""Match outages to sites, and decide which sources' data to ignore per utility."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .geo import haversine_miles, within
from .records import FeedRecord, OutageRecord

MAX_MATCH_MILES = 50


@dataclass
class SitePoint:
    site_id: int
    latitude: float | None
    longitude: float | None
    county_fips: str | None


@dataclass
class Match:
    site_id: int
    source: str
    external_id: str
    distance_miles: float | None
    match_kind: str  # "distance" | "county"


def match_sites(
    sites: list[SitePoint],
    outages: list[OutageRecord],
    max_miles: float = MAX_MATCH_MILES,
    suppressed: dict[str, set[str]] | None = None,
) -> list[Match]:
    suppressed = suppressed or {}
    located = [s for s in sites if s.latitude is not None and s.longitude is not None]
    by_county: dict[str, list[SitePoint]] = {}
    for s in sites:
        if s.county_fips:
            by_county.setdefault(s.county_fips, []).append(s)

    matches = []
    for o in outages:
        if o.utility_id in suppressed.get(o.source, ()):
            continue
        if o.latitude is not None and o.longitude is not None:
            for s in located:
                d = haversine_miles(s.latitude, s.longitude, o.latitude, o.longitude)
                if within(d, max_miles):
                    matches.append(Match(s.site_id, o.source, o.external_id, round(d, 3), "distance"))
        elif o.county_fips:
            for s in by_county.get(o.county_fips, ()):
                matches.append(Match(s.site_id, o.source, o.external_id, None, "county"))
    return matches


def _fresh(feed: FeedRecord, stale_after: timedelta, now: datetime) -> bool:
    return not feed.has_error and feed.last_received is not None and now - feed.last_received <= stale_after


def suppressed_utilities(
    feeds: list[FeedRecord], priority: list[str], stale_after_minutes: int, now: datetime
) -> dict[str, set[str]]:
    stale_after = timedelta(minutes=stale_after_minutes)
    fresh = {(f.source, f.utility_id) for f in feeds if _fresh(f, stale_after, now)}
    covered = {}
    for f in feeds:
        covered.setdefault(f.utility_id, set()).add(f.source)

    # Per utility keep exactly one source: the first fresh one in priority order, else the top-priority
    # one (shown as stale). Never two at once, so meters are not double-counted.
    result: dict[str, set[str]] = {}
    for utility_id, sources in covered.items():
        ranked = [s for s in priority if s in sources]
        if not ranked:
            continue
        keep = next((s for s in ranked if (s, utility_id) in fresh), ranked[0])
        for other in ranked:
            if other != keep:
                result.setdefault(other, set()).add(utility_id)
    return result
