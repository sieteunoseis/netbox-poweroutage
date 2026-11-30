from netbox_poweroutage.collector import plan_collection
from netbox_poweroutage.records import FeedRecord, OutageRecord
from netbox_poweroutage.sources.base import SourceError


def rec(source, ext):
    return OutageRecord(source, ext, "15248", "PGE", "POINT", 45.5, -122.6)


FEED = FeedRecord("pge", "15248", "PGE")


def test_collect_plan_ends_missing():
    plan = plan_collection({"pge": ([FEED], [rec("pge", "1")])}, {("pge", "1"), ("pge", "2")})
    assert plan.end_ids == {("pge", "2")}
    assert [r.external_id for r in plan.upsert] == ["1"]
    assert plan.feeds == [FEED] and plan.failed_sources == {}


def test_collect_plan_source_error_keeps_existing():
    plan = plan_collection({"pge": SourceError("timeout")}, {("pge", "1")})
    assert plan.end_ids == set()
    assert plan.failed_sources == {"pge": "timeout"}
    assert plan.upsert == []


def test_collect_plan_skipped_source_untouched():
    plan = plan_collection({"odin": ([], [])}, {("pge", "1")})
    assert ("pge", "1") not in plan.end_ids
