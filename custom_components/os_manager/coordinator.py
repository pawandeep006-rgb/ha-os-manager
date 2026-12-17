"""Data update coordinator for OS Manager."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_FAN_HWMON,
    CONF_LAN_INTERFACE,
    CONF_MOUNTS,
    CONF_SCAN_INTERVAL,
    CONF_SERVICES,
    CONF_WIFI_INTERFACE,
    DEFAULT_FAN_HWMON,
    DEFAULT_LAN_INTERFACE,
    DEFAULT_MOUNTS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SERVICES,
    DEFAULT_WIFI_INTERFACE,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .parsers import ParsedStatus, parse_status
from .scripts import build_status_command
from .ssh_client import OSManagerAuthError, OSManagerError, SSHClient
from .util import merged_config, parse_csv_items

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class OSManagerData:
    """Data stored by the coordinator."""

    status: ParsedStatus
    cpu_usage: float | None


class OSManagerCoordinator(DataUpdateCoordinator[OSManagerData]):
    """Poll host metrics over SSH."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: SSHClient,
    ) -> None:
        config = merged_config(entry)
        try:
            scan_interval = int(config.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        except (TypeError, ValueError):
            scan_interval = DEFAULT_SCAN_INTERVAL
        scan_interval = max(MIN_SCAN_INTERVAL, min(MAX_SCAN_INTERVAL, scan_interval))

        super().__init__(
            hass,
            LOGGER,
            name=f"{DOMAIN} {entry.title}",
            config_entry=entry,
            update_interval=timedelta(seconds=scan_interval),
        )
        self.client = client
        self.mounts = parse_csv_items(config.get(CONF_MOUNTS, DEFAULT_MOUNTS))
        self.services = parse_csv_items(config.get(CONF_SERVICES, DEFAULT_SERVICES))
        self.fan_hwmon_name = (
            str(config.get(CONF_FAN_HWMON) or DEFAULT_FAN_HWMON).strip()
            or DEFAULT_FAN_HWMON
        )
        self.lan_interface = (
            str(config.get(CONF_LAN_INTERFACE) or DEFAULT_LAN_INTERFACE).strip()
            or DEFAULT_LAN_INTERFACE
        )
        self.wifi_interface = (
            str(config.get(CONF_WIFI_INTERFACE) or DEFAULT_WIFI_INTERFACE).strip()
            or DEFAULT_WIFI_INTERFACE
        )
        self._last_cpu_total: int | None = None
        self._last_cpu_idle: int | None = None

    async def _async_update_data(self) -> OSManagerData:
        """Fetch and parse host metrics."""
        command = build_status_command(
            self.mounts,
            self.services,
            self.fan_hwmon_name,
            self.lan_interface,
            self.wifi_interface,
        )
        try:
            output = await self.client.async_run(command)
        except OSManagerAuthError as err:
            raise UpdateFailed(f"Authentication failed: {err}") from err
        except OSManagerError as err:
            raise UpdateFailed(str(err)) from err

        status = parse_status(output)
        if not status.hostname and not status.kernel and status.temp_mc is None:
            raise UpdateFailed("Empty or unparsable response from host")
        usage = self._update_cpu_usage(status)
        return OSManagerData(status=status, cpu_usage=usage)

    def _update_cpu_usage(self, status: ParsedStatus) -> float | None:
        total = status.cpu_total_ticks
        idle = status.cpu_idle_ticks
        if total is None or idle is None:
            return None
        usage: float | None = None
        if self._last_cpu_total is not None and self._last_cpu_idle is not None:
            delta_total = total - self._last_cpu_total
            delta_idle = idle - self._last_cpu_idle
            if delta_total > 0:
                usage = round(
                    max(0.0, min(100.0, (1.0 - delta_idle / delta_total) * 100.0)),
                    1,
                )
        self._last_cpu_total = total
        self._last_cpu_idle = idle
        return usage