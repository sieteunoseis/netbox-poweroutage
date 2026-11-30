"""Navigation menu items for NetBox Power Outage."""

from django.conf import settings
from netbox.plugins import PluginMenu, PluginMenuItem

_items = (
    PluginMenuItem(
        link="plugins:netbox_poweroutage:dashboard", link_text="Power Outages", permissions=["dcim.view_site"]
    ),
    PluginMenuItem(
        link="plugins:netbox_poweroutage:geocode", link_text="Geocode Sites", permissions=["dcim.change_site"]
    ),
)

_menu = PluginMenu(label="Power Outage", groups=(("Power", _items),), icon_class="mdi mdi-flash-alert")

# top_level_menu=False puts this plugin's items under the shared "Plugins" menu
if settings.PLUGINS_CONFIG.get("netbox_poweroutage", {}).get("top_level_menu", False):
    menu = _menu
else:
    menu_items = _items
