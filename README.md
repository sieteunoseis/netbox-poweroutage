# NetBox Power Outage

A NetBox plugin that shows utility power outages near your sites.

- **Dashboard** — every site with active outages within a chosen radius (½, 1, 2 or 5 miles; default 1), with a map and a utility feed freshness table.
- **Site tab** — a "Power Outage" tab on each site with a map (site pin, radius ring, outage dots sized by customers out) and a list of nearby outages.
- **Background collector** — a NetBox system job pulls outages every few minutes and stores them; pages never call the outage sources directly.
- **Geocode Sites** — a page listing sites without coordinates, and a `geocode_sites` command that fills in site latitude/longitude from the physical address (US Census geocoder, OpenStreetMap fallback).
- **Read-only REST API** — outages, site matches and feeds.

## Data sources

| Source | Coverage | Notes |
|--------|----------|-------|
| `pge` | Portland General Electric | Uses the public, **undocumented** GraphQL API behind portlandgeneral.com's outage map. Read-only queries only, polled every 15 minutes by default. It may change without notice. |
| `odin` | Utilities reporting to [ODIN](https://odin.ornl.gov) (DOE / ORNL) | Public `/odi` endpoints, no account needed. Some utilities report exact points, others county-level only. |
| *your own* | Any utility with a public JSON outage file | See [Custom feeds](#custom-feeds). |

Sources are tried in priority order (`sources` setting). When a higher-priority source covers a utility and its feed is fresh, lower-priority data for that utility is not used for matching. If that feed goes stale, the lower-priority data is used again.

Outage locations are approximate. County-level reports match every site in that county.

## Scope

This plugin is **Oregon-focused** today: the PGE source and the ODIN states default to Oregon and Washington, and it was built for an Oregon network. Other utilities or regions can be added with [custom feeds](#custom-feeds). A source that needs a login, a non-JSON format or county-level data needs an adapter in `netbox_poweroutage/sources/`.

## Requirements

- NetBox 4.7.7 or later
- A running NetBox worker (`rqworker`) for the scheduled collector

## Installation

```bash
pip install netbox-poweroutage
```

```python
# configuration.py / plugins.py
PLUGINS = ["netbox_poweroutage"]
PLUGINS_CONFIG = {"netbox_poweroutage": {}}
```

Then run `manage.py migrate` and restart NetBox.

## Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `sources` | `["pge", "odin"]` | Enabled sources, in priority order |
| `custom_feeds` | `[]` | More utilities, described in settings; see [Custom feeds](#custom-feeds) |
| `odin_states` | `["41", "53"]` | FIPS state codes to pull from ODIN (Oregon, Washington) |
| `odin_base_url` | `https://odin.ornl.gov` | ODIN base URL |
| `odin_client_id` / `odin_client_secret` | `""` | Reserved for authenticated ODIN endpoints (unused in 0.1.0) |
| `collect_interval_minutes` | `5` | System job interval |
| `pge_interval_minutes` | `15` | Minimum minutes between PGE polls |
| `pge_details` | `True` | Fetch cause / crew status / estimated restore for PGE outages near a site (one extra call per outage, refreshed every 15 minutes) |
| `pge_details_radius_miles` | `1` | Only PGE outages within this distance of a site get detail lookups |
| `default_radius_miles` | `1` | Default radius on the dashboard and site tab |
| `stale_after_minutes` | `60` | A utility feed older than this is flagged stale |
| `retention_days` | `90` | Ended outages older than this are purged |
| `timeout` | `30` | HTTP timeout in seconds |
| `tab_weight` | `9006` | Site tab ordering weight |
| `top_level_menu` | `False` | Show a top-level menu instead of items under Plugins |
| `carto_api_key` | `""` | CARTO Basemaps key; when set, maps use keyed Voyager (light) / Dark Matter (dark) tiles |

## Custom feeds

Add as many utilities as you like. Each needs a public JSON file that lists outages with a latitude and longitude. This example is Pacific Power in Oregon and Washington:

```python
PLUGINS_CONFIG = {
    "netbox_poweroutage": {
        "custom_feeds": [
            {
                "slug": "pacificpower",
                "utility_id": "14354",
                "utility_name": "Pacific Power",
                "url": [
                    "https://www.pacificpower.net/etc/pcorp/datafiles/outagemap/mapOR.json",
                    "https://www.pacificpower.net/etc/pcorp/datafiles/outagemap/mapWA.json",
                ],
                "list": "outages",
                "fields": {
                    "latitude": "latitude",
                    "longitude": "longitude",
                    "meters_out": "custOut",
                    "cause": "cause",
                    "status": "crewStatus",
                    "started_at": "reported",
                    "estimated_restore_at": "etr",
                },
                "updated": "last_upd",
                "time_formats": [
                    "Before %I:%M %p on %m/%d",
                    "%I:%M %p on %m/%d",
                    "%A, %B %d %I:%M %p, %Y",
                ],
                "timezone": "America/Los_Angeles",
            },
            # {"slug": "another-utility", ...},
        ],
    }
}
```

| Key | Required | Description |
|-----|----------|-------------|
| `slug` | yes | Unique short name: up to 32 of `a-z`, `0-9`, `-`, `_` |
| `url` | yes | One URL or a list of URLs with the same layout |
| `fields` | yes | Where each value is in an outage. `latitude` and `longitude` are required; `external_id`, `meters_out`, `cause`, `status`, `started_at` and `estimated_restore_at` are optional |
| `list` | no | Where the list of outages is. Leave out when the file itself is the list |
| `utility_id` | no | The utility's EIA number (defaults to `slug`). Use the real one, so the same utility in ODIN is not counted twice |
| `utility_name` | no | Name shown in NetBox (defaults to `slug`) |
| `updated` | no | Where the file's own update time is. Without it, the time of the last successful fetch is used |
| `time_formats` | no | Python `strptime` formats for times that are not ISO 8601 or epoch. Text without a year gets the closest one; text that matches nothing is left blank |
| `timezone` | no | Time zone for times without one (default `UTC`) |
| `interval_minutes` | no | Minimum minutes between fetches (default 15) |

- Paths are dotted, and numbers pick from a list: for GeoJSON use `"list": "features"`, `"latitude": "geometry.coordinates.1"`, `"longitude": "geometry.coordinates.0"`.
- Custom feeds rank just ahead of `odin`. To change that, put their slugs in `sources`.
- A feed that fails, or whose layout changes, shows its error on the dashboard and keeps its last outages. Other feeds are not affected.
- Set the same feeds on every NetBox instance that shares a database.

## Commands

```bash
python manage.py collect_outages [--force]
python manage.py geocode_sites [--apply] [--overwrite]
```

`geocode_sites` is a dry run unless `--apply` is given, and lists every address it could not match.

## Support

If you find this plugin helpful, consider supporting development:

[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-support-yellow?style=flat&logo=buy-me-a-coffee)](https://buymeacoffee.com/automatebldrs)

## License

Apache-2.0
