"""Config and options flow for OS Manager."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

try:
    import probatio as vol
except ImportError:  # pragma: no cover
    import voluptuous as vol

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    AUTH_KEY,
    AUTH_PASSWORD,
    CONF_AUTH_METHOD,
    CONF_FAN_ENABLED,
    CONF_FAN_HWMON,
    CONF_HOST,
    CONF_KEY_PASSPHRASE,
    CONF_KEY_PATH,
    CONF_LAN_INTERFACE,
    CONF_MOUNTS,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SERVICES,
    CONF_USE_SUDO,
    CONF_USERNAME,
    CONF_WIFI_INTERFACE,
    DEFAULT_FAN_ENABLED,
    DEFAULT_FAN_HWMON,
    DEFAULT_KEY_PATH,
    DEFAULT_LAN_INTERFACE,
    DEFAULT_MOUNTS,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SERVICES,
    DEFAULT_USE_SUDO,
    DEFAULT_USERNAME,
    DEFAULT_WIFI_INTERFACE,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .parsers import ParsedStatus, parse_status
from .scripts import build_status_command
from .ssh_client import (
    OSManagerAuthError,
    OSManagerCommandError,
    OSManagerConnectionError,
    create_ssh_client,
)

_LOGGER = logging.getLogger(__name__)


def _auth_selector() -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[
                selector.SelectOptionDict(value=AUTH_KEY, label="SSH key"),
                selector.SelectOptionDict(value=AUTH_PASSWORD, label="Password"),
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _number_selector(low: int, high: int, unit: str | None = None) -> selector.NumberSelector:
    config: dict[str, Any] = {
        "min": low,
        "max": high,
        "step": 1,
        "mode": selector.NumberSelectorMode.BOX,
    }
    if unit is not None:
        config["unit_of_measurement"] = unit
    return selector.NumberSelector(selector.NumberSelectorConfig(**config))


def _user_schema() -> Any:
    return vol.Schema(
        {
            vol.Required(CONF_HOST): str,
            vol.Optional(CONF_PORT, default=DEFAULT_PORT): _number_selector(1, 65535),
            vol.Optional(CONF_USERNAME, default=DEFAULT_USERNAME): str,
            vol.Optional(CONF_AUTH_METHOD, default=AUTH_KEY): _auth_selector(),
            vol.Optional(CONF_KEY_PATH, default=DEFAULT_KEY_PATH): str,
            vol.Optional(CONF_KEY_PASSPHRASE, default=""): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
            vol.Optional(CONF_PASSWORD, default=""): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
            vol.Optional(CONF_USE_SUDO, default=DEFAULT_USE_SUDO): selector.BooleanSelector(),
            vol.Optional(CONF_MOUNTS, default=DEFAULT_MOUNTS): str,
            vol.Optional(CONF_SERVICES, default=DEFAULT_SERVICES): str,
            vol.Optional(
                CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
            ): _number_selector(MIN_SCAN_INTERVAL, MAX_SCAN_INTERVAL, "s"),
            vol.Optional(
                CONF_FAN_ENABLED, default=DEFAULT_FAN_ENABLED
            ): selector.BooleanSelector(),
            vol.Optional(CONF_FAN_HWMON, default=DEFAULT_FAN_HWMON): str,
            vol.Optional(CONF_LAN_INTERFACE, default=DEFAULT_LAN_INTERFACE): str,
            vol.Optional(CONF_WIFI_INTERFACE, default=DEFAULT_WIFI_INTERFACE): str,
        }
    )


def _options_schema(config: Mapping[str, Any]) -> Any:
    fan_enabled = bool(config.get(CONF_FAN_ENABLED, DEFAULT_FAN_ENABLED))
    try:
        scan_interval = int(config.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    except (TypeError, ValueError):
        scan_interval = DEFAULT_SCAN_INTERVAL
    scan_interval = max(MIN_SCAN_INTERVAL, min(MAX_SCAN_INTERVAL, scan_interval))
    return vol.Schema(
        {
            vol.Optional(
                CONF_USE_SUDO,
                default=bool(config.get(CONF_USE_SUDO, DEFAULT_USE_SUDO)),
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_MOUNTS,
                default=str(config.get(CONF_MOUNTS, DEFAULT_MOUNTS) or DEFAULT_MOUNTS),
            ): str,
            vol.Optional(
                CONF_SERVICES,
                default=str(config.get(CONF_SERVICES, DEFAULT_SERVICES) or ""),
            ): str,
            vol.Optional(
                CONF_SCAN_INTERVAL, default=scan_interval
            ): _number_selector(MIN_SCAN_INTERVAL, MAX_SCAN_INTERVAL, "s"),
            vol.Optional(
                CONF_FAN_ENABLED, default=fan_enabled
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_FAN_HWMON,
                default=str(config.get(CONF_FAN_HWMON, DEFAULT_FAN_HWMON) or DEFAULT_FAN_HWMON),
            ): str,
            vol.Optional(
                CONF_LAN_INTERFACE,
                default=str(
                    config.get(CONF_LAN_INTERFACE, DEFAULT_LAN_INTERFACE)
                    or DEFAULT_LAN_INTERFACE
                ),
            ): str,
            vol.Optional(
                CONF_WIFI_INTERFACE,
                default=str(
                    config.get(CONF_WIFI_INTERFACE, DEFAULT_WIFI_INTERFACE)
                    or DEFAULT_WIFI_INTERFACE
                ),
            ): str,
        }
    )


def _build_entry_data(user_input: Mapping[str, Any]) -> dict[str, Any]:
    auth_method = str(user_input.get(CONF_AUTH_METHOD, AUTH_KEY))
    data: dict[str, Any] = {
        CONF_HOST: str(user_input[CONF_HOST]).strip(),
        CONF_PORT: int(user_input.get(CONF_PORT, DEFAULT_PORT)),
        CONF_USERNAME: str(user_input.get(CONF_USERNAME, DEFAULT_USERNAME)).strip()
        or DEFAULT_USERNAME,
        CONF_AUTH_METHOD: auth_method,
    }
    if auth_method == AUTH_PASSWORD:
        data[CONF_PASSWORD] = str(user_input.get(CONF_PASSWORD) or "")
    else:
        data[CONF_AUTH_METHOD] = AUTH_KEY
        data[CONF_KEY_PATH] = (
            str(user_input.get(CONF_KEY_PATH) or DEFAULT_KEY_PATH).strip()
            or DEFAULT_KEY_PATH
        )
        passphrase = str(user_input.get(CONF_KEY_PASSPHRASE) or "")
        if passphrase:
            data[CONF_KEY_PASSPHRASE] = passphrase
    return data


def _build_options(user_input: Mapping[str, Any]) -> dict[str, Any]:
    try:
        scan_interval = int(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    except (TypeError, ValueError):
        scan_interval = DEFAULT_SCAN_INTERVAL
    scan_interval = max(MIN_SCAN_INTERVAL, min(MAX_SCAN_INTERVAL, scan_interval))
    return {
        CONF_USE_SUDO: bool(user_input.get(CONF_USE_SUDO, DEFAULT_USE_SUDO)),
        CONF_MOUNTS: str(user_input.get(CONF_MOUNTS, DEFAULT_MOUNTS) or DEFAULT_MOUNTS).strip()
        or DEFAULT_MOUNTS,
        CONF_SERVICES: str(user_input.get(CONF_SERVICES, DEFAULT_SERVICES) or "").strip(),
        CONF_SCAN_INTERVAL: scan_interval,
        CONF_FAN_ENABLED: bool(user_input.get(CONF_FAN_ENABLED, DEFAULT_FAN_ENABLED)),
        CONF_FAN_HWMON: str(
            user_input.get(CONF_FAN_HWMON) or DEFAULT_FAN_HWMON
        ).strip()
        or DEFAULT_FAN_HWMON,
        CONF_LAN_INTERFACE: str(
            user_input.get(CONF_LAN_INTERFACE) or DEFAULT_LAN_INTERFACE
        ).strip()
        or DEFAULT_LAN_INTERFACE,
        CONF_WIFI_INTERFACE: str(
            user_input.get(CONF_WIFI_INTERFACE) or DEFAULT_WIFI_INTERFACE
        ).strip()
        or DEFAULT_WIFI_INTERFACE,
    }


async def _async_probe(config: Mapping[str, Any]) -> ParsedStatus:
    client = create_ssh_client(config)
    try:
        output = await client.async_run(
            build_status_command(
                [],
                [],
                str(config.get(CONF_FAN_HWMON) or DEFAULT_FAN_HWMON),
                str(config.get(CONF_LAN_INTERFACE) or DEFAULT_LAN_INTERFACE),
                str(config.get(CONF_WIFI_INTERFACE) or DEFAULT_WIFI_INTERFACE),
            )
        )
    finally:
        await client.async_close()
    return parse_status(output)


class OSManagerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial setup of a managed host."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: Any,
    ) -> OSManagerOptionsFlow:
        """Return the options flow."""
        return OSManagerOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=_user_schema())

        errors: dict[str, str] = {}
        auth_method = str(user_input.get(CONF_AUTH_METHOD, AUTH_KEY))
        if auth_method == AUTH_KEY:
            key_path = str(user_input.get(CONF_KEY_PATH) or "").strip()
            if not key_path:
                errors["base"] = "invalid_auth"
        elif auth_method == AUTH_PASSWORD:
            if not str(user_input.get(CONF_PASSWORD) or ""):
                errors["base"] = "invalid_auth"

        if not errors:
            probe_config = {
                **_build_entry_data(user_input),
                **_build_options(user_input),
            }
            try:
                parsed = await _async_probe(probe_config)
            except OSManagerAuthError:
                errors["base"] = "invalid_auth"
            except OSManagerConnectionError:
                errors["base"] = "cannot_connect"
            except OSManagerCommandError:
                errors["base"] = "command_failed"
            except Exception:  # noqa: BLE001 - surface unexpected errors in the form
                _LOGGER.exception("Unexpected error while probing host")
                errors["base"] = "unknown"
            else:
                if not parsed.hostname and not parsed.kernel:
                    errors["base"] = "command_failed"
                elif (
                    bool(user_input.get(CONF_FAN_ENABLED, DEFAULT_FAN_ENABLED))
                    and parsed.fan.hwmon is None
                ):
                    errors["base"] = "fan_not_found"

        if errors:
            return self.async_show_form(
                step_id="user",
                data_schema=self.add_suggested_values_to_schema(
                    _user_schema(), user_input
                ),
                errors=errors,
            )

        data = _build_entry_data(user_input)
        options = _build_options(user_input)
        await self.async_set_unique_id(f"{data[CONF_HOST]}:{data[CONF_PORT]}")
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=str(parsed.hostname or data[CONF_HOST]),
            data=data,
            options=options,
        )


class OSManagerOptionsFlow(OptionsFlowWithReload):
    """Update monitoring and fan options; options changes reload the entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            options = _build_options(user_input)
            return self.async_create_entry(
                data={**self.config_entry.options, **options}
            )
        config = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init", data_schema=_options_schema(config)
        )