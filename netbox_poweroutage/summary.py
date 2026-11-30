"""Pure helpers behind the dashboard and site tab."""

from dataclasses import dataclass
from datetime import datetime, timedelta

RADIUS_CHOICES = (0.5, 1, 2, 5)


def parse_radius(value, default: float) -> float:
    try:
        r = float(value)
    except (TypeError, ValueError):
        return default
    for choice in RADIUS_CHOICES:
        if r == choice:
            return choice
    return default


@dataclass
class MatchRow:
    distance_miles: float | None
    match_kind: str
    meters_out: int | None
    utility_name: str
    cause: str | None
    estimated_restore_at: datetime | None


@dataclass
class SiteSummary:
    outages: int
    meters_out: int
    nearest_miles: float | None
    utilities: list[str]
    county_only: bool
    nearest_cause: str | None
    nearest_restore: datetime | None


def in_radius(row: MatchRow, radius: float) -> bool:
    return row.match_kind == "county" or (row.distance_miles is not None and row.distance_miles <= radius)


def summarize_site(rows: list[MatchRow], radius: float) -> SiteSummary | None:
    hits = [r for r in rows if in_radius(r, radius)]
    if not hits:
        return None
    by_distance = sorted((r for r in hits if r.distance_miles is not None), key=lambda r: r.distance_miles)
    nearest = by_distance[0] if by_distance else hits[0]
    return SiteSummary(
        outages=len(hits),
        meters_out=sum(r.meters_out or 0 for r in hits),
        nearest_miles=nearest.distance_miles,
        utilities=sorted({r.utility_name for r in hits}),
        county_only=not by_distance,
        nearest_cause=nearest.cause,
        nearest_restore=nearest.estimated_restore_at,
    )


def feed_is_stale(last_received: datetime | None, stale_after_minutes: int, now: datetime) -> bool:
    return last_received is None or now - last_received > timedelta(minutes=stale_after_minutes)


def has_coords(site) -> bool:
    return site.latitude is not None and site.longitude is not None


DIRECT_SOURCES = {"pge"}  # single-utility sources: always shown so their staleness is visible


def feeds_to_show(feeds: list, matched: set[tuple[str, str]], always_sources: set[str] = DIRECT_SOURCES) -> list:
    """Feeds that matter: utilities with an outage matched in this scope (matches already exclude
    suppressed sources), plus direct single-utility sources."""
    return [f for f in feeds if f.source in always_sources or (f.source, f.utility_id) in matched]
