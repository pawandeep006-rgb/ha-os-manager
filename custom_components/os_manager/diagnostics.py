"""Diagnostics support for OS Manager."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .parsers import ParsedStatus
from .util import merged_config, redact_config


def _status_dict(status: ParsedStatus | None) -> dict[str, Any] | None:
    if status is None:
        return None
    return {
        "hostname": status.hostname,
        "os_name": status.os_name,
        "kernel": status.kernel,
        "uptime": status.uptime,
        "load": [status.load1, status.load5, status.load15],
        "mem_percent": status.mem_percent,
        "swap_percent": status.swap_percent,
        "temp_mc": status.temp_mc,
        "disks": {
            mount: {
                "mountpoint": disk.mountpoint,
                "percent": disk.percent,
                "total_bytes": disk.total_bytes,
                "used_bytes": disk.used_bytes,
                "free_bytes": disk.free_bytes,
            }
            for mount, disk in status.disks.items()
        },
        "services": dict(status.services),
        "fan": {
            "hwmon": status.fan.hwmon,
            "pwm_raw": status.fan.pwm_raw,
            "pwm_enable": status.fan.pwm_enable,
            "rpm": status.fan.rpm,
        },
        "fanctl_state": status.fanctl_state,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    runtime = entry.runtime_data
    data = runtime.coordinator.data
    return {
        "config": redact_config(merged_config(entry)),
        "coordinator": {
            "last_update_success": runtime.coordinator.last_update_success,
            "cpu_usage": data.cpu_usage if data else None,
            "status": _status_dict(data.status if data else None),
        },
        "fan": runtime.fan.diagnostics() if runtime.fan else None,
    }