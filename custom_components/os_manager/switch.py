"""Switches for services, network interfaces and Bluetooth."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_USE_SUDO, DEFAULT_USE_SUDO
from .coordinator import OSManagerCoordinator
from .entity import OSManagerEntity
from .parsers import InterfaceInfo
from .scripts import (
    build_bluetooth_power_command,
    build_link_command,
    build_service_command,
)
from .ssh_client import OSManagerError
from .util import merged_config


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator: OSManagerCoordinator = entry.runtime_data.coordinator
    entities: list[Any] = [
        OSManagerServiceSwitch(coordinator, entry, service)
        for service in coordinator.services
    ]
    entities.extend(
        [
            OSManagerNetworkSwitch(
                coordinator,
                entry,
                "network_lan",
                "LAN interface",
                coordinator.lan_interface,
                "mdi:lan",
            ),
            OSManagerNetworkSwitch(
                coordinator,
                entry,
                "network_wifi",
                "WiFi interface",
                coordinator.wifi_interface,
                "mdi:wifi",
            ),
            OSManagerBluetoothSwitch(coordinator, entry),
        ]
    )
    async_add_entities(entities)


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

class OSManagerNetworkSwitch(OSManagerEntity, SwitchEntity):
    """Administratively enable or disable a configured network interface."""

    def __init__(
        self,
        coordinator: OSManagerCoordinator,
        entry: ConfigEntry,
        key: str,
        name: str,
        interface: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator, entry, key)
        self.interface = interface
        self._attr_name = name
        self._attr_icon = icon

    def _info(self) -> InterfaceInfo | None:
        data = self.coordinator.data
        if data is None:
            return None
        return data.status.interfaces.get(self.interface)

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        info = self._info()
        return bool(info and info.exists)

    @property
    def is_on(self) -> bool | None:
        info = self._info()
        if info is None or not info.exists:
            return None
        return info.admin_up

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = self._info()
        if info is None:
            return {"interface": self.interface, "exists": False}
        return {
            "interface": self.interface,
            "exists": info.exists,
            "admin_up": info.admin_up,
            "operstate": info.operstate,
            "carrier": info.carrier,
            "addresses": list(info.addresses),
            "ssid": info.ssid,
        }

    async def _async_set_link(self, up: bool) -> None:
        if not self.available:
            raise HomeAssistantError(
                f"Network interface {self.interface!r} is not available on the host"
            )
        use_sudo = bool(
            merged_config(self.entry).get(CONF_USE_SUDO, DEFAULT_USE_SUDO)
        )
        try:
            command = build_link_command(self.interface, up, use_sudo)
            await self.entry.runtime_data.client.async_run(command)
        except (ValueError, OSManagerError) as err:
            raise HomeAssistantError(str(err)) from err
        if not up:
            # The down action is detached by one second so the SSH reply can
            # return before the link goes away.
            await asyncio.sleep(1.5)
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set_link(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set_link(False)


class OSManagerBluetoothSwitch(OSManagerEntity, SwitchEntity):
    """Power the host Bluetooth adapter on or off."""

    _attr_name = "Bluetooth"
    _attr_icon = "mdi:bluetooth"

    def __init__(self, coordinator: OSManagerCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "bluetooth")

    def _info(self):
        data = self.coordinator.data
        return None if data is None else data.status.bluetooth

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        info = self._info()
        return bool(info and info.available)

    @property
    def is_on(self) -> bool | None:
        info = self._info()
        if info is None:
            return None
        if not info.available:
            return None
        return info.powered

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = self._info()
        if info is None:
            return {"available": False, "powered": None, "adapter": None}
        return {
            "available": info.available,
            "powered": info.powered,
            "adapter": info.adapter,
        }

    async def _async_set_power(self, power_on: bool) -> None:
        info = self._info()
        if info is None or not info.available:
            raise HomeAssistantError(
                "Bluetooth is not available on the host "
                "(BlueZ bluetoothctl and a Bluetooth adapter are required)"
            )
        use_sudo = bool(
            merged_config(self.entry).get(CONF_USE_SUDO, DEFAULT_USE_SUDO)
        )
        try:
            command = build_bluetooth_power_command(power_on, use_sudo)
            await self.entry.runtime_data.client.async_run(command, timeout=40)
        except (ValueError, OSManagerError) as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set_power(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set_power(False)
