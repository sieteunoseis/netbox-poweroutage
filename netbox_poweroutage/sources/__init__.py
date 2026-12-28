"""Outage source adapters, by slug: the built-in ones plus any `custom_feeds` from settings."""

import logging
import re

from .base import OutageSourceAdapter
from .custom import CustomFeedAdapter
from .odin import OdinAdapter
from .pge import PgeAdapter

logger = logging.getLogger(__name__)

REGISTRY = {OdinAdapter.slug: OdinAdapter, PgeAdapter.slug: PgeAdapter}
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


def _usable_feeds(feeds) -> dict[str, dict]:
    usable = {}
    for feed in feeds or []:
        slug = feed.get("slug") if isinstance(feed, dict) else None
        if not isinstance(slug, str) or not SLUG.fullmatch(slug):
            logger.error("Custom outage feed ignored: slug %r must be 1-32 of a-z, 0-9, - and _", slug)
        elif slug in REGISTRY or slug in usable:
            logger.error("Custom outage feed ignored: slug %r is already in use", slug)
        else:
            usable[slug] = feed
    return usable


def with_custom_feeds(cfg: dict) -> dict:
    """cfg with usable custom feeds only, each in `sources`: where listed, else just ahead of ODIN."""
    feeds = _usable_feeds(cfg.get("custom_feeds"))
    sources = list(cfg["sources"])
    at = sources.index(OdinAdapter.slug) if OdinAdapter.slug in sources else len(sources)
    sources[at:at] = [slug for slug in feeds if slug not in sources]
    return {**cfg, "sources": sources, "custom_feeds": list(feeds.values())}


def get_adapter(slug: str, cfg: dict) -> OutageSourceAdapter | None:
    if slug in REGISTRY:
        return REGISTRY[slug](cfg)
    feed = next((f for f in cfg.get("custom_feeds") or [] if f["slug"] == slug), None)
    return CustomFeedAdapter(cfg, feed) if feed else None
