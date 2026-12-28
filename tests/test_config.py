from netbox_poweroutage import __version__, config


def test_version():
    assert __version__ == "0.2.0"


def test_defaults():
    d = config.default_settings
    assert d["sources"] == ["pge", "odin"]
    assert d["custom_feeds"] == []
    assert d["odin_states"] == ["41", "53"]
    assert d["collect_interval_minutes"] == 5 and d["pge_interval_minutes"] == 15
    assert d["default_radius_miles"] == 1 and d["stale_after_minutes"] == 60
    assert d["retention_days"] == 90 and d["tab_weight"] == 9006


def test_pge_details_on_within_1_mile():
    assert config.default_settings["pge_details"] is True
    assert config.default_settings["pge_details_radius_miles"] == 1
