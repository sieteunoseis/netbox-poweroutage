from collections import Counter

import pytest

from netbox_poweroutage.sources.odin import parse_odin


@pytest.fixture
def parsed(fixture):
    return parse_odin(fixture("odin_map_or.json"), fixture("odin_events_or.json"), fixture("odin_status.json"), "41")


def test_odin_counts(parsed):
    _, recs = parsed
    assert len(recs) == 106
    assert sum(r.meters_out for r in recs) == 25402
    assert Counter(r.location_kind for r in recs) == {"POINT": 95, "COUNTY": 11}


def test_odin_point_has_coords_and_tract(parsed):
    _, recs = parsed
    points = [r for r in recs if r.location_kind == "POINT"]
    for r in points:
        assert 41.9 <= r.latitude <= 46.3
        assert -124.7 <= r.longitude <= -116.4
        assert r.census_tract and len(r.census_tract) == 11


def test_odin_utility_ids_are_eia(parsed):
    _, recs = parsed
    by_name = {r.utility_name.upper(): r.utility_id for r in recs}
    assert by_name["PACIFICORP"] == "14354"
    assert by_name["PORTLAND GENERAL ELECTRIC CO"] == "15248"


def test_odin_multi_id_area_no_double_count(parsed, fixture):
    _, recs = parsed
    meters = {r.external_id: r.meters_out for r in recs}
    multi = [o for f in fixture("odin_map_or.json") for o in f["outages"] if o["areaId"] and "," in o["areaId"]]
    assert multi
    for o in multi:
        assert sum(meters[i] for i in o["areaId"].split(",")) == o["metersOut"]


def test_odin_county_only_keys_stable(parsed):
    _, recs = parsed
    ids = [r.external_id for r in recs if r.location_kind == "COUNTY"]
    assert all(i.startswith("county:") for i in ids)
    assert len(ids) == len(set(ids))
    assert "county:4743:41003" in ids


def test_odin_county_has_geometry(parsed):
    _, recs = parsed
    county = [r for r in recs if r.location_kind == "COUNTY"]
    assert all(r.latitude is None and r.county_fips for r in county)
    assert all(r.geometry and r.geometry.get("type") in ("Polygon", "MultiPolygon") for r in county)


def test_odin_feeds(parsed, fixture):
    feeds, _ = parsed
    assert len(feeds) == len(fixture("odin_status.json"))
    assert any(f.utility_id == "15248" for f in feeds)


def test_odin_county_only_same_utility_county_merged():
    def ev(meters):
        return {
            "communityDescriptor": "53005",
            "metersAffected": meters,
            "names": [
                {"name": "BENTON PUD", "nameType": "UtilityName"},
                {"name": "1579", "nameType": "UtilityId"},
            ],
        }

    _, recs = parse_odin([], {"outage": [ev(5), ev(1)]}, [], "53")
    assert len(recs) == 1
    assert recs[0].external_id == "county:1579:53005"
    assert recs[0].meters_out == 6
    assert len(recs[0].raw["events"]) == 2


def test_relevant_feeds_only_utilities_with_records(parsed):
    from netbox_poweroutage.sources.odin import relevant_feeds

    feeds, recs = parsed
    kept = relevant_feeds(feeds, recs)
    assert {f.utility_id for f in kept} == {r.utility_id for r in recs}
    assert len(kept) < len(feeds)
