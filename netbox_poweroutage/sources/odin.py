"""ODIN (odin.ornl.gov) public /odi endpoints."""

import json

import requests

from .. import http
from ..records import FeedRecord, OutageRecord
from .base import OutageSourceAdapter, SourceError, parse_time


def _name(event: dict, name_type: str) -> str:
    for n in event.get("names") or []:
        if n.get("nameType") == name_type:
            return str(n.get("name"))
    return ""


def _point(map_outage: dict) -> tuple[float, float] | None:
    for key in ("dataGeometry", "outageBbox"):
        raw = map_outage.get(key)
        if not raw:
            continue
        geom = json.loads(raw) if isinstance(raw, str) else raw
        if geom.get("type") == "Point":
            lon, lat = geom["coordinates"][:2]
            return float(lat), float(lon)
    return None


def _feature_geometry(feature: dict) -> dict | None:
    if not feature:
        return None
    if feature.get("type") == "Feature":
        return feature.get("geometry")
    if "coordinates" in feature:
        return {"type": feature["type"], "coordinates": feature["coordinates"]}
    return None


def parse_odin(
    map_json: list, events_json: dict, status_json: list, state_fips: str
) -> tuple[list[FeedRecord], list[OutageRecord]]:
    by_id = {}
    county_geom = {}
    for feature in map_json:
        if feature.get("outageType") == "COUNTY":
            county_geom[str(feature.get("id"))] = _feature_geometry(feature.get("feature"))
        for outage in feature.get("outages") or []:
            for area_id in (outage.get("areaId") or "").split(","):
                if area_id:
                    by_id[area_id] = outage

    records = []
    county_only: dict[str, OutageRecord] = {}
    for event in events_json.get("outage") or []:
        eia_id = _name(event, "UtilityId")
        county = event.get("communityDescriptor")
        mrid = event.get("mrid") or event.get("MRID")
        ert = event.get("estimatedRestorationTime") or {}
        rec = OutageRecord(
            source="odin",
            external_id=mrid or f"county:{eia_id}:{county}",
            utility_id=eia_id,
            utility_name=_name(event, "UtilityName"),
            location_kind="COUNTY",
            state_fips=state_fips,
            county_fips=county,
            meters_out=event.get("metersAffected"),
            cause=event.get("cause"),
            status=event.get("statusKind"),
            started_at=parse_time(event.get("reportedStartTime")),
            estimated_restore_at=parse_time(ert.get("ert")),
            raw={"event": event},
        )
        map_outage = by_id.get(mrid) if mrid else None
        point = _point(map_outage) if map_outage else None
        if point:
            rec.location_kind = "POINT"
            rec.latitude, rec.longitude = point
            rec.census_tract = (map_outage.get("tract") or "").split(",")[0] or None
            rec.meters_served = map_outage.get("metersServed")
            rec.raw["map"] = map_outage
        else:
            rec.geometry = county_geom.get(str(county))
        if not mrid and rec.external_id in county_only:
            prev = county_only[rec.external_id]
            prev.meters_out = (prev.meters_out or 0) + (rec.meters_out or 0)
            prev.raw["events"].append(event)
            continue
        if not mrid:
            rec.raw = {"events": [event]}
            county_only[rec.external_id] = rec
        records.append(rec)

    feeds = [
        FeedRecord(
            source="odin",
            utility_id=str(s.get("eiaId")),
            utility_name=s.get("name") or "",
            resolution=s.get("dataResolution"),
            last_received=parse_time(s.get("receivedDate")),
            has_error=bool(s.get("hasError")),
            total_outages=s.get("totalOutages"),
        )
        for s in status_json
    ]
    return feeds, records


def relevant_feeds(feeds: list[FeedRecord], records: list[OutageRecord]) -> list[FeedRecord]:
    """ODIN /odi/status is nationwide; keep only utilities that have outages in the pulled states."""
    ids = {r.utility_id for r in records}
    return [f for f in feeds if f.utility_id in ids]


class OdinAdapter(OutageSourceAdapter):
    slug = "odin"

    def min_interval_minutes(self) -> int:
        return int(self.config.get("collect_interval_minutes", 5))

    def fetch(self) -> tuple[list[FeedRecord], list[OutageRecord]]:
        base = self.config.get("odin_base_url", "https://odin.ornl.gov").rstrip("/")
        timeout = int(self.config.get("timeout", 30))
        sess = http.session()
        try:
            status = http.get_json(sess, f"{base}/odi/status", timeout=timeout)
            feeds, records = [], []
            for state in self.config.get("odin_states", ["41"]):
                map_json = http.get_json(
                    sess, f"{base}/odi/map", {"stateCd": state, "scale": "NATIVE"}, timeout=timeout
                )
                events = self._events(sess, base, state, timeout)
                state_feeds, state_records = parse_odin(map_json, {"outage": events}, status, state)
                feeds = feeds or state_feeds
                records.extend(state_records)
            return relevant_feeds(feeds, records), records
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            raise SourceError(f"ODIN: {exc}") from exc

    @staticmethod
    def _events(sess, base: str, state: str, timeout: int) -> list[dict]:
        events, cursor = [], None
        for _ in range(50):  # hard stop on runaway pagination
            params = {"stateCd": state, "format": "json", "pageSize": 1000}
            if cursor:
                params["cursor"] = cursor
            page = http.get_json(sess, f"{base}/odi", params, timeout=timeout)
            events.extend(page.get("outage") or [])
            cursor = page.get("nextCursor") or page.get("cursor")
            if not cursor:
                break
        return events
