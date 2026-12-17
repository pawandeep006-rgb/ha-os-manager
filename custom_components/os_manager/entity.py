"""Base entity and device info for OS Manager."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_HOST, DOMAIN
from .coordinator import OSManagerCoordinator


class OSManagerEntity(CoordinatorEntity[OSManagerCoordinator]):
    """Base entity tied to one managed host."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: OSManagerCoordinator,
        entry: ConfigEntry,
        key: str,
    ) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"

    @property
    def device_info(self) -> DeviceInfo:
        data = self.coordinator.data
        status = data.status if data else None
        name = (
            (status.hostname if status and status.hostname else None)
            or self.entry.title
            or str(self.entry.data.get(CONF_HOST, "Host"))
        )
        model = (status.os_name if status and status.os_name else None) or "Linux"
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry.entry_id)},
            name=name,
            manufacturer="Linux",
            model=model,
            sw_version=status.kernel if status else None,
        )