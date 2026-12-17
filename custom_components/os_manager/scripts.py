"""Build safe shell scripts sent to managed Linux hosts over SSH."""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Iterable

from .const import (
    ENABLE_ORIG_PATH,
    SERVICE_ACTIONS,
    SHUTDOWN_DELAY_MAX,
    SHUTDOWN_DELAY_MIN,
    SHUTDOWN_SERVICE_UNIT,
    SHUTDOWN_TIMER_UNIT,
    THERMAL_BACKSTOP_C,
    THERMAL_ORIG_PATH,
)
from .fan_math import clamp_percentage, pwm_raw

_SERVICE_RE = re.compile(r"^[A-Za-z0-9_.@:-]+$")
_INTERFACE_RE = re.compile(r"^[A-Za-z0-9_.:@-]+$")
_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}$")

_PATH_SNIPPET = r"""PATH="$PATH:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export PATH
"""

_STATUS_HEAD = r"""LC_ALL=C
export LC_ALL
printf 'hostname=%s\n' "$(hostname 2>/dev/null || cat /proc/sys/kernel/hostname 2>/dev/null)"
printf 'kernel=%s\n' "$(uname -r 2>/dev/null)"
if [ -r /etc/os-release ]; then
  os_name=$( . /etc/os-release 2>/dev/null; if [ -n "$PRETTY_NAME" ]; then printf '%s' "$PRETTY_NAME"; else printf '%s' "$NAME"; fi )
  printf 'os=%s\n' "$os_name"
fi
if [ -r /proc/uptime ]; then printf 'uptime=%s\n' "$(cut -d. -f1 /proc/uptime)"; fi
if [ -r /proc/loadavg ]; then set -- $(cat /proc/loadavg); printf 'load1=%s\nload5=%s\nload15=%s\n' "$1" "$2" "$3"; fi
if [ -r /proc/meminfo ]; then
  awk '/^MemTotal:/{mt=$2} /^MemAvailable:/{ma=$2} /^MemFree:/{mf=$2} /^Buffers:/{b=$2} /^Cached:/{c=$2} /^SwapTotal:/{st=$2} /^SwapFree:/{sf=$2} END { if (ma == "") ma = mf + b + c; printf "mem_total_kb=%s\nmem_avail_kb=%s\nswap_total_kb=%s\nswap_free_kb=%s\n", mt, ma, st, sf }' /proc/meminfo
fi
if [ -r /proc/stat ]; then
  awk '/^cpu /{total=0; for(i=2;i<=9;i++) total+=$i; printf "cpu_ticks=%s %s\n", total, $5+$6; exit}' /proc/stat
fi
"""

_TEMP_SNIPPET = r"""t=""
if [ -r /sys/class/thermal/thermal_zone0/temp ]; then
  t=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null)
fi
if [ -z "$t" ]; then
  for d in /sys/class/hwmon/hwmon*; do
    if [ "$(cat "$d/name" 2>/dev/null)" = "cpu_thermal" ]; then
      t=$(cat "$d/temp1_input" 2>/dev/null)
      if [ -n "$t" ]; then break; fi
    fi
  done
fi
if [ -n "$t" ]; then
  printf 'temp_mc=%s\n' "$t"
fi
"""

_HWMON_READ_TEMPLATE = r"""fan_hwmon=""
for d in /sys/class/hwmon/hwmon*; do
  if [ "$(cat "$d/name" 2>/dev/null)" = @HWMON@ ]; then fan_hwmon="$d"; break; fi
done
if [ -n "$fan_hwmon" ]; then
  printf 'fan_hwmon=%s\n' "$fan_hwmon"
  for f in pwm1 pwm1_enable fan1_input; do
    if [ -r "$fan_hwmon/$f" ]; then
      printf 'fan_%s=%s\n' "$f" "$(cat "$fan_hwmon/$f" 2>/dev/null)"
    fi
  done
fi
"""

_FANCTL_SNIPPET = r"""fanctl_state=$(systemctl is-active fanctl.service 2>/dev/null || true)
printf 'fanctl_state=%s\n' "$fanctl_state"
"""

_DISK_TEMPLATE = r"""if [ -d @MOUNT@ ]; then
  set -- $(df -P -k -- @MOUNT@ 2>/dev/null | awk 'NR==2 {print $2, $3, $4}')
  if [ -n "$1" ]; then
    printf 'disk=%s\t%s\t%s\t%s\n' @MOUNT@ "$1" "$2" "$3"
  fi
fi"""

_SERVICE_TEMPLATE = r"""state=$(systemctl is-active @SERVICE@ 2>/dev/null || true)
printf 'service=%s\t%s\n' @SERVICE@ "${state:-unknown}"
"""

_PREPARE_TEMPLATE = r"""LC_ALL=C
fan_hwmon=""
for d in /sys/class/hwmon/hwmon*; do
  if [ "$(cat "$d/name" 2>/dev/null)" = @HWMON@ ]; then fan_hwmon="$d"; break; fi
done
if [ -z "$fan_hwmon" ]; then
  echo "hwmon device not found" >&2
  exit 1
fi
pwm="$fan_hwmon/pwm1"
enable="$fan_hwmon/pwm1_enable"
if [ ! -w "$pwm" ]; then
  echo "$pwm is not writable (run as root or enable sudo)" >&2
  exit 1
fi
if [ -e "$enable" ] && [ ! -w "$enable" ]; then
  echo "$enable is not writable (run as root or enable sudo)" >&2
  exit 1
fi
orig_file=@ORIG@
[ -e "$orig_file" ] || : > "$orig_file" || exit 1
for z in /sys/class/thermal/thermal_zone*; do
  [ -d "$z" ] || continue
  for c in "$z"/cdev*; do
    [ -d "$c" ] || continue
    [ "$(cat "$c/type" 2>/dev/null)" = "pwm-fan" ] || continue
    idx=$(cat "$c"_trip_point 2>/dev/null) || continue
    [ -n "$idx" ] || continue
    base="$z/trip_point_$idx"
    [ -r "$base"_temp ] || continue
    [ "$(cat "$base"_type 2>/dev/null)" = "active" ] || continue
    if ! grep -Fq "$base " "$orig_file" 2>/dev/null; then
      printf '%s %s %s\n' "$base" "$(cat "$base"_temp 2>/dev/null || echo 0)" "$(cat "$base"_hyst 2>/dev/null || echo 0)" >> "$orig_file" || :
    fi
    temp=$(cat "$base"_temp 2>/dev/null) || continue
    if [ -n "$temp" ] && [ "$temp" -lt @BACKSTOP@ ]; then
      echo @BACKSTOP@ > "$base"_temp 2>/dev/null || :
    fi
  done
done
orig_enable_file=@ENABLE_ORIG@
if [ -e "$enable" ] && [ ! -e "$orig_enable_file" ]; then
  cat "$enable" > "$orig_enable_file" 2>/dev/null || :
fi
if [ -e "$enable" ]; then
  echo 1 > "$enable" 2>/dev/null || exit 1
fi
"""

_SET_TEMPLATE = r"""LC_ALL=C
fan_hwmon=""
for d in /sys/class/hwmon/hwmon*; do
  if [ "$(cat "$d/name" 2>/dev/null)" = @HWMON@ ]; then fan_hwmon="$d"; break; fi
done
if [ -z "$fan_hwmon" ]; then
  echo "hwmon device not found" >&2
  exit 1
fi
pwm="$fan_hwmon/pwm1"
enable="$fan_hwmon/pwm1_enable"
if [ ! -w "$pwm" ]; then
  echo "$pwm is not writable (run as root or enable sudo)" >&2
  exit 1
fi
if [ -e "$enable" ] && [ ! -w "$enable" ]; then
  echo "$enable is not writable (run as root or enable sudo)" >&2
  exit 1
fi
if [ -e "$enable" ]; then
  echo 1 > "$enable" 2>/dev/null || exit 1
fi
cur=$(cat "$pwm" 2>/dev/null || echo "")
if [ "$cur" != "@RAW@" ]; then
  echo @RAW@ > "$pwm" || exit 1
fi
"""

_NETWORK_STATUS_TEMPLATE = r"""for iface in @IFACES@; do
  [ -n "$iface" ] || continue
  if [ -d "/sys/class/net/$iface" ]; then
    flags=$(cat "/sys/class/net/$iface/flags" 2>/dev/null || echo 0)
    admin=0
    if [ $((flags & 1)) -eq 1 ] 2>/dev/null; then admin=1; fi
    oper=$(cat "/sys/class/net/$iface/operstate" 2>/dev/null || echo unknown)
    carrier=$(cat "/sys/class/net/$iface/carrier" 2>/dev/null || echo "")
    addr=$(ip -4 -o addr show dev "$iface" 2>/dev/null | awk '{print $4}' | paste -sd, -)
    ssid=""
    if [ -d "/sys/class/net/$iface/wireless" ] || [ -d "/sys/class/net/$iface/phy80211" ]; then
      ssid=$(iw dev "$iface" link 2>/dev/null | sed -n 's/^[[:space:]]*SSID: //p' | head -n 1)
    fi
    printf 'net_iface=%s\t%s\t%s\t%s\t%s\t%s\n' "$iface" "$admin" "$oper" "$carrier" "$addr" "$ssid"
  else
    printf 'net_iface=%s\tmissing\n' "$iface"
  fi
done
bt_available=no
bt_powered=unknown
bt_adapter=""
if command -v bluetoothctl >/dev/null 2>&1; then
  bt_show=$(timeout 5 bluetoothctl show 2>/dev/null || true)
  if [ -z "$bt_show" ]; then
    bt_show=$(timeout 5 sudo -n bluetoothctl show 2>/dev/null || true)
  fi
  if printf '%s\n' "$bt_show" | grep -q '^Controller '; then
    bt_available=yes
    bt_adapter=$(printf '%s\n' "$bt_show" | sed -n 's/^Controller \([^ ]*\).*/\1/p' | head -n 1)
    if printf '%s\n' "$bt_show" | grep -q 'Powered: yes'; then bt_powered=yes; else bt_powered=no; fi
  fi
fi
printf 'bt_available=%s\nbt_powered=%s\nbt_adapter=%s\n' "$bt_available" "$bt_powered" "$bt_adapter"
sched_epoch=""
if systemctl is-active --quiet @TIMER@ 2>/dev/null; then
  sched_usec=$(systemctl list-timers --all --output=json --no-pager @TIMER@ 2>/dev/null | sed -n 's/.*"next"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' | head -n 1)
  case "$sched_usec" in
    ''|*[!0-9]*) sched_epoch="" ;;
    *) sched_epoch=$((sched_usec / 1000000)) ;;
  esac
fi
printf 'scheduled_shutdown_epoch=%s\n' "$sched_epoch"
"""

_RESTORE_TEMPLATE = r"""LC_ALL=C
orig_file=@ORIG@
if [ -r "$orig_file" ]; then
  while read -r base temp hyst; do
    [ -n "$base" ] || continue
    [ -w "$base"_temp ] || continue
    echo "$temp" > "$base"_temp 2>/dev/null || :
    if [ -n "$hyst" ] && [ -w "$base"_hyst ]; then
      echo "$hyst" > "$base"_hyst 2>/dev/null || :
    fi
  done < "$orig_file"
  rm -f "$orig_file"
fi
orig_enable_file=@ENABLE_ORIG@
if [ -r "$orig_enable_file" ]; then
  val=$(cat "$orig_enable_file" 2>/dev/null)
  fan_hwmon=""
  for d in /sys/class/hwmon/hwmon*; do
    if [ "$(cat "$d/name" 2>/dev/null)" = @HWMON@ ]; then fan_hwmon="$d"; break; fi
  done
  if [ -n "$fan_hwmon" ] && [ -n "$val" ] && [ -w "$fan_hwmon/pwm1_enable" ]; then
    echo "$val" > "$fan_hwmon/pwm1_enable" 2>/dev/null || :
  fi
  rm -f "$orig_enable_file"
fi
"""


def _quoted_list(items: Iterable[str]) -> list[str]:
    return [shlex.quote(str(item)) for item in items if str(item).strip()]


def _hwmon_read_block(hwmon_name: str) -> str:
    return _HWMON_READ_TEMPLATE.replace("@HWMON@", shlex.quote(str(hwmon_name)))


def _wrap_root(script: str, use_sudo: bool) -> str:
    if not use_sudo:
        return script
    return f"sudo -n sh -c {shlex.quote(script)}"


def _wrap_action(script: str, use_sudo: bool) -> str:
    return _wrap_root(_PATH_SNIPPET + script, use_sudo)


def _validate_interface(interface: str) -> str:
    iface = str(interface).strip()
    if not iface or not _INTERFACE_RE.fullmatch(iface):
        raise ValueError(f"invalid network interface name: {interface!r}")
    return iface


def _validate_mac(address: str) -> str:
    mac = str(address).strip().upper()
    if not _MAC_RE.fullmatch(mac):
        raise ValueError(f"invalid Bluetooth MAC address: {address!r}")
    return mac


def _has_control_char(value: str) -> bool:
    return any(ord(char) < 32 or ord(char) == 127 for char in value)


def _network_status_block(
    lan_interface: str | None, wifi_interface: str | None
) -> str:
    names = [
        str(name).strip()
        for name in (lan_interface, wifi_interface)
        if name and str(name).strip()
    ]
    quoted = " ".join(shlex.quote(name) for name in names) or "''"
    return _NETWORK_STATUS_TEMPLATE.replace("@IFACES@", quoted).replace(
        "@TIMER@", shlex.quote(SHUTDOWN_TIMER_UNIT)
    )


def build_status_command(
    mount_points: Iterable[str],
    services: Iterable[str],
    fan_hwmon_name: str,
    lan_interface: str | None = None,
    wifi_interface: str | None = None,
) -> str:
    """Build the read-only shell script that collects host metrics."""
    blocks = [_PATH_SNIPPET, _STATUS_HEAD, _TEMP_SNIPPET]
    for mount in _quoted_list(mount_points):
        blocks.append(_DISK_TEMPLATE.replace("@MOUNT@", mount))
    for service in _quoted_list(services):
        blocks.append(_SERVICE_TEMPLATE.replace("@SERVICE@", service))
    blocks.append(_hwmon_read_block(fan_hwmon_name))
    blocks.append(_FANCTL_SNIPPET)
    blocks.append(_network_status_block(lan_interface, wifi_interface))
    return "\n".join(blocks)


def build_fan_state_command(fan_hwmon_name: str) -> str:
    """Build the lightweight read-only script used by the fan control loop."""
    return "\n".join(
        [_TEMP_SNIPPET, _hwmon_read_block(fan_hwmon_name), _FANCTL_SNIPPET]
    )


def build_prepare_fan_command(hwmon_name: str, use_sudo: bool) -> str:
    """Install the thermal backstop and switch the fan to manual PWM mode."""
    script = (
        _PREPARE_TEMPLATE.replace("@HWMON@", shlex.quote(str(hwmon_name)))
        .replace("@ORIG@", shlex.quote(THERMAL_ORIG_PATH))
        .replace("@ENABLE_ORIG@", shlex.quote(ENABLE_ORIG_PATH))
        .replace("@BACKSTOP@", str(THERMAL_BACKSTOP_C * 1000))
    )
    return _wrap_root(script, use_sudo)


def build_set_fan_command(hwmon_name: str, percentage: int, use_sudo: bool) -> str:
    """Build the script that writes one PWM percentage."""
    pct = clamp_percentage(percentage)
    raw = pwm_raw(pct)
    script = (
        _SET_TEMPLATE.replace("@HWMON@", shlex.quote(str(hwmon_name)))
        .replace("@RAW@", str(raw))
    )
    return _wrap_root(script, use_sudo)


def build_restore_fan_command(hwmon_name: str, use_sudo: bool) -> str:
    """Restore the original kernel thermal trip points and pwm1_enable mode."""
    script = (
        _RESTORE_TEMPLATE.replace("@HWMON@", shlex.quote(str(hwmon_name)))
        .replace("@ORIG@", shlex.quote(THERMAL_ORIG_PATH))
        .replace("@ENABLE_ORIG@", shlex.quote(ENABLE_ORIG_PATH))
    )
    return _wrap_root(script, use_sudo)


def build_service_command(action: str, service: str, use_sudo: bool) -> str:
    """Build an allowlisted systemctl action command."""
    if action not in SERVICE_ACTIONS:
        raise ValueError(f"unsupported service action: {action}")
    service = str(service).strip()
    if not service or not _SERVICE_RE.fullmatch(service):
        raise ValueError(f"invalid service name: {service!r}")
    command = f"systemctl {action} {shlex.quote(service)}"
    return f"sudo -n {command}" if use_sudo else command

def build_link_command(interface: str, up: bool, use_sudo: bool) -> str:
    """Build a command to administratively bring a network interface up/down."""
    iface = _validate_interface(interface)
    quoted = shlex.quote(iface)
    if not isinstance(up, bool):
        raise ValueError("link state must be a boolean")
    check = (
        f'if [ ! -d /sys/class/net/{quoted} ]; then\n'
        f'  echo "network interface {iface} not found" >&2\n  exit 1\nfi\n'
    )
    if up:
        body = check + f"ip link set dev {quoted} up\n"
    else:
        # Delay the down action slightly so the SSH session can return cleanly
        # even when it is running over the interface being disabled.
        body = (
            check
            + f"( sleep 1; ip link set dev {quoted} down ) >/dev/null 2>&1 &\n"
        )
    return _wrap_action(body, use_sudo)


def build_bluetooth_power_command(power_on: bool, use_sudo: bool) -> str:
    """Build a command to power the Bluetooth adapter on or off."""
    if not isinstance(power_on, bool):
        raise ValueError("Bluetooth power state must be a boolean")
    head = r"""if ! command -v bluetoothctl >/dev/null 2>&1; then
  echo "bluetoothctl (BlueZ) is not installed on the host" >&2
  exit 1
fi
"""
    if power_on:
        body = head + r"""rfkill unblock bluetooth 2>/dev/null || true
systemctl start bluetooth 2>/dev/null || true
out=$(timeout 15 bluetoothctl power on 2>&1) || { echo "$out" >&2; exit 1; }
if ! timeout 5 bluetoothctl show 2>/dev/null | grep -q 'Powered: yes'; then
  echo "Failed to power on Bluetooth" >&2
  exit 1
fi
"""
    else:
        body = head + r"""out=$(timeout 15 bluetoothctl power off 2>&1) || { echo "$out" >&2; exit 1; }
"""
    return _wrap_action(body, use_sudo)


def build_power_command(action: str, use_sudo: bool) -> str:
    """Build an immediate system poweroff or reboot command."""
    verbs = {"poweroff": "poweroff", "reboot": "reboot"}
    verb = verbs.get(str(action))
    if verb is None:
        raise ValueError(f"unsupported power action: {action}")
    body = (
        f'out=$(systemctl --no-wall --no-block {verb} 2>&1) || '
        '{ echo "$out" >&2; exit 1; }\n'
    )
    return _wrap_action(body, use_sudo)


def build_schedule_shutdown_command(minutes: int, use_sudo: bool) -> str:
    """Schedule a host shutdown with a transient systemd timer."""
    try:
        delay = int(minutes)
    except (TypeError, ValueError) as err:
        raise ValueError("shutdown delay must be an integer number of minutes") from err
    if not SHUTDOWN_DELAY_MIN <= delay <= SHUTDOWN_DELAY_MAX:
        raise ValueError(
            f"shutdown delay must be between {SHUTDOWN_DELAY_MIN} and "
            f"{SHUTDOWN_DELAY_MAX} minutes"
        )
    timer = shlex.quote(SHUTDOWN_TIMER_UNIT)
    service = shlex.quote(SHUTDOWN_SERVICE_UNIT)
    body = f"""if ! command -v systemd-run >/dev/null 2>&1; then
  echo "systemd-run is not available on the host" >&2
  exit 1
fi
systemctl stop {timer} >/dev/null 2>&1 || true
systemctl stop {service} >/dev/null 2>&1 || true
systemctl reset-failed {timer} {service} >/dev/null 2>&1 || true
systemctl_path=$(command -v systemctl)
out=$(systemd-run --quiet --unit=os-manager-shutdown --on-active={delay * 60}s --timer-property=AccuracySec=1s "$systemctl_path" --no-wall poweroff 2>&1) || {{ echo "$out" >&2; exit 1; }}
"""
    return _wrap_action(body, use_sudo)


def build_cancel_shutdown_command(use_sudo: bool) -> str:
    """Cancel a scheduled shutdown timer if it is active."""
    timer = shlex.quote(SHUTDOWN_TIMER_UNIT)
    service = shlex.quote(SHUTDOWN_SERVICE_UNIT)
    body = f"""systemctl stop {timer} >/dev/null 2>&1 || true
systemctl stop {service} >/dev/null 2>&1 || true
systemctl reset-failed {timer} {service} >/dev/null 2>&1 || true
"""
    return _wrap_action(body, use_sudo)


def build_connect_wifi_command(
    ssid: str,
    password: str,
    interface: str,
    use_sudo: bool,
) -> tuple[str, str]:
    """Build (command, stdin_payload) to add and activate a WiFi network.

    The configuration payload is fed over SSH stdin so the WiFi password is not
    placed in the remote command line or process list.
    """
    ssid = str(ssid)
    if not ssid.strip():
        raise ValueError("WiFi SSID must not be empty")
    if _has_control_char(ssid):
        raise ValueError("WiFi SSID contains unsupported control characters")
    if len(ssid.encode("utf-8")) > 32:
        raise ValueError("WiFi SSID must be at most 32 bytes")
    password = str(password or "")
    if _has_control_char(password):
        raise ValueError("WiFi password contains unsupported control characters")
    if password:
        is_hex_psk = len(password) == 64 and bool(
            re.fullmatch(r"[0-9A-Fa-f]{64}", password)
        )
        if not is_hex_psk and not 8 <= len(password) <= 63:
            raise ValueError(
                "WiFi password must be empty for an open network, 8-63 characters, "
                "or a 64-character hexadecimal PSK"
            )
    iface = _validate_interface(interface)

    nm_lines = [
        "<<<NM>>>",
        "[connection]",
        f"id=os-manager-wifi-{iface}",
        "type=wifi",
        f"interface-name={iface}",
        "",
        "[wifi]",
        "mode=infrastructure",
        f"ssid={ssid}",
    ]
    if password:
        nm_lines.extend(["", "[wifi-security]", "key-mgmt=wpa-psk", f"psk={password}"])
    nm_lines.extend(["", "[ipv4]", "method=auto", "", "[ipv6]", "method=auto"])

    netplan_lines = [
        "<<<NETPLAN>>>",
        "network:",
        "  version: 2",
        "  wifis:",
        f"    {json.dumps(iface)}:",
        "      access-points:",
    ]
    if password:
        netplan_lines.extend(
            [
                f"        {json.dumps(ssid, ensure_ascii=False)}:",
                "          auth:",
                "            key-management: psk",
                f"            password: {json.dumps(password, ensure_ascii=False)}",
            ]
        )
    else:
        netplan_lines.append(f"        {json.dumps(ssid, ensure_ascii=False)}: {{}}")
    payload = "\n".join(nm_lines + netplan_lines) + "\n"

    script = r"""set -e
iface=@IFACE@
if [ ! -d "/sys/class/net/$iface" ]; then
  echo "network interface $iface not found" >&2
  exit 1
fi
if command -v nmcli >/dev/null 2>&1; then
  section=NM
  target="/etc/NetworkManager/system-connections/os-manager-wifi-${iface}.nmconnection"
elif command -v netplan >/dev/null 2>&1 && [ -d /etc/netplan ]; then
  section=NETPLAN
  target="/etc/netplan/90-os-manager-wifi-${iface}.yaml"
else
  echo "No supported WiFi backend found (NetworkManager or netplan required)" >&2
  exit 1
fi
backup_dir=/var/backups/os-manager
existed=0
backup=""
if [ -f "$target" ]; then
  existed=1
  mkdir -p "$backup_dir" 2>/dev/null || true
  backup="$backup_dir/$(basename "$target").bak.$(date +%Y%m%d%H%M%S)"
  if ! cp -p "$target" "$backup" 2>/dev/null; then
    backup=""
    echo "could not back up existing WiFi configuration $target" >&2
    exit 1
  fi
fi
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
umask 077
awk -v s="<<<${section}>>>" '$0 == s {on=1; next} /^<<<[A-Z]+>>>$/ {on=0} on {print}' > "$tmp"
if [ ! -s "$tmp" ]; then
  echo "empty WiFi configuration payload" >&2
  exit 1
fi
rollback() {
  if [ "$existed" = "1" ] && [ -n "$backup" ] && [ -f "$backup" ]; then
    install -m 600 -o root -g root "$backup" "$target" || true
  else
    rm -f "$target" || true
  fi
  if [ "$section" = "NM" ]; then
    nmcli connection reload >/dev/null 2>&1 || true
  else
    netplan apply >/dev/null 2>&1 || true
  fi
}
install -m 600 -o root -g root "$tmp" "$target"
if [ "$section" = "NM" ]; then
  nmcli connection reload >/dev/null 2>&1 || true
  out=$(nmcli --wait 30 connection up "os-manager-wifi-${iface}" ifname "$iface" 2>&1) || {
    rollback
    echo "$out" >&2
    exit 1
  }
else
  out=$(netplan apply 2>&1) || {
    rollback
    echo "$out" >&2
    exit 1
  }
  if command -v wpa_cli >/dev/null 2>&1; then
    wpa_cli -i "$iface" -p /run/wpa_supplicant reconfigure >/dev/null 2>&1 || true
    sleep 2
    netid=$(wpa_cli -i "$iface" -p /run/wpa_supplicant list_networks 2>/dev/null | awk -F '\t' -v s=@SSID_Q@ '$2 == s {print $1; exit}')
    if [ -n "$netid" ]; then
      wpa_cli -i "$iface" -p /run/wpa_supplicant select_network "$netid" >/dev/null 2>&1 || true
    fi
  fi
  if command -v iw >/dev/null 2>&1; then
    i=0
    cur=""
    while [ "$i" -lt 10 ]; do
      cur=$(iw dev "$iface" link 2>/dev/null | sed -n 's/^[[:space:]]*SSID: //p' | head -n 1)
      [ "$cur" = @SSID_Q@ ] && break
      i=$((i + 1))
      sleep 1
    done
    if [ "$cur" != @SSID_Q@ ]; then
      rollback
      echo "WiFi interface $iface did not associate with SSID (current: ${cur:-none}); previous configuration restored" >&2
      exit 1
    fi
  fi
fi
"""
    script = script.replace("@IFACE@", shlex.quote(iface)).replace(
        "@SSID_Q@", shlex.quote(ssid)
    )
    return _wrap_action(script, use_sudo), payload


def build_bluetooth_connect_command(address: str, use_sudo: bool) -> str:
    """Build a command that pairs (if needed), trusts and connects a Bluetooth device."""
    addr = _validate_mac(address)
    quoted = shlex.quote(addr)
    script = r"""if ! command -v bluetoothctl >/dev/null 2>&1; then
  echo "bluetoothctl (BlueZ) is not installed on the host" >&2
  exit 1
fi
if ! timeout 5 bluetoothctl show 2>/dev/null | grep -q '^Controller '; then
  echo "No Bluetooth adapter found on the host" >&2
  exit 1
fi
systemctl start bluetooth >/dev/null 2>&1 || true
timeout 15 bluetoothctl power on >/dev/null 2>&1 || true
if bluetoothctl info @ADDR@ 2>/dev/null | grep -q 'Paired: yes'; then
  :
else
  if command -v timeout >/dev/null 2>&1; then
    timeout 15 bluetoothctl --timeout 10 scan on >/dev/null 2>&1 || true
  else
    bluetoothctl scan on >/dev/null 2>&1 &
    scan_pid=$!
    sleep 8
    kill "$scan_pid" 2>/dev/null || true
  fi
  out=$(timeout 25 bluetoothctl --timeout 20 pair @ADDR@ 2>&1) || { echo "$out" >&2; exit 1; }
  if printf '%s\n' "$out" | grep -qiE 'Failed|not available|No agent'; then
    echo "$out" >&2
    exit 1
  fi
  bluetoothctl trust @ADDR@ >/dev/null 2>&1 || true
fi
out=$(timeout 25 bluetoothctl --timeout 20 connect @ADDR@ 2>&1) || { echo "$out" >&2; exit 1; }
if printf '%s\n' "$out" | grep -qiE 'Failed|not available'; then
  echo "$out" >&2
  exit 1
fi
if ! bluetoothctl info @ADDR@ 2>/dev/null | grep -q 'Connected: yes'; then
  echo "Bluetooth device @ADDR@ did not connect" >&2
  exit 1
fi
"""
    script = script.replace("@ADDR@", quoted)
    return _wrap_action(script, use_sudo)


def build_bluetooth_disconnect_command(address: str, use_sudo: bool) -> str:
    """Build a command that disconnects a Bluetooth device."""
    addr = _validate_mac(address)
    quoted = shlex.quote(addr)
    script = r"""if ! command -v bluetoothctl >/dev/null 2>&1; then
  echo "bluetoothctl (BlueZ) is not installed on the host" >&2
  exit 1
fi
out=$(timeout 20 bluetoothctl disconnect @ADDR@ 2>&1) || { echo "$out" >&2; exit 1; }
if printf '%s\n' "$out" | grep -qiE 'Failed|not available'; then
  echo "$out" >&2
  exit 1
fi
"""
    script = script.replace("@ADDR@", quoted)
    return _wrap_action(script, use_sudo)
