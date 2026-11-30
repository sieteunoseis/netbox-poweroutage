from datetime import datetime, timezone

import pytest

from netbox_poweroutage.sources import pge
from netbox_poweroutage.sources.pge import PgeAdapter, parse_pge_details, parse_pge_events


@pytest.fixture
def parsed(fixture):
    return parse_pge_events(fixture("pge_all_events.json"))


def test_pge_counts(parsed):
    feed, recs = parsed
    assert len(recs) == 453
    assert sum(r.meters_out for r in recs) == 24028
    assert feed.last_received == datetime(2026, 11, 30, 17, 6, 35, tzinfo=timezone.utc)
    assert feed.total_outages == 453 and feed.utility_id == "15248"


def test_pge_records_are_points(parsed):
    _, recs = parsed
    assert all(r.location_kind == "POINT" and r.utility_id == "15248" and r.source == "pge" for r in recs)
    assert all(isinstance(r.latitude, float) and isinstance(r.longitude, float) for r in recs)


def test_pge_details_merge(parsed, fixture):
    _, recs = parsed
    merged = parse_pge_details(recs[0], fixture("pge_event_details.json"))
    assert merged.cause == "Under Investigation"
    assert merged.estimated_restore_at == datetime(2026, 11, 30, 20, 0, tzinfo=timezone.utc)
    assert merged.status == "NEW"
    assert merged.raw["details"]["crewDispatchedStatus"] == "Pending Assignment"
    assert merged.external_id == recs[0].external_id
    assert recs[0].cause is None  # original untouched


class FakeSession:
    def __init__(self, all_events, details):
        self.bodies, self.all_events, self.details = [], all_events, details
        self.headers = {}

    def post(self, url, json, timeout):
        self.bodies.append(json)
        payload = self.all_events if json["operationName"] == "getAllOutageEvents" else self.details

        class R:
            def raise_for_status(self):
                pass

            def json(self):
                return payload

        return R()


def test_pge_adapter_never_sends_mutation(fixture, monkeypatch):
    fake = FakeSession(fixture("pge_all_events.json"), fixture("pge_event_details.json"))
    monkeypatch.setattr(pge.http, "session", lambda: fake)
    adapter = PgeAdapter({})
    feeds, recs = adapter.fetch()
    adapter.fetch_details(recs[:2])
    assert len(fake.bodies) == 3
    assert all(b["query"].lstrip().startswith("query ") for b in fake.bodies)
    assert fake.bodies[1]["variables"] == {"params": {"outageEventId": recs[0].external_id}}


def test_pge_details_live_shape_blank_restore(parsed, fixture):
    _, recs = parsed
    merged = parse_pge_details(recs[0], fixture("pge_event_details_live.json"))
    assert merged.cause == "Under Investigation" and merged.status == "S-NEW"
    assert merged.estimated_restore_at is None
    assert merged.started_at == datetime(2026, 11, 30, 16, 50, 28, tzinfo=timezone.utc)
