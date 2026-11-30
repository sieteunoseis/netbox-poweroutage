"""Base class every outage source adapter implements."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone

from ..records import FeedRecord, OutageRecord


class SourceError(Exception):
    """Any failure fetching or parsing a source. The collector keeps existing data."""


def parse_time(value) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


class OutageSourceAdapter(ABC):
    slug: str = ""

    def __init__(self, config: dict):
        self.config = config

    @abstractmethod
    def fetch(self) -> tuple[list[FeedRecord], list[OutageRecord]]:
        """Return (feeds, outages). Raise SourceError on any failure."""

    @abstractmethod
    def min_interval_minutes(self) -> int:
        """Minimum minutes between fetches."""
