"""OS Manager: monitor and manage a Linux host over SSH from Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

try:
    import probatio as vol
except ImportError:  # pragma: no cover
    import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .const import (
    ATTR_ACTION,
    ATTR_ENTRY_ID,
    ATTR_INTERVAL,
    ATTR_MODE,
    ATTR_PERCENTAGE,
    ATTR_SERVICE,
    ATTR_SPEED_HIGH,
    ATTR_SPEED_LOW,
    ATTR_TEMP_HIGH,
    ATTR_TEMP_LOW,
    CONF_FAN_ENABLED,
    CONF_FAN_HWMON,
    CONF_SERVICES,
    CONF_USE_SUDO,
    DEFAULT_FAN_ENABLED,
    DEFAULT_FAN_HWMON,
    DEFAULT_SERVICES,
    DEFAULT_USE_SUDO,
    DOMAIN,
    FAN_INTERVAL_MAX,
    FAN_INTERVAL_MIN,
    FAN_MODE_AUTO,
    FAN_MODES,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    SERVICE_ACTIONS,
    SERVICE_RESET_FAN,
    SERVICE_SERVICE_ACTION,
    SERVICE_SET_FAN_AUTO,
    SERVICE_SET_FAN_CURVE,
    SERVICE_SET_FAN_MODE,
    SERVICE_SET_FAN_SPEED,
    SPEED_MAX,
    SPEED_MIN,
    TEMP_MAX,
    TEMP_MIN,
)
from .coordinator import OSManagerCoordinator
from .fan_controller import CONFLICT_MESSAGE, FanController
from .panel import async_register_frontend_panel, async_unregister_frontend_panel
from .scripts import build_service_command
from .ssh_client import OSManagerError, SSHClient, create_ssh_client
from .util import merged_config, parse_csv_items

LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.FAN, Platform.NUMBER, Platform.SWITCH]


@dataclass
class OSManagerRuntime:
    """Runtime objects stored on the config entry."""

    coordinator: OSManagerCoordinator
    fan: FanController | None
    client: SSHClient


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one managed host."""
    config = merged_config(entry)
    client = create_ssh_client(config)
    coordinator = OSManagerCoordinator(hass, entry, client)

    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await client.async_close()
        raise

    fan: FanController | None = None
    if bool(config.get(CONF_FAN_ENABLED, DEFAULT_FAN_ENABLED)):
        hwmon_name = (
            str(config.get(CONF_FAN_HWMON) or DEFAULT_FAN_HWMON).strip()
            or DEFAULT_FAN_HWMON
        )
        fan = FanController(
            hass,
            entry,
            client,
            coordinator,
            hwmon_name=hwmon_name,
            use_sudo=bool(config.get(CONF_USE_SUDO, DEFAULT_USE_SUDO)),
        )
        await fan.async_load()

    runtime = OSManagerRuntime(coordinator=coordinator, fan=fan, client=client)
    entry.runtime_data = runtime

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        if fan is not None:
            await fan.async_stop()
        await coordinator.async_shutdown()
        await client.async_close()
        raise

    if fan is not None:
        await fan.async_start()

    await async_register_frontend_panel(hass)
    _async_register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload one managed host and release the fan back to the kernel."""
    runtime: OSManagerRuntime = entry.runtime_data
    if runtime.fan is not None:
        try:
            await runtime.fan.async_stop()
        except Exception:  # noqa: BLE001 - never block unload on cleanup
            LOGGER.exception("Error while stopping OS Manager fan control")
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    await runtime.coordinator.async_shutdown()
    await runtime.client.async_close()
    if unloaded:
        remaining = [
            other
            for other in hass.config_entries.async_entries(DOMAIN)
            if other.entry_id != entry.entry_id
            and other.state is ConfigEntryState.LOADED
        ]
        if not remaining:
            async_unregister_frontend_panel(hass)
    return unloaded


def _resolve_entry(hass: HomeAssistant, data: dict[str, Any]) -> ConfigEntry:
    entry_id = data.get(ATTR_ENTRY_ID)
    if entry_id:
        entry = hass.config_entries.async_get_entry(str(entry_id))
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            raise ServiceValidationError(
                f"OS Manager config entry {entry_id!r} is not loaded"
            )
        return entry

    entries = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]
    if not entries:
        raise ServiceValidationError("No OS Manager host is configured")
    if len(entries) > 1:
        raise ServiceValidationError(
            "Multiple OS Manager hosts are configured; specify entry_id"
        )
    return entries[0]


def _resolve_fan(hass: HomeAssistant, data: dict[str, Any]) -> FanController:
    entry = _resolve_entry(hass, data)
    runtime: OSManagerRuntime = entry.runtime_data
    if runtime.fan is None:
        raise ServiceValidationError(
            "Fan control is disabled for this OS Manager host"
        )
    return runtime.fan


def _async_register_services(hass: HomeAssistant) -> None:
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get("services_registered"):
        return

    int_percent = vol.All(vol.Coerce(int), vol.Range(min=SPEED_MIN, max=SPEED_MAX))
    int_temp = vol.All(vol.Coerce(int), vol.Range(min=TEMP_MIN, max=TEMP_MAX))
    int_speed = vol.All(vol.Coerce(int), vol.Range(min=SPEED_MIN, max=SPEED_MAX))
    int_interval = vol.All(
        vol.Coerce(int), vol.Range(min=FAN_INTERVAL_MIN, max=FAN_INTERVAL_MAX)
    )

    async def _handle_set_fan_speed(call: ServiceCall) -> None:
        controller = _resolve_fan(hass, call.data)
        try:
            await controller.async_set_percentage(
                int(call.data[ATTR_PERCENTAGE])
            )
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async def _handle_set_fan_auto(call: ServiceCall) -> None:
        controller = _resolve_fan(hass, call.data)
        updates = {
            key: int(call.data[key])
            for key in (
                ATTR_TEMP_LOW,
                ATTR_TEMP_HIGH,
                ATTR_SPEED_LOW,
                ATTR_SPEED_HIGH,
                ATTR_INTERVAL,
            )
            if key in call.data
        }
        if controller.conflict:
            raise HomeAssistantError(CONFLICT_MESSAGE)
        try:
            if updates:
                await controller.async_update_curve(**updates)
            await controller.async_set_mode(FAN_MODE_AUTO)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async def _handle_set_fan_curve(call: ServiceCall) -> None:
        controller = _resolve_fan(hass, call.data)
        updates = {
            key: int(call.data[key])
            for key in (
                ATTR_TEMP_LOW,
                ATTR_TEMP_HIGH,
                ATTR_SPEED_LOW,
                ATTR_SPEED_HIGH,
                ATTR_INTERVAL,
            )
            if key in call.data
        }
        try:
            await controller.async_update_curve(**updates)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async def _handle_set_fan_mode(call: ServiceCall) -> None:
        controller = _resolve_fan(hass, call.data)
        try:
            await controller.async_set_mode(str(call.data[ATTR_MODE]))
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async def _handle_reset_fan(call: ServiceCall) -> None:
        controller = _resolve_fan(hass, call.data)
        await controller.async_reset()

    async def _handle_service_action(call: ServiceCall) -> None:
        entry = _resolve_entry(hass, call.data)
        runtime: OSManagerRuntime = entry.runtime_data
        config = merged_config(entry)
        allowed = set(
            parse_csv_items(config.get(CONF_SERVICES, DEFAULT_SERVICES))
        )
        service = str(call.data[ATTR_SERVICE]).strip()
        if service not in allowed:
            raise ServiceValidationError(
                f"Service {service!r} is not in the configured services allowlist"
            )
        use_sudo = bool(config.get(CONF_USE_SUDO, DEFAULT_USE_SUDO))
        try:
            command = build_service_command(
                str(call.data[ATTR_ACTION]), service, use_sudo
            )
            await runtime.client.async_run(command)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        except OSManagerError as err:
            raise HomeAssistantError(str(err)) from err
        await runtime.coordinator.async_request_refresh()

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_FAN_SPEED,
        _handle_set_fan_speed,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_ENTRY_ID): str,
                vol.Required(ATTR_PERCENTAGE): int_percent,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_FAN_AUTO,
        _handle_set_fan_auto,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_ENTRY_ID): str,
                vol.Optional(ATTR_TEMP_LOW): int_temp,
                vol.Optional(ATTR_TEMP_HIGH): int_temp,
                vol.Optional(ATTR_SPEED_LOW): int_speed,
                vol.Optional(ATTR_SPEED_HIGH): int_speed,
                vol.Optional(ATTR_INTERVAL): int_interval,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_FAN_CURVE,
        _handle_set_fan_curve,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_ENTRY_ID): str,
                vol.Required(ATTR_TEMP_LOW): int_temp,
                vol.Required(ATTR_TEMP_HIGH): int_temp,
                vol.Required(ATTR_SPEED_LOW): int_speed,
                vol.Required(ATTR_SPEED_HIGH): int_speed,
                vol.Optional(ATTR_INTERVAL): int_interval,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_FAN_MODE,
        _handle_set_fan_mode,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_ENTRY_ID): str,
                vol.Required(ATTR_MODE): vol.In(FAN_MODES),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESET_FAN,
        _handle_reset_fan,
        schema=vol.Schema({vol.Optional(ATTR_ENTRY_ID): str}),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SERVICE_ACTION,
        _handle_service_action,
        schema=vol.Schema(
            {
                vol.Optional(ATTR_ENTRY_ID): str,
                vol.Required(ATTR_SERVICE): str,
                vol.Required(ATTR_ACTION): vol.In(SERVICE_ACTIONS),
            }
        ),
    )
    domain_data["services_registered"] = True