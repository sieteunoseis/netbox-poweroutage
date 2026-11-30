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


def _census(*coords):
    return {
        "result": {
            "addressMatches": [
                {
                    "matchedAddress": f"A{i}",
                    "coordinates": {"x": x, "y": y},
                    "geographies": {"Counties": [{"GEOID": "41051"}]},
                }
                for i, (y, x) in enumerate(coords)
            ]
        }
    }


def test_parse_census_ambiguous_far_apart_is_unmatched():
    assert parse_census(_census((45.50, -122.68), (44.05, -123.09))) is None


def test_parse_census_near_duplicates_ok():
    assert parse_census(_census((45.5000, -122.6800), (45.5004, -122.6803))) is not None


def test_nominatim_state_must_match_address():
    from netbox_poweroutage.geocode import nominatim_acceptable

    hit = parse_nominatim(
        [{"lat": "45.49", "lon": "-122.68", "display_name": "Pavilion Loop, Portland, Oregon, 97239, United States"}]
    )
    assert nominatim_acceptable("3215 SW Pavilion Loop, Portland, OR 97239", hit) is True
    far = parse_nominatim(
        [{"lat": "33.7", "lon": "-84.4", "display_name": "Tax Lot 3000, Atlanta, Georgia, United States"}]
    )
    assert nominatim_acceptable("Tax Lot 3000, Beaverton, OR 97006", far) is False
    assert nominatim_acceptable("1515 SWFifth Avenue", hit) is False  # no state token: never fall back


def test_geocode_plan_requires_state():
    plan, skipped = plan_geocode([(1, "2055 Exchange Street, Suite 230")], overwrite=False, have_coords=set())
    assert plan == {} and dict(skipped)[1] == "no state in address"
