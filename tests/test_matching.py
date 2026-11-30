from datetime import datetime, timedelta, timezone

from netbox_poweroutage.matching import MAX_MATCH_MILES, SitePoint, match_sites, suppressed_utilities
from netbox_poweroutage.records import FeedRecord
from netbox_poweroutage.sources.odin import parse_odin
from netbox_poweroutage.sources.pge import parse_pge_events

BRB = SitePoint(1, 45.500509, -122.686345, "41051")
NOW = datetime(2026, 11, 30, 17, 10, tzinfo=timezone.utc)


def _odin(fixture):
    return parse_odin(fixture("odin_map_or.json"), fixture("odin_events_or.json"), fixture("odin_status.json"), "41")[1]


def test_brb_pge_10mi(fixture):
    _, recs = parse_pge_events(fixture("pge_all_events.json"))
    meters = {r.external_id: r.meters_out for r in recs}
    near = [m for m in match_sites([BRB], recs, max_miles=10) if m.distance_miles <= 10]
    assert len(near) == 126
    assert sum(meters[m.external_id] for m in near) == 9862
    assert all(m.match_kind == "distance" and m.site_id == 1 for m in near)


def test_county_match(fixture):
    site = SitePoint(2, None, None, "41003")
    matches = match_sites([site], _odin(fixture))
    county = {m.external_id for m in matches if m.match_kind == "county"}
    assert "county:4743:41003" in county
    assert all(m.distance_miles is None for m in matches)


def test_match_skips_sites_without_coords(fixture):
    assert match_sites([SitePoint(9, None, None, None)], _odin(fixture)) == []


def test_suppressed_respected(fixture):
    matches = match_sites([BRB], _odin(fixture), suppressed={"odin": {"15248"}})
    pge_ids = {r.external_id for r in _odin(fixture) if r.utility_id == "15248"}
    assert pge_ids and not ({m.external_id for m in matches} & pge_ids)


def _feeds(pge_age_minutes, pge_error=False):
    return [
        FeedRecord("pge", "15248", "PGE", last_received=NOW - timedelta(minutes=pge_age_minutes), has_error=pge_error),
        FeedRecord("odin", "15248", "PGE", last_received=NOW - timedelta(days=7)),
        FeedRecord("odin", "14354", "PACIFICORP", last_received=NOW),
    ]


def test_suppressed_utilities_fresh_primary():
    assert suppressed_utilities(_feeds(5), ["pge", "odin"], 60, NOW) == {"odin": {"15248"}}


def test_suppressed_utilities_error_primary_falls_back_to_fresh():
    feeds = _feeds(5, True) + [FeedRecord("odin", "15248", "PGE", last_received=NOW)]
    feeds = [f for f in feeds if not (f.source == "odin" and f.utility_id == "15248" and f.last_received != NOW)]
    assert suppressed_utilities(feeds, ["pge", "odin"], 60, NOW) == {"pge": {"15248"}}


def test_suppressed_stale_primary_uses_fresh_fallback_only():
    feeds = [
        FeedRecord("pge", "15248", "PGE", last_received=NOW - timedelta(minutes=90)),
        FeedRecord("odin", "15248", "PGE", last_received=NOW - timedelta(minutes=5)),
    ]
    assert suppressed_utilities(feeds, ["pge", "odin"], 60, NOW) == {"pge": {"15248"}}


def test_suppressed_nothing_fresh_keeps_top_priority_only():
    feeds = [
        FeedRecord("pge", "15248", "PGE", last_received=NOW - timedelta(minutes=90)),
        FeedRecord("odin", "15248", "PGE", last_received=NOW - timedelta(days=7), has_error=True),
    ]
    assert suppressed_utilities(feeds, ["pge", "odin"], 60, NOW) == {"odin": {"15248"}}


def test_max_match_miles_is_5(fixture):
    assert MAX_MATCH_MILES == 5
    _, recs = parse_pge_events(fixture("pge_all_events.json"))
    assert all(m.distance_miles <= 5 for m in match_sites([BRB], recs))
