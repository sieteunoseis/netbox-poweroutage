from netbox_poweroutage.geocode import normalize_address, parse_census, parse_nominatim, plan_geocode


def test_parse_census_match(fixture):
    r = parse_census(fixture("census_match.json"))
    assert (r.latitude, r.longitude, r.county_fips) == (45.500161, -122.684656, "41051")
    assert r.source == "census" and r.matched_address.startswith("3181 SW SAM JACKSON")


def test_parse_census_no_match(fixture):
    assert parse_census(fixture("census_nomatch.json")) is None
    assert parse_census(fixture("census_nomatch_campus.json")) is None


def test_parse_nominatim():
    r = parse_nominatim([{"lat": "45.4991", "lon": "-122.6862", "display_name": "Pavilion Loop, Portland"}])
    assert (r.latitude, r.longitude, r.county_fips, r.source) == (45.4991, -122.6862, None, "nominatim")
    assert parse_nominatim([]) is None


def test_geocode_plan_dedupes_and_skips_blank():
    sites = [
        (1, "505 NW 185th Ave, Beaverton, OR 97007"),
        (2, "505 NW 185th Ave, Beaverton, OR 97007"),
        (3, ""),
        (4, "N/A"),
        (5, "MCMC"),
        (6, "1620 E 12th St\r\nThe Dalles, OR 97058"),
    ]
    plan, skipped = plan_geocode(sites, overwrite=False, have_coords=set())
    assert plan[normalize_address(sites[0][1])] == [1, 2]
    assert plan["1620 E 12TH ST, THE DALLES, OR 97058"] == [6]
    assert {sid for sid, _ in skipped} == {3, 4, 5}
    assert dict(skipped)[5] == "unusable address" and dict(skipped)[3] == "no address"


def test_geocode_plan_respects_existing():
    plan, _ = plan_geocode([(1, "505 NW 185th Ave, Beaverton, OR 97007")], overwrite=False, have_coords={1})
    assert plan == {}
    plan, _ = plan_geocode([(1, "505 NW 185th Ave, Beaverton, OR 97007")], overwrite=True, have_coords={1})
    assert list(plan.values()) == [[1]]
