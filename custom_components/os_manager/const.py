"""Constants for the OS Manager integration.

This module is intentionally free of Home Assistant imports so the pure
fan-curve, parser and shell-script helpers can be unit tested standalone.
"""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "os_manager"
NAME: Final = "OS Manager"

PLATFORM_NAMES: Final = ("sensor", "fan", "number", "switch")

# Connection / authentication
CONF_HOST: Final = "host"
CONF_PORT: Final = "port"
CONF_USERNAME: Final = "username"
CONF_PASSWORD: Final = "password"
CONF_AUTH_METHOD: Final = "auth_method"
AUTH_KEY: Final = "key"
AUTH_PASSWORD: Final = "password"
CONF_KEY_PATH: Final = "key_path"
CONF_KEY_PASSPHRASE: Final = "key_passphrase"
CONF_USE_SUDO: Final = "use_sudo"

# Monitoring / behaviour options
CONF_MOUNTS: Final = "mounts"
CONF_SERVICES: Final = "services"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_FAN_ENABLED: Final = "fan_enabled"
CONF_FAN_HWMON: Final = "fan_hwmon_name"
CONF_LAN_INTERFACE: Final = "lan_interface"
CONF_WIFI_INTERFACE: Final = "wifi_interface"

DEFAULT_PORT: Final = 22
DEFAULT_USERNAME: Final = "root"
DEFAULT_KEY_PATH: Final = "/config/.ssh/os_manager_ed25519"
DEFAULT_USE_SUDO: Final = False
DEFAULT_SCAN_INTERVAL: Final = 30
MIN_SCAN_INTERVAL: Final = 5
MAX_SCAN_INTERVAL: Final = 3600
DEFAULT_MOUNTS: Final = "/"
DEFAULT_SERVICES: Final = ""
DEFAULT_FAN_ENABLED: Final = True
DEFAULT_FAN_HWMON: Final = "pwmfan"
DEFAULT_LAN_INTERFACE: Final = "eth0"
DEFAULT_WIFI_INTERFACE: Final = "wlan0"

# Fan modes and curve defaults (mirrors openmediavault-fanctl)
FAN_MODE_AUTO: Final = "auto"
FAN_MODE_MANUAL: Final = "manual"
FAN_MODE_KERNEL: Final = "kernel"
FAN_MODES: Final = (FAN_MODE_AUTO, FAN_MODE_MANUAL, FAN_MODE_KERNEL)
DEFAULT_FAN_MODE: Final = FAN_MODE_AUTO
DEFAULT_MANUAL_PERCENTAGE: Final = 100
DEFAULT_TEMP_LOW: Final = 40
DEFAULT_TEMP_HIGH: Final = 80
DEFAULT_SPEED_LOW: Final = 30
DEFAULT_SPEED_HIGH: Final = 100
DEFAULT_FAN_INTERVAL: Final = 5
TEMP_MIN: Final = 0
TEMP_MAX: Final = 150
SPEED_MIN: Final = 0
SPEED_MAX: Final = 100
FAN_INTERVAL_MIN: Final = 1
FAN_INTERVAL_MAX: Final = 3600
MIN_SAFE_SPEED: Final = 20
THERMAL_BACKSTOP_C: Final = 95

# Host-side state files used while OS Manager owns the fan
THERMAL_ORIG_PATH: Final = "/run/os-manager-fan.thermal.orig"
ENABLE_ORIG_PATH: Final = "/run/os-manager-fan.pwm_enable.orig"

# Services
SERVICE_SET_FAN_SPEED: Final = "set_fan_speed"
SERVICE_SET_FAN_AUTO: Final = "set_fan_auto"
SERVICE_SET_FAN_CURVE: Final = "set_fan_curve"
SERVICE_SET_FAN_MODE: Final = "set_fan_mode"
SERVICE_RESET_FAN: Final = "reset_fan"
SERVICE_SERVICE_ACTION: Final = "service_action"
SERVICE_SHUTDOWN: Final = "shutdown"
SERVICE_RESTART: Final = "restart"
SERVICE_SCHEDULE_SHUTDOWN: Final = "schedule_shutdown"
SERVICE_CANCEL_SHUTDOWN: Final = "cancel_shutdown"
SERVICE_CONNECT_WIFI: Final = "connect_wifi"
SERVICE_CONNECT_BLUETOOTH: Final = "connect_bluetooth"
SERVICE_DISCONNECT_BLUETOOTH: Final = "disconnect_bluetooth"
ATTR_ENTRY_ID: Final = "entry_id"
ATTR_PERCENTAGE: Final = "percentage"
ATTR_TEMP_LOW: Final = "temp_low"
ATTR_TEMP_HIGH: Final = "temp_high"
ATTR_SPEED_LOW: Final = "speed_low"
ATTR_SPEED_HIGH: Final = "speed_high"
ATTR_INTERVAL: Final = "interval"
ATTR_MODE: Final = "mode"
ATTR_SERVICE: Final = "service"
ATTR_ACTION: Final = "action"
ATTR_MINUTES: Final = "minutes"
ATTR_SSID: Final = "ssid"
ATTR_PASSWORD: Final = "password"
ATTR_INTERFACE: Final = "interface"
ATTR_ADDRESS: Final = "address"
SERVICE_ACTIONS: Final = ("start", "stop", "restart")
SHUTDOWN_TIMER_UNIT: Final = "os-manager-shutdown.timer"
SHUTDOWN_SERVICE_UNIT: Final = "os-manager-shutdown.service"
SHUTDOWN_DELAY_MIN: Final = 1
SHUTDOWN_DELAY_MAX: Final = 10080

# Storage
STORAGE_VERSION: Final = 1