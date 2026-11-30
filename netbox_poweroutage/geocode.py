"""Turn site physical addresses into coordinates + county FIPS.

US Census geocoder first (street addresses, returns county), OpenStreetMap Nominatim as a
fallback for places the Census misses (campus loops, named buildings). Never guesses:
unusable or unmatched addresses are reported back.
"""

import re
import time
from dataclasses import dataclass

import requests

from . import http
from .geo import haversine_miles

CENSUS_ADDRESS_URL = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress"
CENSUS_COORDS_URL = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
CENSUS_PARAMS = {"benchmark": "Public_AR_Current", "vintage": "Current_Current", "layers": "Counties", "format": "json"}
AMBIGUOUS_MILES = 1.0
STATE_NAMES = {"OR": "Oregon", "WA": "Washington", "AK": "Alaska"}
STATE_TOKEN = re.compile(r",\s*(OR|WA|AK|OREGON|WASHINGTON|ALASKA)\b")
_last_nominatim = [0.0]


@dataclass
class GeoResult:
    latitude: float
    longitude: float
    county_fips: str | None
    matched_address: str
    source: str  # "census" | "nominatim"


def normalize_address(s: str) -> str:
    s = re.sub(r"\s*[\r\n]+\s*", ", ", (s or "").strip())
    s = re.sub(r",\s*,+", ",", s)
    return re.sub(r"\s+", " ", s).upper()


def _county(match: dict) -> str | None:
    counties = (match.get("geographies") or {}).get("Counties") or []
    return counties[0].get("GEOID") if counties else None


def parse_census(data: dict) -> GeoResult | None:
    matches = (data.get("result") or {}).get("addressMatches") or []
    if not matches:
        return None
    m = matches[0]
    c = m.get("coordinates") or {}
    for other in matches[1:]:  # several candidates far apart = ambiguous, don't guess
        oc = other.get("coordinates") or {}
        if haversine_miles(float(c["y"]), float(c["x"]), float(oc["y"]), float(oc["x"])) > AMBIGUOUS_MILES:
            return None
    return GeoResult(
        round(float(c["y"]), 6), round(float(c["x"]), 6), _county(m), m.get("matchedAddress", ""), "census"
    )


def parse_nominatim(data: list) -> GeoResult | None:
    if not data:
        return None
    hit = data[0]
    return GeoResult(
        round(float(hit["lat"]), 6), round(float(hit["lon"]), 6), None, hit.get("display_name", ""), "nominatim"
    )


def nominatim_acceptable(address: str, result: GeoResult) -> bool:
    """Only accept an OpenStreetMap hit in the same state the address names."""
    m = STATE_TOKEN.search(normalize_address(address))
    if not m:
        return False
    token = m.group(1)
    name = STATE_NAMES.get(token, token.title())
    return f", {name}," in f"{result.matched_address},"


def plan_geocode(
    sites: list[tuple[int, str]], overwrite: bool, have_coords: set[int]
) -> tuple[dict[str, list[int]], list[tuple[int, str]]]:
    plan: dict[str, list[int]] = {}
    skipped: list[tuple[int, str]] = []
    for site_id, address in sites:
        if site_id in have_coords and not overwrite:
            continue
        norm = normalize_address(address)
        if not norm or norm == "N/A":
            skipped.append((site_id, "no address"))
        elif not re.search(r"\d", norm):
            skipped.append((site_id, "unusable address"))
        elif not STATE_TOKEN.search(norm):
            skipped.append((site_id, "no state in address"))
        else:
            plan.setdefault(norm, []).append(site_id)
    return plan, skipped


def _county_for_point(sess, lat: float, lon: float, timeout: int) -> str | None:
    data = http.get_json(sess, CENSUS_COORDS_URL, {**CENSUS_PARAMS, "x": lon, "y": lat}, timeout=timeout)
    counties = ((data.get("result") or {}).get("geographies") or {}).get("Counties") or []
    return counties[0].get("GEOID") if counties else None


def lookup(address: str, timeout: int = 30, sess=None) -> GeoResult | None:
    """Census first, Nominatim fallback (≥1 s apart, per its usage policy). Raises on HTTP errors."""
    sess = sess or http.session()
    result = parse_census(http.get_json(sess, CENSUS_ADDRESS_URL, {**CENSUS_PARAMS, "address": address}, timeout))
    if result:
        return result
    if not STATE_TOKEN.search(normalize_address(address)):
        return None
    wait = 1.0 - (time.monotonic() - _last_nominatim[0])
    if wait > 0:
        time.sleep(wait)
    _last_nominatim[0] = time.monotonic()
    result = parse_nominatim(
        http.get_json(sess, NOMINATIM_URL, {"q": address, "format": "json", "countrycodes": "us", "limit": 1}, timeout)
    )
    if result and not nominatim_acceptable(address, result):
        return None
    if result:
        try:
            result.county_fips = _county_for_point(sess, result.latitude, result.longitude, timeout)
        except (requests.RequestException, ValueError):
            pass
    return result


def run_geocode(apply: bool = False, overwrite: bool = False, timeout: int = 30) -> dict:
    """Geocode sites. Dry run unless apply=True. Returns a report for the command and the page."""
    from dcim.models import Site
    from django.utils import timezone

    from .models import SiteLocation

    sites = list(Site.objects.only("pk", "name", "physical_address", "latitude", "longitude"))
    names = {s.pk: s.name for s in sites}
    addresses = {s.pk: s.physical_address for s in sites}
    have = {s.pk for s in sites if s.latitude is not None and s.longitude is not None}
    plan, skipped = plan_geocode([(s.pk, s.physical_address) for s in sites], overwrite, have)

    sess = http.session()
    matched, unmatched, errors = [], [], []
    for norm, ids in plan.items():
        try:
            result = lookup(addresses[ids[0]], timeout, sess)
        except (requests.RequestException, ValueError) as exc:
            errors += [(i, names[i], addresses[i], str(exc)) for i in ids]
            continue
        if not result:
            unmatched += [(i, names[i], addresses[i]) for i in ids]
            continue
        for i in ids:
            matched.append((i, names[i], addresses[i], result))
            if apply:
                Site.objects.filter(pk=i).update(latitude=result.latitude, longitude=result.longitude)
                SiteLocation.objects.update_or_create(
                    site_id=i,
                    defaults={
                        "county_fips": result.county_fips,
                        "matched_address": result.matched_address[:300],
                        "geocode_source": result.source,
                        "geocoded_at": timezone.now(),
                    },
                )
    # Sites that already had coordinates still need a county for county-level matching.
    counties_added = []
    if not overwrite:
        located = set(SiteLocation.objects.exclude(county_fips__isnull=True).values_list("site_id", flat=True))
        for s in sites:
            if s.pk in have and s.pk not in located:
                try:
                    county = _county_for_point(sess, float(s.latitude), float(s.longitude), timeout)
                except (requests.RequestException, ValueError) as exc:
                    errors.append((s.pk, s.name, s.physical_address, str(exc)))
                    continue
                counties_added.append((s.pk, s.name, county))
                if apply and county:
                    SiteLocation.objects.update_or_create(
                        site_id=s.pk,
                        defaults={"county_fips": county, "geocode_source": "census", "geocoded_at": timezone.now()},
                    )
    return {
        "applied": apply,
        "counties_added": counties_added,
        "already_had_coords": len(have) if not overwrite else 0,
        "matched": matched,
        "unmatched": unmatched,
        "skipped": [(i, names[i], addresses[i], reason) for i, reason in skipped],
        "errors": errors,
    }
