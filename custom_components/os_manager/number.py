"""Fan-curve configuration numbers."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    FAN_INTERVAL_MAX,
    FAN_INTERVAL_MIN,
    SPEED_MAX,
    SPEED_MIN,
    TEMP_MAX,
    TEMP_MIN,
)
from .coordinator import OSManagerCoordinator
from .entity import OSManagerEntity
from .fan_controller import FanController
from .util import fan_signal

_NUMBERS: tuple[tuple[str, str, str | None, str | None, float, float, float, NumberDeviceClass | None, str], ...] = (
    (
        "temp_low",
        "Fan curve temp low",
        UnitOfTemperature.CELSIUS,
        "°C",
        TEMP_MIN,
        TEMP_MAX,
        1,
        NumberDeviceClass.TEMPERATURE,
        "mdi:thermometer-low",
    ),
    (
        "temp_high",
        "Fan curve temp high",
        UnitOfTemperature.CELSIUS,
        "°C",
        TEMP_MIN,
        TEMP_MAX,
        1,
        NumberDeviceClass.TEMPERATURE,
        "mdi:thermometer-high",
    ),
    (
        "speed_low",
        "Fan curve speed low",
        PERCENTAGE,
        None,
        SPEED_MIN,
        SPEED_MAX,
        1,
        None,
        "mdi:fan-chevron-down",
    ),
    (
        "speed_high",
        "Fan curve speed high",
        PERCENTAGE,
        None,
        SPEED_MIN,
        SPEED_MAX,
        1,
        None,
        "mdi:fan-chevron-up",
    ),
    (
        "interval",
        "Fan curve interval",
        UnitOfTime.SECONDS,
        None,
        FAN_INTERVAL_MIN,
        FAN_INTERVAL_MAX,
        1,
        NumberDeviceClass.DURATION,
        "mdi:timer-outline",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    controller: FanController | None = getattr(entry.runtime_data, "fan", None)
    if controller is None:
        return
    coordinator: OSManagerCoordinator = entry.runtime_data.coordinator
    async_add_entities(
        OSManagerCurveNumber(coordinator, entry, controller, spec)
        for spec in _NUMBERS
    )


class OSManagerCurveNumber(OSManagerEntity, NumberEntity):
    """One editable fan-curve parameter."""

    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: OSManagerCoordinator,
        entry: ConfigEntry,
        controller: FanController,
        spec: tuple[Any, ...],
    ) -> None:
        (
            self.field,
            name,
            unit,
            _label_unit,
            minimum,
            maximum,
            step,
            device_class,
            icon,
        ) = spec
        super().__init__(coordinator, entry, f"curve_{self.field}")
        self.controller = controller
        self._attr_name = name
        self._attr_icon = icon
        if unit is not None:
            self._attr_native_unit_of_measurement = unit
        self._attr_native_min_value = minimum
        self._attr_native_max_value = maximum
        self._attr_native_step = step
        if device_class is not None:
            self._attr_device_class = device_class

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
    def native_value(self) -> float | int:
        return getattr(self.controller.settings, self.field)

    async def async_set_native_value(self, value: float) -> None:
        try:
            await self.controller.async_update_curve(
                **{self.field: int(round(value))}
            )
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err