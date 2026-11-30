"""Outage source adapters, by slug."""

from .odin import OdinAdapter
from .pge import PgeAdapter

REGISTRY = {OdinAdapter.slug: OdinAdapter, PgeAdapter.slug: PgeAdapter}
