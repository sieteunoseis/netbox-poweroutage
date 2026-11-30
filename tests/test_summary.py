from datetime import datetime, timedelta, timezone

from netbox_poweroutage.summary import RADIUS_CHOICES, MatchRow, feed_is_stale, parse_radius, summarize_site


def test_radius_choices():
    assert RADIUS_CHOICES == (0.5, 1, 2, 5)


def test_parse_radius_valid_and_invalid():
    assert parse_radius("0.5", 1) == 0.5
    assert parse_radius("2", 1) == 2
    assert parse_radius("10", 1) == 1
    assert parse_radius("abc", 1) == 1
    assert parse_radius(None, 1) == 1


def row(dist, meters, kind="distance", utility="PGE", cause=None, ert=None):
    return MatchRow(dist, kind, meters, utility, cause, ert)


def test_summarize_site_filters_radius_and_keeps_county():
    t = datetime(2026, 11, 30, 20, tzinfo=timezone.utc)
    s = summarize_site(
        [row(0.4, 5, cause="Trees", ert=t), row(3.0, 10), row(12.0, 100), row(None, 7, "county", "CPI")], 10
    )
    assert s.outages == 3
    assert s.meters_out == 22
    assert s.nearest_miles == 0.4
    assert s.utilities == ["CPI", "PGE"]
    assert s.county_only is False
    assert s.nearest_cause == "Trees" and s.nearest_restore == t


def test_summarize_site_none_within():
    assert summarize_site([row(12.0, 100)], 10) is None


def test_summarize_site_county_only():
    s = summarize_site([row(None, 7, "county", "CPI")], 5)
    assert s.county_only is True and s.nearest_miles is None


def test_feed_is_stale():
    now = datetime(2026, 11, 30, 17, tzinfo=timezone.utc)
    assert feed_is_stale(now - timedelta(minutes=61), 60, now) is True
    assert feed_is_stale(now - timedelta(minutes=59), 60, now) is False
    assert feed_is_stale(None, 60, now) is True


def test_has_coords_requires_both():
    from netbox_poweroutage.summary import has_coords

    class S:
        def __init__(self, lat, lon):
            self.latitude, self.longitude = lat, lon

    assert has_coords(S(45.5, -122.6)) is True
    assert has_coords(S(45.5, None)) is False
    assert has_coords(S(None, -122.6)) is False


def test_feeds_to_show_only_matched_plus_direct():
    from types import SimpleNamespace as F

    from netbox_poweroutage.summary import feeds_to_show

    feeds = [
        F(source="pge", utility_id="15248"),
        F(source="odin", utility_id="15248"),  # suppressed: no matches use it
        F(source="odin", utility_id="14354"),  # PacifiCorp, matched
        F(source="odin", utility_id="20169"),  # Avista, nothing near our sites
    ]
    shown = feeds_to_show(feeds, {("pge", "15248"), ("odin", "14354")}, {"pge"})
    assert [(f.source, f.utility_id) for f in shown] == [("pge", "15248"), ("odin", "14354")]
    assert [f.source for f in feeds_to_show(feeds, set(), {"pge"})] == ["pge"]
