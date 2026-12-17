"""Parsers and data models for the shell status output."""

from __future__ import annotations

from dataclasses import dataclass, field

from .fan_math import raw_to_percentage


@dataclass(frozen=True)
class DiskInfo:
    """Disk usage for one mount point."""

    mountpoint: str
    total_bytes: int
    used_bytes: int
    free_bytes: int
    percent: float | None


@dataclass(frozen=True)
class FanInfo:
    """Fan hwmon data."""

    hwmon: str | None = None
    pwm_raw: int | None = None
    pwm_enable: int | None = None
    rpm: int | None = None

    @property
    def pwm_percent(self) -> int | None:
        return None if self.pwm_raw is None else raw_to_percentage(self.pwm_raw)


@dataclass(frozen=True)
class InterfaceInfo:
    """State of one configured network interface."""

    name: str
    exists: bool = False
    admin_up: bool | None = None
    operstate: str | None = None
    carrier: bool | None = None
    addresses: tuple[str, ...] = ()
    ssid: str | None = None


@dataclass(frozen=True)
class BluetoothInfo:
    """Availability and power state of the host Bluetooth adapter."""

    available: bool = False
    powered: bool | None = None
    adapter: str | None = None


@dataclass(frozen=True)
class ParsedStatus:
    """Parsed host metrics."""

    hostname: str | None = None
    os_name: str | None = None
    kernel: str | None = None
    uptime: int | None = None
    load1: float | None = None
    load5: float | None = None
    load15: float | None = None
    mem_total_bytes: int | None = None
    mem_used_bytes: int | None = None
    mem_percent: float | None = None
    swap_total_bytes: int | None = None
    swap_used_bytes: int | None = None
    swap_percent: float | None = None
    cpu_total_ticks: int | None = None
    cpu_idle_ticks: int | None = None
    temp_mc: int | None = None
    disks: dict[str, DiskInfo] = field(default_factory=dict)
    services: dict[str, str] = field(default_factory=dict)
    fan: FanInfo = field(default_factory=FanInfo)
    fanctl_state: str | None = None
    interfaces: dict[str, InterfaceInfo] = field(default_factory=dict)
    bluetooth: BluetoothInfo = field(default_factory=BluetoothInfo)
    scheduled_shutdown_epoch: int | None = None

    @property
    def temp_c(self) -> float | None:
        return None if self.temp_mc is None else self.temp_mc / 1000.0


@dataclass(frozen=True)
class FanSnapshot:
    """Lightweight fan/temperature sample used by the control loop."""

    hwmon: str | None = None
    pwm_raw: int | None = None
    pwm_enable: int | None = None
    rpm: int | None = None
    temp_mc: int | None = None
    fanctl_state: str | None = None

    @property
    def temp_c(self) -> float | None:
        return None if self.temp_mc is None else self.temp_mc / 1000.0

    @property
    def pwm_percent(self) -> int | None:
        return None if self.pwm_raw is None else raw_to_percentage(self.pwm_raw)


def _to_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        return None


def _to_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value.strip())
    except (TypeError, ValueError):
        return None


def _kb_to_bytes(value: int | None) -> int | None:
    return None if value is None else value * 1024


def parse_status(output: str) -> ParsedStatus:
    """Parse the key=value/tab output produced by scripts.build_status_command."""
    raw: dict[str, str] = {}
    disks: dict[str, DiskInfo] = {}
    services: dict[str, str] = {}
    interfaces: dict[str, InterfaceInfo] = {}

    for line in output.splitlines():
        line = line.rstrip("\r")
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key == "disk":
            parts = value.split("\t")
            if len(parts) != 4:
                continue
            mount, total_kb, used_kb, avail_kb = parts
            total = _to_int(total_kb)
            used = _to_int(used_kb)
            avail = _to_int(avail_kb)
            if total is None or used is None or avail is None:
                continue
            denom = used + avail
            percent = round(used / denom * 100, 1) if denom > 0 else None
            disks[mount] = DiskInfo(
                mountpoint=mount,
                total_bytes=total * 1024,
                used_bytes=used * 1024,
                free_bytes=avail * 1024,
                percent=percent,
            )
            continue
        if key == "service":
            parts = value.split("\t")
            name = parts[0].strip()
            if not name:
                continue
            state = parts[1].strip() if len(parts) > 1 else ""
            services[name] = state or "unknown"
            continue
        if key == "net_iface":
            parts = value.split("\t")
            name = parts[0].strip()
            if not name:
                continue
            if len(parts) > 1 and parts[1].strip() == "missing":
                interfaces[name] = InterfaceInfo(name=name, exists=False)
                continue
            fields = [part.strip() for part in parts]
            if len(fields) >= 6:
                addresses = tuple(
                    addr.strip() for addr in fields[4].split(",") if addr.strip()
                )
                carrier = None
                if fields[3] in ("0", "1"):
                    carrier = fields[3] == "1"
                interfaces[name] = InterfaceInfo(
                    name=name,
                    exists=True,
                    admin_up=fields[1] == "1",
                    operstate=fields[2] or None,
                    carrier=carrier,
                    addresses=addresses,
                    ssid=fields[5] or None,
                )
            continue
        raw[key] = value.strip()

    mem_total_kb = _to_int(raw.get("mem_total_kb"))
    mem_avail_kb = _to_int(raw.get("mem_avail_kb"))
    mem_used_kb = None
    mem_percent = None
    if mem_total_kb is not None and mem_avail_kb is not None:
        mem_used_kb = max(0, mem_total_kb - mem_avail_kb)
        mem_percent = (
            round(mem_used_kb / mem_total_kb * 100, 1) if mem_total_kb > 0 else None
        )

    swap_total_kb = _to_int(raw.get("swap_total_kb"))
    swap_free_kb = _to_int(raw.get("swap_free_kb"))
    swap_used_kb = None
    swap_percent = None
    if swap_total_kb is not None and swap_free_kb is not None:
        swap_used_kb = max(0, swap_total_kb - swap_free_kb)
        swap_percent = (
            round(swap_used_kb / swap_total_kb * 100, 1) if swap_total_kb > 0 else 0.0
        )

    cpu_ticks = (raw.get("cpu_ticks") or "").split()
    cpu_total = _to_int(cpu_ticks[0]) if len(cpu_ticks) >= 2 else None
    cpu_idle = _to_int(cpu_ticks[1]) if len(cpu_ticks) >= 2 else None

    fan = FanInfo(
        hwmon=raw.get("fan_hwmon") or None,
        pwm_raw=_to_int(raw.get("fan_pwm1")),
        pwm_enable=_to_int(raw.get("fan_pwm1_enable")),
        rpm=_to_int(raw.get("fan_fan1_input")),
    )

    bt_available = raw.get("bt_available") == "yes"
    bt_powered_raw = raw.get("bt_powered")
    bt_powered: bool | None = None
    if bt_available:
        if bt_powered_raw == "yes":
            bt_powered = True
        elif bt_powered_raw == "no":
            bt_powered = False
    bluetooth = BluetoothInfo(
        available=bt_available,
        powered=bt_powered,
        adapter=raw.get("bt_adapter") or None,
    )

    return ParsedStatus(
        hostname=raw.get("hostname") or None,
        os_name=raw.get("os") or None,
        kernel=raw.get("kernel") or None,
        uptime=_to_int(raw.get("uptime")),
        load1=_to_float(raw.get("load1")),
        load5=_to_float(raw.get("load5")),
        load15=_to_float(raw.get("load15")),
        mem_total_bytes=_kb_to_bytes(mem_total_kb),
        mem_used_bytes=_kb_to_bytes(mem_used_kb),
        mem_percent=mem_percent,
        swap_total_bytes=_kb_to_bytes(swap_total_kb),
        swap_used_bytes=_kb_to_bytes(swap_used_kb),
        swap_percent=swap_percent,
        cpu_total_ticks=cpu_total,
        cpu_idle_ticks=cpu_idle,
        temp_mc=_to_int(raw.get("temp_mc")),
        disks=disks,
        services=services,
        fan=fan,
        fanctl_state=raw.get("fanctl_state") or None,
        interfaces=interfaces,
        bluetooth=bluetooth,
        scheduled_shutdown_epoch=_to_int(raw.get("scheduled_shutdown_epoch")),
    )


def parse_fan_state(output: str) -> FanSnapshot:
    """Parse the output of scripts.build_fan_state_command."""
    raw: dict[str, str] = {}
    for line in output.splitlines():
        line = line.rstrip("\r")
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        raw[key.strip()] = value.strip()

    return FanSnapshot(
        hwmon=raw.get("fan_hwmon") or None,
        pwm_raw=_to_int(raw.get("fan_pwm1")),
        pwm_enable=_to_int(raw.get("fan_pwm1_enable")),
        rpm=_to_int(raw.get("fan_fan1_input")),
        temp_mc=_to_int(raw.get("temp_mc")),
        fanctl_state=raw.get("fanctl_state") or None,
    )