"""CPU fan entity with auto/manual/kernel preset modes."""

from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    FAN_MODE_AUTO,
    FAN_MODE_KERNEL,
    FAN_MODE_MANUAL,
    FAN_MODES,
)
from .coordinator import OSManagerCoordinator
from .entity import OSManagerEntity
from .fan_controller import FanController
from .util import fan_signal


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    controller: FanController | None = getattr(entry.runtime_data, "fan", None)
    if controller is None:
        return
    coordinator: OSManagerCoordinator = entry.runtime_data.coordinator
    async_add_entities([OSManagerFan(coordinator, entry, controller)])


class OSManagerFan(OSManagerEntity, FanEntity):
    """PWM fan controlled via an OMV-style temperature curve."""

    _attr_supported_features = (
        FanEntityFeature.SET_SPEED | FanEntityFeature.PRESET_MODE
    )

    def __init__(
        self,
        coordinator: OSManagerCoordinator,
        entry: ConfigEntry,
        controller: FanController,
    ) -> None:
        super().__init__(coordinator, entry, "fan")
        self.controller = controller
        self._attr_name = "CPU fan"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, fan_signal(self.entry.entry_id), self._handle_fan_update
            )
        )

    @callback
    def _handle_fan_update(self) -> None:
        self.async_write_ha_state()

    @property
    def percentage(self) -> int | None:
        data = self.coordinator.data
        if data is not None and data.status.fan.pwm_percent is not None:
            return data.status.fan.pwm_percent
        if self.controller.settings.mode == FAN_MODE_MANUAL:
            return self.controller.settings.manual_percentage
        return None

    @property
    def preset_mode(self) -> str | None:
        return self.controller.settings.mode

    @property
    def preset_modes(self) -> list[str] | None:
        return list(FAN_MODES)

    @property
    def speed_count(self) -> int:
        return 100

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.controller.diagnostics()

    async def async_set_percentage(self, percentage: int) -> None:
        try:
            await self.controller.async_set_percentage(percentage)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        if preset_mode not in FAN_MODES:
            raise HomeAssistantError(f"Unsupported fan preset mode: {preset_mode}")
        try:
            await self.controller.async_set_mode(preset_mode)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        if preset_mode is not None:
            await self.async_set_preset_mode(preset_mode)
        if percentage is not None:
            await self.async_set_percentage(percentage)
            return
        if preset_mode is not None:
            return
        if self.controller.settings.mode == FAN_MODE_KERNEL:
            await self.async_set_preset_mode(FAN_MODE_AUTO)
        elif self.controller.settings.mode == FAN_MODE_AUTO:
            await self.async_set_preset_mode(FAN_MODE_AUTO)
        else:
            await self.async_set_percentage(
                self.controller.settings.manual_percentage
            )

    async def async_turn_off(self, **kwargs: Any) -> None:
        raise HomeAssistantError(
            "Turning the CPU fan off is not supported; select the kernel "
            "preset to hand the fan back to the host."
        )