"""Host health sensors for OS Manager."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_HOST, DOMAIN, FAN_MODE_MANUAL, FAN_MODES
from .coordinator import OSManagerCoordinator, OSManagerData
from .entity import OSManagerEntity
from .fan_controller import FanController
from .parsers import InterfaceInfo
from .util import fan_signal

ValueFn = Callable[[OSManagerData], Any]
AttrsFn = Callable[[OSManagerData], dict[str, Any]]


class OSManagerSensor(OSManagerEntity, SensorEntity):
    """Generic sensor backed by coordinator data."""

    def __init__(
        self,
        coordinator: OSManagerCoordinator,
        entry: ConfigEntry,
        key: str,
        name: str,
        value_fn: ValueFn,
        *,
        native_unit_of_measurement: str | None = None,
        device_class: SensorDeviceClass | None = None,
        state_class: SensorStateClass | None = None,
        entity_category: EntityCategory | None = None,
        icon: str | None = None,
        suggested_display_precision: int | None = None,
        attributes_fn: AttrsFn | None = None,
    ) -> None:
        super().__init__(coordinator, entry, key)
        self._attr_name = name
        self._value_fn = value_fn
        self._attributes_fn = attributes_fn
        if native_unit_of_measurement is not None:
            self._attr_native_unit_of_measurement = native_unit_of_measurement
        if device_class is not None:
            self._attr_device_class = device_class
        if state_class is not None:
            self._attr_state_class = state_class
        if entity_category is not None:
            self._attr_entity_category = entity_category
        if icon is not None:
            self._attr_icon = icon
        if suggested_display_precision is not None:
            self._attr_suggested_display_precision = suggested_display_precision

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data
        if data is None:
            return None
        return self._value_fn(data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if self._attributes_fn is None:
            return {}
        data = self.coordinator.data
        if data is None:
            return {}
        return self._attributes_fn(data)


def _interface_state(info: InterfaceInfo | None) -> str:
    if info is None or not info.exists:
        return "missing"
    if info.admin_up is False:
        return "disabled"
    if info.addresses:
        return info.addresses[0]
    if info.operstate and info.operstate != "unknown":
        return info.operstate
    return "down"


def _interface_attributes(
    interfaces: dict[str, InterfaceInfo], interface: str
) -> dict[str, Any]:
    info = interfaces.get(interface)
    if info is None:
        return {
            "interface": interface,
            "exists": False,
            "admin_up": None,
            "operstate": None,
            "carrier": None,
            "addresses": [],
            "ssid": None,
        }
    return {
        "interface": interface,
        "exists": info.exists,
        "admin_up": info.admin_up,
        "operstate": info.operstate,
        "carrier": info.carrier,
        "addresses": list(info.addresses),
        "ssid": info.ssid,
    }


def _scheduled_shutdown_state(data: OSManagerData) -> str:
    epoch = data.status.scheduled_shutdown_epoch
    if epoch is None:
        return "none"
    try:
        return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return "none"


def _scheduled_shutdown_attributes(data: OSManagerData) -> dict[str, Any]:
    epoch = data.status.scheduled_shutdown_epoch
    if epoch is None:
        return {"active": False}
    return {"active": True, "epoch": epoch}


class OSManagerFanModeSensor(OSManagerEntity, SensorEntity):
    """Fan control mode sensor that also listens for fan setting changes."""

    _attr_icon = "mdi:fan-auto"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: OSManagerCoordinator,
        entry: ConfigEntry,
        controller: FanController,
    ) -> None:
        super().__init__(coordinator, entry, "fan_mode")
        self.controller = controller
        self._attr_name = "Fan control mode"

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
    def native_value(self) -> str:
        return self.controller.settings.mode

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.controller.diagnostics()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator: OSManagerCoordinator = entry.runtime_data.coordinator
    controller: FanController | None = getattr(entry.runtime_data, "fan", None)

    entities: list[SensorEntity] = [
        OSManagerSensor(
            coordinator,
            entry,
            "hostname",
            "Hostname",
            lambda d: d.status.hostname,
            icon="mdi:server-network",
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "os_name",
            "Operating system",
            lambda d: d.status.os_name,
            icon="mdi:linux",
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "kernel",
            "Kernel",
            lambda d: d.status.kernel,
            icon="mdi:chip",
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "uptime",
            "Uptime",
            lambda d: d.status.uptime,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            device_class=SensorDeviceClass.DURATION,
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:clock-outline",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "load_1m",
            "Load average 1 min",
            lambda d: round(d.status.load1, 2) if d.status.load1 is not None else None,
            icon="mdi:gauge",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "load_5m",
            "Load average 5 min",
            lambda d: round(d.status.load5, 2) if d.status.load5 is not None else None,
            icon="mdi:gauge",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "load_15m",
            "Load average 15 min",
            lambda d: round(d.status.load15, 2) if d.status.load15 is not None else None,
            icon="mdi:gauge",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "cpu_usage",
            "CPU usage",
            lambda d: d.cpu_usage,
            native_unit_of_measurement=PERCENTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
            icon="mdi:cpu-64-bit",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "memory_usage",
            "Memory usage",
            lambda d: d.status.mem_percent,
            native_unit_of_measurement=PERCENTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
            icon="mdi:memory",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "swap_usage",
            "Swap usage",
            lambda d: d.status.swap_percent,
            native_unit_of_measurement=PERCENTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
            icon="mdi:swap-horizontal",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "cpu_temperature",
            "CPU temperature",
            lambda d: round(d.status.temp_c, 1) if d.status.temp_c is not None else None,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
            icon="mdi:thermometer",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "fan_rpm",
            "Fan speed",
            lambda d: d.status.fan.rpm,
            native_unit_of_measurement="RPM",
            state_class=SensorStateClass.MEASUREMENT,
            icon="mdi:fan",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "fan_pwm",
            "Fan PWM",
            lambda d: d.status.fan.pwm_percent,
            native_unit_of_measurement=PERCENTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            icon="mdi:fan",
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "fanctl_service",
            "Host fanctl service",
            lambda d: d.status.fanctl_state,
            icon="mdi:cog",
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "network_lan",
            "LAN interface",
            lambda d: _interface_state(d.status.interfaces.get(coordinator.lan_interface)),
            icon="mdi:lan",
            attributes_fn=lambda d: _interface_attributes(
                d.status.interfaces, coordinator.lan_interface
            ),
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "network_wifi",
            "WiFi interface",
            lambda d: _interface_state(d.status.interfaces.get(coordinator.wifi_interface)),
            icon="mdi:wifi",
            attributes_fn=lambda d: _interface_attributes(
                d.status.interfaces, coordinator.wifi_interface
            ),
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "bluetooth",
            "Bluetooth",
            lambda d: (
                "unavailable"
                if not d.status.bluetooth.available
                else "on"
                if d.status.bluetooth.powered
                else "off"
                if d.status.bluetooth.powered is False
                else "unknown"
            ),
            icon="mdi:bluetooth",
            attributes_fn=lambda d: {
                "available": d.status.bluetooth.available,
                "powered": d.status.bluetooth.powered,
                "adapter": d.status.bluetooth.adapter,
            },
        ),
        OSManagerSensor(
            coordinator,
            entry,
            "scheduled_shutdown",
            "Scheduled shutdown",
            _scheduled_shutdown_state,
            icon="mdi:timer-sand",
            attributes_fn=_scheduled_shutdown_attributes,
        ),
    ]

    if controller is not None:
        entities.append(OSManagerFanModeSensor(coordinator, entry, controller))

    for mount in coordinator.mounts:
        def _disk_percent(data: OSManagerData, mountpoint: str = mount) -> float | None:
            disk = data.status.disks.get(mountpoint)
            return None if disk is None else disk.percent

        def _disk_attrs(data: OSManagerData, mountpoint: str = mount) -> dict[str, Any]:
            disk = data.status.disks.get(mountpoint)
            if disk is None:
                return {"mountpoint": mountpoint}
            return {
                "mountpoint": disk.mountpoint,
                "total_bytes": disk.total_bytes,
                "used_bytes": disk.used_bytes,
                "free_bytes": disk.free_bytes,
            }

        entities.append(
            OSManagerSensor(
                coordinator,
                entry,
                f"disk_{mount}",
                f"Disk usage {mount}",
                _disk_percent,
                native_unit_of_measurement=PERCENTAGE,
                state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=1,
                icon="mdi:harddisk",
                attributes_fn=_disk_attrs,
            )
        )

    for service in coordinator.services:
        def _service_state(data: OSManagerData, name: str = service) -> str:
            return data.status.services.get(name, "unknown")

        def _service_attrs(data: OSManagerData, name: str = service) -> dict[str, Any]:
            return {"service": name, "raw_state": data.status.services.get(name)}

        entities.append(
            OSManagerSensor(
                coordinator,
                entry,
                f"service_{service}",
                f"Service {service}",
                _service_state,
                icon="mdi:cog",
                attributes_fn=_service_attrs,
            )
        )

    async_add_entities(entities)