"""Source-neutral outage and feed records produced by every source adapter."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class OutageRecord:
    source: str
    external_id: str
    utility_id: str
    utility_name: str
    location_kind: str  # POINT | COUNTY | ZIP | POLYGON | H3
    latitude: float | None = None
    longitude: float | None = None
    geometry: dict | None = None
    state_fips: str | None = None
    county_fips: str | None = None
    census_tract: str | None = None
    meters_out: int | None = None
    meters_served: int | None = None
    cause: str | None = None
    status: str | None = None
    started_at: datetime | None = None
    estimated_restore_at: datetime | None = None
    raw: dict = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str]:
        return (self.source, self.external_id)


@dataclass
class FeedRecord:
    source: str
    utility_id: str
    utility_name: str
    resolution: str | None = None
    last_received: datetime | None = None
    has_error: bool = False
    total_outages: int | None = None
