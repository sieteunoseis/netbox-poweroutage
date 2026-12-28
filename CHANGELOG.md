# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-28

### Added
- `custom_feeds` setting: add any number of utilities that publish a JSON list of outages with coordinates (including GeoJSON and ArcGIS-style output), with no code. The README has a working Pacific Power example

### Changed
- Requires NetBox 4.7.7, the version tested against

## [0.1.1] - 2026-11-30

### Added
- `carto_api_key` setting: when set, maps use keyed CARTO basemaps (Voyager light, Dark Matter dark); unset keeps the previous OpenStreetMap/CARTO tiles

## [0.1.0] - 2026-11-30

### Added
- Background collector (NetBox system job, every 5 minutes) storing outages, utility feed freshness and site matches
- Portland General Electric source (public GraphQL API behind portlandgeneral.com, polled every 15 minutes)
- ODIN source (public `/odi` status, map and event endpoints; Oregon and Washington by default)
- Source priority: a fresh higher-priority feed suppresses lower-priority data for the same utility
- Distance matching up to 5 miles (only changed matches are written each run) and county matching for county-level reports
- Power Outages dashboard with radius selector (½/1/2/5 mi, default 1), map and feed freshness table
- Power Outage tab on every site with map (radius ring, outage dots sized by customers out) and outage list
- Geocode Sites page and `geocode_sites` command (US Census geocoder, OpenStreetMap fallback; dry run by default)
- `collect_outages` command and Refresh now button
- Read-only REST API: outages, site-outages, feeds
