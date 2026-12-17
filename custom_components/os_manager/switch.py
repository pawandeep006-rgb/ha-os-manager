"""Switches for allowlisted systemd services."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_USE_SUDO, DEFAULT_USE_SUDO
from .coordinator import OSManagerCoordinator
from .entity import OSManagerEntity
from .scripts import build_service_command
from .ssh_client import OSManagerError
from .util import merged_config


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator: OSManagerCoordinator = entry.runtime_data.coordinator
    async_add_entities(
        OSManagerServiceSwitch(coordinator, entry, service)
        for service in coordinator.services
    )


class OSManagerServiceSwitch(OSManagerEntity, SwitchEntity):
    """Start/stop one configured systemd service."""

    def __init__(
        self,
        coordinator: OSManagerCoordinator,
        entry: ConfigEntry,
        service: str,
    ) -> None:
        super().__init__(coordinator, entry, f"switch_{service}")
        self.service = service
        self._attr_name = f"Service {service}"
        self._attr_icon = "mdi:cog"

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        if data is None:
            return None
        state = data.status.services.get(self.service)
        if state == "active":
            return True
        if state in ("inactive", "failed", "dead"):
            return False
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        return {
            "service": self.service,
            "raw_state": data.status.services.get(self.service) if data else None,
        }

    async def _async_service_action(self, action: str) -> None:
        use_sudo = bool(
            merged_config(self.entry).get(CONF_USE_SUDO, DEFAULT_USE_SUDO)
        )
        try:
            command = build_service_command(action, self.service, use_sudo)
            await self.entry.runtime_data.client.async_run(command)
        except (ValueError, OSManagerError) as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_service_action("start")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_service_action("stop")