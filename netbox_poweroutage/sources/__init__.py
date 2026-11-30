"""Outage source adapters, by slug."""

from .odin import OdinAdapter

REGISTRY = {OdinAdapter.slug: OdinAdapter}
