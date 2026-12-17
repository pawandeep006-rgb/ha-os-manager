"""Fan curve controller modeled on openmediavault-fanctl.

The controller owns pwm1 while active, installs the 95 C kernel thermal
backstop and restores the original thermal trip points and pwm1_enable value
when it stops or is reset. If the host's own fanctl.service is active, writes
are deferred so the two controllers never fight over the fan.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import (
    DEFAULT_FAN_INTERVAL,
    DEFAULT_FAN_MODE,
    DEFAULT_MANUAL_PERCENTAGE,
    DEFAULT_SPEED_HIGH,
    DEFAULT_SPEED_LOW,
    DEFAULT_TEMP_HIGH,
    DEFAULT_TEMP_LOW,
    DOMAIN,
    FAN_INTERVAL_MAX,
    FAN_INTERVAL_MIN,
    FAN_MODE_AUTO,
    FAN_MODE_KERNEL,
    FAN_MODE_MANUAL,
    FAN_MODES,
    MIN_SAFE_SPEED,
    SPEED_MAX,
    SPEED_MIN,
    STORAGE_VERSION,
    TEMP_MAX,
    TEMP_MIN,
)
from .coordinator import OSManagerCoordinator
from .fan_math import clamp_percentage, next_auto_percentage, pwm_raw, validate_curve
from .parsers import parse_fan_state
from .scripts import (
    build_fan_state_command,
    build_prepare_fan_command,
    build_restore_fan_command,
    build_set_fan_command,
)
from .ssh_client import OSManagerError, SSHClient
from .util import fan_signal

LOGGER = logging.getLogger(__name__)

CONFLICT_MESSAGE = (
    "Host fanctl.service is active. Stop it before controlling the fan from "
    "Home Assistant; OS Manager does not write to the fan while fanctl runs."
)


@dataclass
class FanSettings:
    """Persistent fan configuration and auto-curve hysteresis state."""

    mode: str = DEFAULT_FAN_MODE
    manual_percentage: int = DEFAULT_MANUAL_PERCENTAGE
    temp_low: int = DEFAULT_TEMP_LOW
    temp_high: int = DEFAULT_TEMP_HIGH
    speed_low: int = DEFAULT_SPEED_LOW
    speed_high: int = DEFAULT_SPEED_HIGH
    interval: int = DEFAULT_FAN_INTERVAL
    last_percentage: int = -1
    last_temp_c: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "manual_percentage": self.manual_percentage,
            "temp_low": self.temp_low,
            "temp_high": self.temp_high,
            "speed_low": self.speed_low,
            "speed_high": self.speed_high,
            "interval": self.interval,
            "last_percentage": self.last_percentage,
            "last_temp_c": self.last_temp_c,
        }

    @classmethod
    def from_dict(cls, data: Any) -> FanSettings:
        if not isinstance(data, dict):
            return cls()

        mode = str(data.get("mode", DEFAULT_FAN_MODE))
        if mode not in FAN_MODES:
            mode = DEFAULT_FAN_MODE

        def _int(key: str, default: int, low: int, high: int) -> int:
            try:
                value = int(data.get(key, default))
            except (TypeError, ValueError):
                value = default
            return max(low, min(high, value))

        temp_low = _int("temp_low", DEFAULT_TEMP_LOW, TEMP_MIN, TEMP_MAX)
        temp_high = _int("temp_high", DEFAULT_TEMP_HIGH, TEMP_MIN, TEMP_MAX)
        if temp_high <= temp_low:
            temp_low = DEFAULT_TEMP_LOW
            temp_high = DEFAULT_TEMP_HIGH

        last_temp: int | None = None
        raw_last_temp = data.get("last_temp_c")
        if raw_last_temp is not None:
            try:
                candidate = int(raw_last_temp)
            except (TypeError, ValueError):
                candidate = -1
            if TEMP_MIN <= candidate <= TEMP_MAX:
                last_temp = candidate

        return cls(
            mode=mode,
            manual_percentage=_int(
                "manual_percentage", DEFAULT_MANUAL_PERCENTAGE, 0, 100
            ),
            temp_low=temp_low,
            temp_high=temp_high,
            speed_low=_int("speed_low", DEFAULT_SPEED_LOW, SPEED_MIN, SPEED_MAX),
            speed_high=_int("speed_high", DEFAULT_SPEED_HIGH, SPEED_MIN, SPEED_MAX),
            interval=_int(
                "interval", DEFAULT_FAN_INTERVAL, FAN_INTERVAL_MIN, FAN_INTERVAL_MAX
            ),
            last_percentage=_int("last_percentage", -1, -1, 100),
            last_temp_c=last_temp,
        )


class FanController:
    """Drive the hwmon PWM fan with an OMV-style curve."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: SSHClient,
        coordinator: OSManagerCoordinator,
        *,
        hwmon_name: str,
        use_sudo: bool,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.client = client
        self.coordinator = coordinator
        self.hwmon_name = hwmon_name
        self.use_sudo = bool(use_sudo)
        self.settings = FanSettings()
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.fan.{entry.entry_id}"
        )
        self._fanctl_state: str | None = (
            coordinator.data.status.fanctl_state if coordinator.data else None
        )
        self._backstop_applied = False
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._stopping = False

    @property
    def conflict(self) -> bool:
        """Return True while the host fanctl.service is active."""
        return self._fanctl_state == "active"

    @property
    def fanctl_state(self) -> str | None:
        return self._fanctl_state

    @property
    def backstop_applied(self) -> bool:
        return self._backstop_applied

    def diagnostics(self) -> dict[str, Any]:
        """Return non-secret runtime details for diagnostics and attributes."""
        return {
            "settings": self.settings.to_dict(),
            "fanctl_state": self._fanctl_state,
            "conflict": self.conflict,
            "backstop_applied": self._backstop_applied,
            "hwmon_name": self.hwmon_name,
            "use_sudo": self.use_sudo,
            "loop_running": self._task is not None and not self._task.done(),
        }

    async def async_load(self) -> None:
        """Load persisted fan settings."""
        stored = await self._store.async_load()
        if stored is None:
            return
        raw = stored.get("settings", stored) if isinstance(stored, dict) else stored
        self.settings = FanSettings.from_dict(raw)

    async def async_start(self) -> None:
        """Start the control loop if the fan is actively managed."""
        if self.settings.mode == FAN_MODE_KERNEL:
            await self._async_restore_best_effort()
            return
        self._ensure_task()
        self._wake.set()

    async def async_stop(self) -> None:
        """Stop controlling and hand the fan back to the kernel."""
        self._stopping = True
        self._wake.set()
        await self._cancel_task()
        await self._async_restore_best_effort()
        self._backstop_applied = False
        await self._save()

    async def _save(self) -> None:
        await self._store.async_save({"settings": self.settings.to_dict()})

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, fan_signal(self.entry.entry_id))

    def _ensure_task(self) -> None:
        if self._task is None or self._task.done():
            self._stopping = False
            self._task = self.hass.async_create_background_task(
                self._run_loop(), name=f"os_manager_fan_{self.entry.entry_id}"
            )

    async def _cancel_task(self) -> None:
        task, self._task = self._task, None
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001 - task cleanup must never fail
            LOGGER.debug("Fan control task ended with an error", exc_info=True)

    def _raise_if_conflict(self) -> None:
        if self.conflict:
            raise HomeAssistantError(CONFLICT_MESSAGE)

    async def _run_loop(self) -> None:
        last_error: str | None = None
        while not self._stopping:
            try:
                error = await self._async_tick()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - keep the loop alive
                error = f"unexpected fan control error: {err}"
                LOGGER.exception("Unexpected OS Manager fan control error")
            if error:
                if error != last_error:
                    LOGGER.warning("OS Manager fan control: %s", error)
                last_error = error
            else:
                last_error = None

            interval = max(FAN_INTERVAL_MIN, int(self.settings.interval))
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=interval)
                self._wake.clear()
            except asyncio.TimeoutError:
                pass

    async def _async_tick(self) -> str | None:
        """Apply one control-loop iteration. Returns an error message or None."""
        async with self._lock:
            if self._stopping or self.settings.mode == FAN_MODE_KERNEL:
                return None

            try:
                output = await self.client.async_run(
                    build_fan_state_command(self.hwmon_name)
                )
            except OSManagerError as err:
                return f"could not read fan state: {err}"

            snapshot = parse_fan_state(output)
            previous_fanctl = self._fanctl_state
            self._fanctl_state = snapshot.fanctl_state
            if self._fanctl_state != previous_fanctl:
                self._notify()
                self.hass.async_create_task(self.coordinator.async_request_refresh())

            if snapshot.fanctl_state == "active":
                return CONFLICT_MESSAGE
            if snapshot.hwmon is None:
                return f"fan hwmon device {self.hwmon_name!r} not found"

            if not self._backstop_applied:
                try:
                    await self.client.async_run(
                        build_prepare_fan_command(self.hwmon_name, self.use_sudo)
                    )
                except OSManagerError as err:
                    return f"could not prepare fan control: {err}"
                self._backstop_applied = True
                self._notify()

            changed_state = False
            if self.settings.mode == FAN_MODE_MANUAL:
                target = clamp_percentage(self.settings.manual_percentage)
            else:
                temp_c = (
                    None
                    if snapshot.temp_mc is None
                    else snapshot.temp_mc // 1000
                )
                target, new_last, new_last_temp = next_auto_percentage(
                    temp_c,
                    temp_low=self.settings.temp_low,
                    temp_high=self.settings.temp_high,
                    speed_low=self.settings.speed_low,
                    speed_high=self.settings.speed_high,
                    last_percentage=self.settings.last_percentage,
                    last_temp_c=self.settings.last_temp_c,
                )
                if (
                    new_last != self.settings.last_percentage
                    or new_last_temp != self.settings.last_temp_c
                ):
                    self.settings.last_percentage = new_last
                    self.settings.last_temp_c = new_last_temp
                    changed_state = True
                if temp_c is None:
                    LOGGER.debug(
                        "CPU temperature unavailable; using 100%% fan speed"
                    )

            needs_enable = snapshot.pwm_enable is not None and snapshot.pwm_enable != 1
            needs_write = snapshot.pwm_raw != pwm_raw(target) or needs_enable
            wrote = False
            if needs_write:
                try:
                    await self.client.async_run(
                        build_set_fan_command(
                            self.hwmon_name, target, self.use_sudo
                        )
                    )
                    wrote = True
                except OSManagerError as err:
                    if changed_state:
                        await self._save()
                        self._notify()
                    return f"could not set fan speed to {target}%: {err}"

            if changed_state:
                await self._save()
                self._notify()
            if wrote or changed_state:
                self._notify()
                self.hass.async_create_task(self.coordinator.async_request_refresh())
            return None

    async def async_set_mode(self, mode: str) -> None:
        """Change the fan control mode."""
        if mode not in FAN_MODES:
            raise ValueError(f"Unsupported fan mode: {mode}")
        if mode in (FAN_MODE_AUTO, FAN_MODE_MANUAL):
            self._raise_if_conflict()

        if mode == self.settings.mode:
            if mode != FAN_MODE_KERNEL:
                self._ensure_task()
                self._wake.set()
                error = await self._async_tick()
                if error:
                    raise HomeAssistantError(error)
                await self.coordinator.async_request_refresh()
            return

        self.settings.mode = mode
        if mode == FAN_MODE_AUTO:
            self.settings.last_percentage = -1
            self.settings.last_temp_c = None

        if mode == FAN_MODE_KERNEL:
            await self._cancel_task()
            await self._save()
            self._notify()
            await self._async_restore_best_effort()
            self._backstop_applied = False
            await self.coordinator.async_request_refresh()
            return

        await self._save()
        self._notify()
        self._ensure_task()
        self._wake.set()
        error = await self._async_tick()
        if error:
            raise HomeAssistantError(error)
        await self.coordinator.async_request_refresh()

    async def async_set_percentage(self, percentage: float | int) -> None:
        """Switch to manual mode and apply a fixed percentage."""
        self._raise_if_conflict()
        pct = clamp_percentage(percentage)
        if pct < MIN_SAFE_SPEED:
            LOGGER.warning(
                "OS Manager: %s%% fan speed is below the recommended minimum %s%%",
                pct,
                MIN_SAFE_SPEED,
            )
        self.settings.mode = FAN_MODE_MANUAL
        self.settings.manual_percentage = pct
        await self._save()
        self._notify()
        self._ensure_task()
        self._wake.set()
        error = await self._async_tick()
        if error:
            raise HomeAssistantError(error)
        await self.coordinator.async_request_refresh()

    async def async_update_curve(
        self,
        *,
        temp_low: int | None = None,
        temp_high: int | None = None,
        speed_low: int | None = None,
        speed_high: int | None = None,
        interval: int | None = None,
    ) -> None:
        """Validate and store fan curve parameters."""
        new_temp_low = self.settings.temp_low if temp_low is None else temp_low
        new_temp_high = self.settings.temp_high if temp_high is None else temp_high
        new_speed_low = self.settings.speed_low if speed_low is None else speed_low
        new_speed_high = (
            self.settings.speed_high if speed_high is None else speed_high
        )
        new_interval = self.settings.interval if interval is None else interval

        validate_curve(
            temp_low=new_temp_low,
            temp_high=new_temp_high,
            speed_low=new_speed_low,
            speed_high=new_speed_high,
            interval=new_interval,
        )

        curve_changed = any(
            new != old
            for new, old in (
                (new_temp_low, self.settings.temp_low),
                (new_temp_high, self.settings.temp_high),
                (new_speed_low, self.settings.speed_low),
                (new_speed_high, self.settings.speed_high),
            )
        )
        interval_changed = new_interval != self.settings.interval
        if not curve_changed and not interval_changed:
            return

        self.settings.temp_low = new_temp_low
        self.settings.temp_high = new_temp_high
        self.settings.speed_low = new_speed_low
        self.settings.speed_high = new_speed_high
        self.settings.interval = new_interval
        if curve_changed:
            self.settings.last_percentage = -1
            self.settings.last_temp_c = None

        await self._save()
        self._notify()

        if self.settings.mode in (FAN_MODE_AUTO, FAN_MODE_MANUAL):
            self._ensure_task()
            self._wake.set()
            if not self.conflict:
                error = await self._async_tick()
                if error:
                    raise HomeAssistantError(error)
                await self.coordinator.async_request_refresh()

    async def async_reset(self) -> None:
        """Restore kernel control and reset fan settings to defaults."""
        self.settings = FanSettings(mode=FAN_MODE_KERNEL)
        await self._cancel_task()
        await self._save()
        self._notify()
        await self._async_restore_best_effort()
        self._backstop_applied = False
        await self.coordinator.async_request_refresh()

    async def _async_restore_best_effort(self) -> None:
        try:
            await self.client.async_run(
                build_restore_fan_command(self.hwmon_name, self.use_sudo),
                timeout=10,
            )
        except OSManagerError as err:
            LOGGER.warning("Could not restore kernel fan control: %s", err)