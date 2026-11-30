import pytest

from netbox_poweroutage.geo import haversine_miles, within


def test_haversine_brb_to_cls():
    assert haversine_miles(45.500509, -122.686345, 45.501687, -122.671657) == pytest.approx(0.72, abs=0.02)


def test_haversine_zero():
    assert haversine_miles(45.5, -122.6, 45.5, -122.6) == 0.0


def test_within_inclusive_boundary():
    assert within(10.0, 10) is True
    assert within(10.0001, 10) is False
