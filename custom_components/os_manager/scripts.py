"""Build safe shell scripts sent to managed Linux hosts over SSH."""

from __future__ import annotations

import re
import shlex
from collections.abc import Iterable

from .const import (
    ENABLE_ORIG_PATH,
    SERVICE_ACTIONS,
    THERMAL_BACKSTOP_C,
    THERMAL_ORIG_PATH,
)
from .fan_math import clamp_percentage, pwm_raw

_SERVICE_RE = re.compile(r"^[A-Za-z0-9_.@:-]+$")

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


def build_status_command(
    mount_points: Iterable[str],
    services: Iterable[str],
    fan_hwmon_name: str,
) -> str:
    """Build the read-only shell script that collects host metrics."""
    blocks = [_STATUS_HEAD, _TEMP_SNIPPET]
    for mount in _quoted_list(mount_points):
        blocks.append(_DISK_TEMPLATE.replace("@MOUNT@", mount))
    for service in _quoted_list(services):
        blocks.append(_SERVICE_TEMPLATE.replace("@SERVICE@", service))
    blocks.append(_hwmon_read_block(fan_hwmon_name))
    blocks.append(_FANCTL_SNIPPET)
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