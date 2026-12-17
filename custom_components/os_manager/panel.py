"""Sidebar panel and websocket API for OS Manager."""

from __future__ import annotations

from pathlib import Path
from typing import Any

try:
    import probatio as vol
except ImportError:  # pragma: no cover
    import voluptuous as vol

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_FAN_ENABLED,
    CONF_HOST,
    CONF_USE_SUDO,
    DEFAULT_FAN_ENABLED,
    DEFAULT_USE_SUDO,
    DOMAIN,
)
from .util import merged_config, unique_id_suffix

PANEL_URL = "os-manager"
PANEL_COMPONENT = "os-manager-panel"
PANEL_STATIC_URL = f"/{DOMAIN}_static"
PANEL_JS_FILE = "os-manager-panel.js"
PANEL_TITLE = "OS Manager"
PANEL_ICON = "mdi:server-cog"


async def async_register_frontend_panel(hass: HomeAssistant) -> None:
    """Register the static panel assets, websocket command and sidebar panel."""
    domain_data = hass.data.setdefault(DOMAIN, {})

    if not domain_data.get("static_registered"):
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(
                    PANEL_STATIC_URL,
                    str(Path(__file__).parent / "frontend"),
                    cache_headers=False,
                )
            ]
        )
        websocket_api.async_register_command(hass, ws_panel_data)
        domain_data["static_registered"] = True

    if not frontend.async_panel_exists(hass, PANEL_URL):
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL,
            webcomponent_name=PANEL_COMPONENT,
            sidebar_title=PANEL_TITLE,
            sidebar_icon=PANEL_ICON,
            module_url=f"{PANEL_STATIC_URL}/{PANEL_JS_FILE}",
            require_admin=True,
        )


@callback
def async_unregister_frontend_panel(hass: HomeAssistant) -> None:
    """Remove the sidebar panel (static assets remain until restart)."""
    frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)


def _entity_map(
    registry: er.EntityRegistry, entry_id: str
) -> dict[str, dict[str, str]]:
    """Map domain -> unique-id suffix -> entity_id for one config entry."""
    entities: dict[str, dict[str, str]] = {}
    for reg_entry in registry.entities.values():
        if reg_entry.config_entry_id != entry_id:
            continue
        suffix = unique_id_suffix(entry_id, reg_entry.unique_id)
        entities.setdefault(reg_entry.domain, {})[suffix] = reg_entry.entity_id
    return entities


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/panel_data"}
)
@callback
def ws_panel_data(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return panel bootstrap data for all loaded OS Manager hosts."""
    registry = er.async_get(hass)
    entries: list[dict[str, Any]] = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is not ConfigEntryState.LOADED:
            continue
        runtime = getattr(entry, "runtime_data", None)
        if runtime is None:
            continue
        config = merged_config(entry)
        fan = getattr(runtime, "fan", None)
        coordinator = getattr(runtime, "coordinator", None)
        entries.append(
            {
                "entry_id": entry.entry_id,
                "title": entry.title,
                "host": config.get(CONF_HOST),
                "use_sudo": bool(config.get(CONF_USE_SUDO, DEFAULT_USE_SUDO)),
                "fan_enabled": bool(
                    config.get(CONF_FAN_ENABLED, DEFAULT_FAN_ENABLED)
                ),
                "lan_interface": getattr(
                    coordinator, "lan_interface", config.get("lan_interface", "eth0")
                ),
                "wifi_interface": getattr(
                    coordinator, "wifi_interface", config.get("wifi_interface", "wlan0")
                ),
                "fan": fan.diagnostics() if fan is not None else None,
                "entities": _entity_map(registry, entry.entry_id),
            }
        )
    connection.send_result(msg["id"], {"entries": entries})