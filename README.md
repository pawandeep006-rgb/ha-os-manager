# OS Manager for Home Assistant

A generic Home Assistant custom integration that monitors and manages a Linux host over SSH, with an optional PWM fan controller modelled on [`openmediavault-fanctl`](https://github.com/pawandeep006-rgb/openmediavault-fancontrol).

It is designed for single-board computers and small Linux servers (for example Raspberry Pi 5 / Debian / DietPi / OMV), but only relies on standard Linux interfaces:

- `/proc` and `/sys/class/thermal` for CPU temperature and load/memory/uptime
- `/sys/class/hwmon` for PWM fan output and RPM feedback
- `systemctl` for allowlisted service status/control
- SSH with key or password authentication

## Features

- **Host health monitoring** – CPU temperature, CPU usage, load averages, memory/swap usage, uptime, disk usage per configured mount, and systemd service states.
- **Fan speed control** – a Home Assistant `fan` entity with:
  - `auto` preset: a temperature curve like OMV Fan Control
  - `manual` preset: fixed PWM percentage
  - `kernel` preset: releases the fan back to the host kernel/firmware
- **Editable fan curve** – configurable low/high temperatures, low/high fan speeds, and loop interval exposed as `number` entities.
- **OMV-compatible curve behaviour** – 5 % speed steps, immediate speed-up, 2 °C hysteresis before slowing down, and 100 % fallback when CPU temperature cannot be read.
- **Automatic thermal backstop** – moves the kernel's `pwm-fan` active trip points to 95 °C while OS Manager owns the fan, then restores the original trip points and `pwm1_enable` value when stopped/reset.
- **Safe coexistence with host `fanctl.service`** – if the host's OMV `fanctl.service` is active, OS Manager detects it and defers all PWM writes instead of fighting over `pwm1`.
- **Service control** – optional switches and an allowlisted `service_action` service to start/stop/restart configured systemd services.
- **Services** – `set_fan_speed`, `set_fan_auto`, `set_fan_curve`, `set_fan_mode`, `reset_fan`, and `service_action`.
- **Config + options flow** – connection is validated during setup; monitoring/fan options reload without deleting the entry.
- **Sidebar panel** – an admin-only **OS Manager** entry in the Home Assistant sidebar with live host metrics, fan controls, curve editor, disk usage, and service actions.
- **Diagnostics** – downloadable diagnostics with secrets redacted.
- **No extra Python dependencies** – only `asyncssh` (already used by Home Assistant integrations).

## Installation

### HACS (custom repository)

1. In HACS, open **Integrations** → three-dot menu → **Custom repositories**.
2. Add `https://github.com/pawandeep006-rgb/ha-os-manager` as an **Integration** repository.
3. Install **OS Manager**, restart Home Assistant, then go to **Settings → Devices & services → Add integration → OS Manager**.

### Manual installation

Copy `custom_components/os_manager/` into your Home Assistant configuration directory:

```text
/config/custom_components/os_manager/
```

Restart Home Assistant, then add the integration from **Settings → Devices & services**.

## SSH setup

The integration runs inside the Home Assistant container. A common key-based setup is:

1. Create an SSH key pair inside the Home Assistant container (or place your existing private key under `/config/.ssh/`):

   ```bash
   docker exec -it homeassistant sh -c \
     'mkdir -p /config/.ssh && ssh-keygen -t ed25519 -N "" -f /config/.ssh/os_manager_ed25519'
   ```

2. Add the **public** key (`/data/compose/<stack>/config/.ssh/os_manager_ed25519.pub`, visible as `/config/.ssh/os_manager_ed25519.pub` inside HA) to the managed host's `~/.ssh/authorized_keys` for the configured user.

3. If you use a non-root SSH user and need root privileges for fan PWM writes or service actions:

   - enable **Use `sudo -n`** in the integration options;
   - grant passwordless sudo for the specific commands needed, or use `root` for a dedicated key. Avoid giving the HA container broader access than necessary.

4. In the integration setup form, set:

   | Field | Description | Default |
   | --- | --- | --- |
   | Host | Hostname or IP of the Linux host | – |
   | SSH port | SSH port on the host | `22` |
   | Username | SSH user | `root` |
   | Authentication method | `SSH key` or `Password` | `SSH key` |
   | SSH private key path | Path visible inside the Home Assistant container | `/config/.ssh/os_manager_ed25519` |
   | SSH key passphrase | Optional key passphrase | empty |
   | SSH password | Used when authentication method is `Password` | empty |
   | Use `sudo -n` | Prefix privileged scripts with `sudo -n` | off |
   | Mount points | Comma-separated mount points to monitor | `/` |
   | Systemd services | Comma-separated allowlisted services for sensors/switches | empty |
   | Poll interval | Coordinator polling interval in seconds | `30` |
   | Enable fan control | Add the fan, fan-mode and curve entities | on |
   | Fan hwmon device name | `name` file of the fan hwmon device | `pwmfan` |

Setup validates the SSH connection, collects basic host information, and (when fan control is enabled) checks that the configured hwmon device can be found.

## Entities

Entity names are prefixed with the host device name in Home Assistant.

### Sensors

- Hostname, Operating system, Kernel (diagnostic)
- Uptime
- Load average 1 / 5 / 15 min
- CPU usage
- Memory usage
- Swap usage
- CPU temperature
- Fan speed (RPM)
- Fan PWM (%)
- Host `fanctl` service state (diagnostic)
- Disk usage for each configured mount (with total/used/free bytes attributes)
- Service state for each configured service
- Fan control mode (when fan control is enabled)

### Fan entity

`fan.<host>_cpu_fan` supports:

- **Preset modes**:
  - `auto` – temperature curve
  - `manual` – fixed speed
  - `kernel` – release control to the host kernel/firmware (restores original trip points and `pwm1_enable`)
- **Set speed** (`0–100 %`) – switches to `manual` mode and applies the percentage.
- Turning the fan completely off is intentionally not exposed as a switch feature; use `kernel` preset to hand control back to the host.

Fan attributes include the current curve, manual percentage, last automatic target/temperature, hwmon path, PWM raw/enable values, `fanctl` state, conflict flag, and whether the thermal backstop is applied.

### Fan curve numbers

Configuration entities for `temp_low`, `temp_high`, `speed_low`, `speed_high`, and `interval`. Changes are validated and persisted in Home Assistant storage.

### Service switches (optional)

For every service listed in the options, a `switch` entity starts/stops that service using `systemctl` (restart and status are available via services/sensors). The service must be present in the configured allowlist.

## Sidebar panel

With at least one OS Manager host configured, Home Assistant adds an **OS Manager** entry to the sidebar (admin users only). Open it to get:

- live host summary cards: CPU temperature, CPU usage, load average, memory, swap, uptime, fan RPM and PWM;
- CPU fan controls: `auto`, `manual` and `kernel` presets plus a manual speed slider;
- an editable fan curve form with **Save curve** and **Save & enable auto** actions;
- disk usage bars with used/free/total capacity;
- allowlisted service rows with **Start**, **Stop** and **Restart** buttons (stop/restart ask for confirmation);
- host details including address, OS, kernel, load average and hwmon device.

The panel reads entity states from Home Assistant and uses the `os_manager/panel_data` websocket command to discover loaded hosts and their entities. It refreshes automatically when relevant entity states change and polls bootstrap metadata once a minute. When host `fanctl.service` is active, the panel shows the conflict banner and disables fan writes until the host controller is stopped. If multiple OS Manager hosts are configured, a host picker appears in the panel header.

## Fan control behaviour

When fan control is active, OS Manager mirrors `openmediavault-fanctl`:

1. It locates the hwmon device whose `name` matches **Fan hwmon device name** (default `pwmfan`).
2. On first write it saves the original `pwm-fan` active thermal trip points to `/run/os-manager-fan.thermal.orig`, moves them to 95 °C as a last-resort backstop, saves the original `pwm1_enable` to `/run/os-manager-fan.pwm_enable.orig`, and sets `pwm1_enable=1`.
3. Every `interval` seconds it reads CPU temperature, PWM, enable, RPM, and the host `fanctl.service` state over SSH.
4. In `auto` mode:
   - speed is interpolated linearly between `(temp_low → speed_low)` and `(temp_high → speed_high)`;
   - result is rounded to the nearest 5 %;
   - speed increases immediately when the curve rises;
   - speed only decreases after temperature has dropped at least 2 °C since the last speed change;
   - if temperature cannot be read, the fan is set to 100 %.
5. If anything else changes `pwm1` behind its back, the loop re-asserts the target speed.
6. On unload, `kernel` preset, or `reset_fan`, the original thermal trip points and `pwm1_enable` value are restored.

### Coexistence with OMV `fanctl.service`

The host may already run an `openmediavault-fanctl`-style `fanctl.service` that also writes `pwm1`. OS Manager checks `systemctl is-active fanctl.service` on every loop tick and **will not write to the fan while it is active**. In that state:

- the fan entity and fan attributes show the conflict;
- manual/auto fan commands return an error explaining the conflict;
- monitoring sensors continue to work.

Stop the host controller first if you want Home Assistant to own the fan:

```bash
sudo systemctl stop fanctl.service
```

Then reload the OS Manager integration (or wait for the next fan tick). If you return the fan to `kernel` preset or unload OS Manager, the original kernel thermal trip points are restored. To go back to the OMV plugin, restart `fanctl.service`.

> **Safety:** Do not run two fan controllers that both re-assert PWM at the same time. The integration deliberately detects `fanctl.service` and defers to it to avoid that conflict. Speeds below 20 % are accepted for parity with OMV but log a warning; the CPU may overheat under load at very low fan speeds.

## Services

All fan services accept an optional `entry_id` (required when multiple hosts are configured).

```yaml
# Set a fixed manual speed
service: os_manager.set_fan_speed
data:
  percentage: 60

# Update the curve and switch to automatic mode
service: os_manager.set_fan_auto
data:
  temp_low: 40
  temp_high: 80
  speed_low: 30
  speed_high: 100
  interval: 5

# Update curve parameters only
service: os_manager.set_fan_curve
data:
  temp_low: 45
  temp_high: 85
  speed_low: 35
  speed_high: 100
  interval: 5

# Switch mode: auto | manual | kernel
service: os_manager.set_fan_mode
data:
  mode: kernel

# Restore kernel control and reset fan settings
service: os_manager.reset_fan

# Allowlisted service action: start | stop | restart
service: os_manager.service_action
data:
  service: docker
  action: restart
```

## Options

After setup, open the integration entry → **Configure** to change:

- Use `sudo -n`
- Mount points
- Systemd services allowlist
- Poll interval
- Enable fan control
- Fan hwmon device name

Saving options reloads the config entry. The fan controller restores the kernel trip points during reload and re-applies them on startup.

## Security notes

- **Host key verification is disabled** (`known_hosts=None`) for LAN convenience. Use firewall/VLAN restrictions and a dedicated SSH key; do not expose SSH broadly.
- The private key path is read inside the Home Assistant container. Protect it with filesystem permissions.
- Password authentication stores the password in Home Assistant's `.storage` config entry; prefer key authentication.
- **`sudo -n`** requires a sudoers policy that does not prompt for a password. Grant only the commands required.
- Fan and service scripts quote configured values with `shlex.quote`; service actions are restricted to the configured allowlist and `systemctl` actions `start`, `stop`, `restart`.
- Diagnostics redact `password` and `key_passphrase`.

## Known limitations

- Fan control targets a single hwmon channel named by **Fan hwmon device name** and assumes the kernel thermal cooling device type is `pwm-fan` (true for Raspberry Pi 5 `pwmfan`).
- Service sensors/switches assume `systemctl` exists on the host (standard on systemd distributions; on non-systemd hosts they show `unknown`).
- Pure Linux hosts without `/etc/os-release` or `/proc` will have reduced sensor coverage.
- The integration does not install an SSH server or create SSH keys on the host.
- Only one HDD/USB mount is shown per configured path; if `df` returns multiple lines, the first data line is used per mount.
- Fan hysteresis state is stored in Home Assistant storage; switching to `auto` resets the hysteresis memory so the first sample applies immediately.

## Development

Pure logic (fan curve math, parser, shell script builders) has no Home Assistant imports and is covered by standard-library unit tests:

```bash
cd ha-os-manager
python3 -m unittest discover -v
```

Syntax-check all integration modules:

```bash
python3 -m py_compile custom_components/os_manager/*.py
```

Validate the shell scripts generated for SSH without touching a host:

```bash
python3 - <<'PY'
from tests._loader import load
scripts = load("scripts")
print(scripts.build_status_command(["/"], ["ssh"], "pwmfan"))
PY
```

CI runs the same tests and validates JSON files on every push/PR (`.github/workflows/tests.yml`).

## License

MIT – see [LICENSE](LICENSE).