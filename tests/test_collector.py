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


def test_collect_plan_records_sources_that_ran():
    plan = plan_collection({"pge": ([FEED], []), "odin": SourceError("x")}, set())
    assert plan.ran == {"pge", "odin"}


def test_collect_plan_dedupes_upsert_keys_last_wins():
    a, b = rec("pge", "1"), rec("pge", "1")
    b.meters_out = 9
    plan = plan_collection({"pge": ([FEED], [a, b])}, set())
    assert len(plan.upsert) == 1 and plan.upsert[0].meters_out == 9


def test_fetch_source_turns_unexpected_error_into_failure():
    from netbox_poweroutage.collector import fetch_source

    class Broken:
        slug = "pge"

        def fetch(self):
            raise AttributeError("'list' object has no attribute 'get'")

    result = fetch_source(Broken())
    assert isinstance(result, Exception) and "no attribute" in str(result)
