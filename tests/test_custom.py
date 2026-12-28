"""Custom feeds: utilities added purely through the `custom_feeds` setting."""

from datetime import datetime, timezone

import pytest

from netbox_poweroutage.sources import get_adapter, with_custom_feeds
from netbox_poweroutage.sources.base import SourceError
from netbox_poweroutage.sources.custom import CustomFeedAdapter, parse_custom, parse_when

NOW = datetime(2026, 11, 30, 17, 10, tzinfo=timezone.utc)
PACIFIC = {
    "slug": "pacificpower",
    "utility_id": "14354",
    "utility_name": "Pacific Power",
    "url": "https://example.test/mapOR.json",
    "list": "outages",
    "fields": {
        "latitude": "latitude",
        "longitude": "longitude",
        "meters_out": "custOut",
        "cause": "cause",
        "status": "crewStatus",
        "started_at": "reported",
        "estimated_restore_at": "etr",
    },
    "updated": "last_upd",
    "time_formats": ["Before %I:%M %p on %m/%d", "%I:%M %p on %m/%d", "%A, %B %d %I:%M %p, %Y"],
    "timezone": "America/Los_Angeles",
}


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def test_pacific_power_file(fixture):
    data = fixture("pacific_map_or.json")
    updated, records = parse_custom(data, PACIFIC, NOW)
    assert updated == utc(2026, 11, 30, 17, 0)
    assert len(records) == len(data["outages"]) == 65
    assert sum(r.meters_out for r in records) == sum(o["custOut"] for o in data["outages"])
    assert len({r.key for r in records}) == 65
    first, raw = records[0], data["outages"][0]
    assert (first.source, first.utility_id, first.utility_name) == ("pacificpower", "14354", "Pacific Power")
    assert (first.location_kind, first.latitude, first.longitude) == ("POINT", raw["latitude"], raw["longitude"])
    assert all(r.started_at for r in records)
    assert first.raw == raw


def test_geojson_with_ids_and_epoch_times():
    feed = {
        "slug": "geo",
        "url": "x",
        "list": "features",
        "fields": {
            "external_id": "properties.OBJECTID",
            "latitude": "geometry.coordinates.1",
            "longitude": "geometry.coordinates.0",
            "meters_out": "properties.out",
            "started_at": "properties.start",
        },
    }
    feature = {
        "geometry": {"coordinates": [-122.6, 45.5]},
        "properties": {"OBJECTID": 7, "out": "1,234", "start": 1796058000000},
    }
    updated, [rec] = parse_custom({"features": [feature]}, feed, NOW)
    assert (rec.external_id, rec.latitude, rec.longitude, rec.meters_out) == ("7", 45.5, -122.6, 1234)
    assert rec.started_at == datetime.fromtimestamp(1796058000, timezone.utc)
    assert (rec.utility_id, rec.utility_name) == ("geo", "geo")
    assert updated == NOW  # no "updated" path: the fetch time is all we know


def test_top_level_list_and_unusable_rows():
    feed = {"slug": "flat", "url": "x", "fields": {"latitude": "lat", "longitude": "lng", "meters_out": "n"}}
    rows = [{"lat": "45.1", "lng": "-122.1", "n": "Fewer than 5"}, {"lat": None, "lng": -122}, {"lat": 95, "lng": 0}]
    _, records = parse_custom(rows, feed, NOW)
    assert [(r.latitude, r.meters_out) for r in records] == [(45.1, None)]


def test_no_outages_is_fine_but_a_wrong_mapping_is_an_error():
    assert parse_custom({"outages": [], "last_upd": ""}, PACIFIC, NOW)[1] == []
    with pytest.raises(SourceError, match="'outages'"):
        parse_custom({"renamed": []}, PACIFIC, NOW)
    with pytest.raises(SourceError, match="latitude"):
        parse_custom({"outages": [{"y": 45, "x": -122}]}, PACIFIC, NOW)


def test_unreadable_updated_time_counts_as_stale():
    assert parse_custom({"outages": [], "last_upd": "soon"}, PACIFIC, NOW)[0] is None


def test_times():
    formats, tz = PACIFIC["time_formats"], PACIFIC["timezone"]
    assert parse_when("Before 12:00 PM on 12/28", formats, tz, utc(2026, 12, 28, 17, 0)) == utc(2026, 12, 28, 20, 0)
    # no year in the text: the closest one, across New Year in both directions
    assert parse_when("Before 01:00 AM on 01/01", formats, tz, utc(2026, 12, 31, 20, 0)) == utc(2027, 1, 1, 9, 0)
    assert parse_when("11:00 PM on 12/31", formats, tz, utc(2027, 1, 1, 9, 0)) == utc(2027, 1, 1, 7, 0)
    assert parse_when("08:00 AM on 02/29", formats, tz, utc(2028, 2, 29, 17, 0)) == utc(2028, 2, 29, 16, 0)
    assert parse_when("2026-12-28T09:00:00", [], tz, NOW) == utc(2026, 12, 28, 17, 0)
    assert parse_when("2026-12-28T09:00:00Z", [], tz, NOW) == utc(2026, 12, 28, 9, 0)
    for text in ("Assessing", "", None, True):
        assert parse_when(text, formats, tz, NOW) is None


def fetch_with(monkeypatch, feed, replies):
    seen = []

    def get_json(sess, url, params=None, timeout=30):
        seen.append(url)
        if isinstance(replies[url], Exception):
            raise replies[url]
        return replies[url]

    monkeypatch.setattr("netbox_poweroutage.http.get_json", get_json)
    return CustomFeedAdapter({"timeout": 5}, feed).fetch(), seen


def test_several_urls_make_one_feed(monkeypatch):
    def page(lat, hour):
        outage = {"latitude": lat, "longitude": -122, "custOut": 2, "reported": "08:00 AM on 11/30"}
        return {"outages": [outage], "last_upd": f"Monday, November 30 0{hour}:00 AM, 2026"}

    feed = {**PACIFIC, "url": ["or", "wa"]}
    (feeds, records), seen = fetch_with(monkeypatch, feed, {"or": page(45, 9), "wa": page(46, 8)})
    assert seen == ["or", "wa"] and len(records) == 2
    [info] = feeds
    assert (info.source, info.utility_id, info.total_outages) == ("pacificpower", "14354", 2)
    assert info.last_received == utc(2026, 11, 30, 16, 0)  # as fresh as its oldest file


@pytest.mark.parametrize("missing", ["url", "fields"])
def test_incomplete_feed_reports_what_is_missing(missing):
    feed = {k: v for k, v in PACIFIC.items() if k != missing}
    with pytest.raises(SourceError, match=missing):
        CustomFeedAdapter({}, feed).fetch()


def test_bad_timezone_is_reported(monkeypatch):
    with pytest.raises(SourceError, match="Mars"):
        fetch_with(monkeypatch, {**PACIFIC, "timezone": "Mars/Base"}, {PACIFIC["url"]: {"outages": []}})


def test_feeds_join_the_source_list_ahead_of_odin():
    other = {**PACIFIC, "slug": "other"}
    cfg = with_custom_feeds({"sources": ["pge", "odin"], "custom_feeds": [PACIFIC, other]})
    assert cfg["sources"] == ["pge", "pacificpower", "other", "odin"]
    assert isinstance(get_adapter("other", cfg), CustomFeedAdapter)
    assert get_adapter("pge", cfg).slug == "pge" and get_adapter("nope", cfg) is None
    ordered = with_custom_feeds({"sources": ["odin", "pacificpower"], "custom_feeds": [PACIFIC]})
    assert ordered["sources"] == ["odin", "pacificpower"]
    assert with_custom_feeds({"sources": ["pge"], "custom_feeds": [PACIFIC]})["sources"] == ["pge", "pacificpower"]


def test_unusable_slugs_are_skipped_and_logged(caplog):
    feeds = [PACIFIC, PACIFIC, {**PACIFIC, "slug": "pge"}, {"url": "x"}, {**PACIFIC, "slug": "Bad Slug"}, "nonsense"]
    cfg = with_custom_feeds({"sources": ["pge", "odin"], "custom_feeds": feeds})
    assert cfg["sources"] == ["pge", "pacificpower", "odin"]
    assert len(caplog.records) == 5


def test_interval():
    assert CustomFeedAdapter({}, PACIFIC).min_interval_minutes() == 15
    assert CustomFeedAdapter({}, {**PACIFIC, "interval_minutes": 5}).min_interval_minutes() == 5
