from datetime import timezone

from netbox_poweroutage.sources.base import parse_time


def test_parse_time_naive_becomes_utc():
    assert parse_time("2026-11-30T14:43:50").tzinfo == timezone.utc


def test_parse_time_z_and_garbage():
    assert parse_time("2026-11-30T14:43:50Z").tzinfo == timezone.utc
    assert parse_time("Monday, November 30 09:00 AM") is None
    assert parse_time(None) is None
