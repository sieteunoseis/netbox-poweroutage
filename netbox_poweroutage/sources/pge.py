"""Portland General Electric: the public, undocumented GraphQL API behind portlandgeneral.com.

Read-only queries only. Never call mutations (reportOutage*) or account queries.
"""

import copy
import logging

import requests

from .. import http
from ..records import FeedRecord, OutageRecord
from .base import OutageSourceAdapter, SourceError, parse_time

logger = logging.getLogger(__name__)

PGE_URL = "https://api.portlandgeneral.com/pge-graphql"
PGE_EIA = "15248"
PGE_NAME = "PORTLAND GENERAL ELECTRIC CO"

ALL_EVENTS_QUERY = "query getAllOutageEvents { getAllOutageEvents }"
DETAILS_QUERY = """query getOutageEventDetails($params: OutageEventParams!) {
  getOutageEventDetails(params: $params) {
    totalCustomersImpacted
    crewDispatchedStatus
    estimatedTimeOut
    estimatedTimeOn
    cause
    lat
    long
    isStorm
    noOfReports
    eventStatus
  }
}"""


def parse_pge_events(data: dict) -> tuple[FeedRecord, list[OutageRecord]]:
    body = data["data"]["getAllOutageEvents"]
    events = body.get("events") or []
    records = [
        OutageRecord(
            source="pge",
            external_id=str(e["eventId"]),
            utility_id=PGE_EIA,
            utility_name=PGE_NAME,
            location_kind="POINT",
            latitude=float(e["lat"]),
            longitude=float(e["long"]),
            state_fips="41",
            meters_out=e.get("totalCustomersImpacted"),
            raw={"event": e},
        )
        for e in events
        if e.get("lat") not in (None, "") and e.get("long") not in (None, "")
    ]
    feed = FeedRecord(
        source="pge",
        utility_id=PGE_EIA,
        utility_name=PGE_NAME,
        resolution="POINT",
        last_received=parse_time(body.get("lastUpdateTime")),
        has_error=False,
        total_outages=len(events),
    )
    return feed, records


def parse_pge_details(record: OutageRecord, details: dict) -> OutageRecord:
    d = (details.get("data") or {}).get("getOutageEventDetails") or {}
    merged = copy.deepcopy(record)
    merged.cause = d.get("cause") or merged.cause
    merged.status = d.get("eventStatus") or merged.status
    merged.started_at = parse_time(d.get("estimatedTimeOut")) or merged.started_at
    merged.estimated_restore_at = parse_time(d.get("estimatedTimeOn")) or merged.estimated_restore_at
    merged.raw["details"] = d
    return merged


class PgeAdapter(OutageSourceAdapter):
    slug = "pge"

    def min_interval_minutes(self) -> int:
        return int(self.config.get("pge_interval_minutes", 15))

    def _post(self, sess, body: dict) -> dict:
        data = http.post_json(sess, PGE_URL, body, timeout=int(self.config.get("timeout", 30)))
        if data.get("errors"):
            raise SourceError(f"PGE: {data['errors'][0].get('message', data['errors'])}")
        return data

    def fetch(self) -> tuple[list[FeedRecord], list[OutageRecord]]:
        try:
            data = self._post(
                http.session(), {"operationName": "getAllOutageEvents", "query": ALL_EVENTS_QUERY, "variables": {}}
            )
            feed, records = parse_pge_events(data)
            return [feed], records
        except SourceError:
            raise
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            raise SourceError(f"PGE: {exc}") from exc

    def fetch_details(self, records: list[OutageRecord]) -> list[OutageRecord]:
        sess = http.session()
        out = []
        for rec in records:
            body = {
                "operationName": "getOutageEventDetails",
                "query": DETAILS_QUERY,
                "variables": {"params": {"outageEventId": rec.external_id}},
            }
            try:
                out.append(parse_pge_details(rec, self._post(sess, body)))
            except (SourceError, requests.RequestException, ValueError, KeyError, TypeError) as exc:
                logger.warning("PGE details for %s failed: %s", rec.external_id, exc)
                out.append(rec)
        return out
