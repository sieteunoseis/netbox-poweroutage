"""
NetBox Power Outage Plugin

Collects utility power outages (Portland General Electric direct, DOE/ORNL ODIN, custom feeds) on a
schedule, matches them to NetBox sites by distance or county, and shows them on a
dashboard and a per-site map tab.
"""

from netbox.plugins import PluginConfig

__version__ = "0.2.0"


class PowerOutageConfig(PluginConfig):
    """Plugin configuration for NetBox Power Outage."""

    name = "netbox_poweroutage"
    verbose_name = "Power Outage"
    description = "Show utility power outages near NetBox sites"
    version = __version__
    author = "Jeremy Worden"
    base_url = "poweroutage"
    min_version = "4.7.7"
    max_version = "5.99"
    required_settings = []
    default_settings = {
        "sources": ["pge", "odin"],
        "custom_feeds": [],
        "odin_states": ["41", "53"],
        "odin_base_url": "https://odin.ornl.gov",
        "odin_client_id": "",
        "odin_client_secret": "",
        "collect_interval_minutes": 5,
        "pge_interval_minutes": 15,
        "pge_details": True,
        "pge_details_radius_miles": 1,
        "default_radius_miles": 1,
        "stale_after_minutes": 60,
        "retention_days": 90,
        "timeout": 30,
        "tab_weight": 9006,
        "top_level_menu": False,
        "carto_api_key": "",
    }

    def ready(self):
        super().ready()
        from . import jobs  # noqa: F401  registers the system job


config = PowerOutageConfig
