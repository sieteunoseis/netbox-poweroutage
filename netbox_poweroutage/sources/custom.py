"""Outage feeds described entirely in settings: any public JSON file listing outages with coordinates."""

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests

from .. import http
from ..records import FeedRecord, OutageRecord
from .base import OutageSourceAdapter, SourceError

DEFAULT_INTERVAL_MINUTES = 15


def dig(data, path: str):
    """Value at a dotted path ("properties.id", "geometry.coordinates.1"), or None. "" is data itself."""
    for part in path.split(".") if path else []:
        if isinstance(data, dict):
            data = data.get(part)
        elif isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        else:
            return None
    return data


def parse_when(value, formats: list[str], tz: str, now: datetime) -> datetime | None:
    """Epoch seconds or milliseconds, ISO 8601, or one of `formats`. Unreadable text ("Assessing") is None."""
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, timezone.utc)
    zone, text = ZoneInfo(tz), str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=zone)).astimezone(timezone.utc)
    except ValueError:
        pass
    for fmt in formats:
        if "%Y" in fmt or "%y" in fmt:
            attempts = [(text, fmt)]
        else:  # no year in the text: try the years around now and keep the closest
            attempts = [(f"{text} {now.year + delta}", f"{fmt} %Y") for delta in (-1, 0, 1)]
        found = []
        for candidate, candidate_format in attempts:
            try:
                parsed = datetime.strptime(candidate, candidate_format)
            except ValueError:
                continue
            found.append((parsed if parsed.tzinfo else parsed.replace(tzinfo=zone)).astimezone(timezone.utc))
        if found:
            return min(found, key=lambda t: abs(t - now))
    return None


def _count(value) -> int | None:
    text = str(value if value is not None else "").replace(",", "").strip()
    return int(float(text)) if re.fullmatch(r"\d+(\.\d+)?", text) else None


def _coordinate(value, limit: int) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if abs(number) <= limit else None


def _text(value) -> str | None:
    return str(value) if value not in (None, "") else None


def parse_custom(data, feed: dict, now: datetime) -> tuple[datetime | None, list[OutageRecord]]:
    """(when the utility last updated the file, its outages)."""
    fields = feed["fields"]
    formats, tz = feed.get("time_formats") or [], feed.get("timezone") or "UTC"
    rows = dig(data, feed.get("list") or "")
    if not isinstance(rows, list):
        raise SourceError(f"no list of outages at {feed.get('list') or ''!r}")

    records = []
    for row in rows:

        def get(name, row=row):
            return dig(row, fields[name]) if fields.get(name) else None

        latitude, longitude = _coordinate(get("latitude"), 90), _coordinate(get("longitude"), 180)
        if latitude is None or longitude is None:
            continue
        external_id = _text(get("external_id")) or f"{latitude:.5f},{longitude:.5f} {get('started_at') or ''}".strip()
        records.append(
            OutageRecord(
                source=feed["slug"],
                external_id=external_id[:200],
                utility_id=str(feed.get("utility_id") or feed["slug"]),
                utility_name=feed.get("utility_name") or feed["slug"],
                location_kind="POINT",
                latitude=latitude,
                longitude=longitude,
                meters_out=_count(get("meters_out")),
                cause=_text(get("cause")),
                status=_text(get("status")),
                started_at=parse_when(get("started_at"), formats, tz, now),
                estimated_restore_at=parse_when(get("estimated_restore_at"), formats, tz, now),
                raw=row,
            )
        )
    if rows and not records:  # a changed layout must not look like "every outage ended"
        raise SourceError(f"none of {len(rows)} outages has a usable latitude and longitude; check `fields`")
    updated = parse_when(dig(data, feed["updated"]), formats, tz, now) if feed.get("updated") else now
    return updated, records


class CustomFeedAdapter(OutageSourceAdapter):
    def __init__(self, config: dict, feed: dict):
        super().__init__(config)
        self.feed = feed
        self.slug = feed["slug"]

    def min_interval_minutes(self) -> int:
        return int(self.feed.get("interval_minutes", DEFAULT_INTERVAL_MINUTES))

    def fetch(self) -> tuple[list[FeedRecord], list[OutageRecord]]:
        feed = self.feed
        missing = [key for key in ("url", "fields") if not feed.get(key)]
        if missing:
            raise SourceError(f"{self.slug}: custom feed needs {', '.join(missing)}")
        urls = [feed["url"]] if isinstance(feed["url"], str) else feed["url"]
        now, sess = datetime.now(timezone.utc), http.session()
        updates, records = [], []
        try:
            ZoneInfo(feed.get("timezone") or "UTC")  # report a typo even when there is nothing to parse
            for url in urls:
                data = http.get_json(sess, url, timeout=int(self.config.get("timeout", 30)))
                updated, found = parse_custom(data, feed, now)
                updates.append(updated)
                records.extend(found)
        except (SourceError, requests.RequestException, LookupError, ValueError, TypeError, OSError) as exc:
            raise SourceError(f"{self.slug}: {exc}") from exc
        return [
            FeedRecord(
                source=self.slug,
                utility_id=str(feed.get("utility_id") or self.slug),
                utility_name=feed.get("utility_name") or self.slug,
                resolution="POINT",
                # Only as fresh as the oldest file; a file with an unreadable time counts as stale.
                last_received=None if None in updates else min(updates),
                total_outages=len(records),
            )
        ], records
