import shutil
import subprocess
import unittest

from tests._loader import load

_scripts = load("scripts")
build_fan_state_command = _scripts.build_fan_state_command
build_prepare_fan_command = _scripts.build_prepare_fan_command
build_restore_fan_command = _scripts.build_restore_fan_command
build_service_command = _scripts.build_service_command
build_set_fan_command = _scripts.build_set_fan_command
build_status_command = _scripts.build_status_command
build_link_command = _scripts.build_link_command
build_bluetooth_power_command = _scripts.build_bluetooth_power_command
build_bluetooth_connect_command = _scripts.build_bluetooth_connect_command
build_bluetooth_disconnect_command = _scripts.build_bluetooth_disconnect_command
build_power_command = _scripts.build_power_command
build_schedule_shutdown_command = _scripts.build_schedule_shutdown_command
build_cancel_shutdown_command = _scripts.build_cancel_shutdown_command
build_connect_wifi_command = _scripts.build_connect_wifi_command


class ScriptsTest(unittest.TestCase):
    def _assert_bash_syntax(self, script: str) -> None:
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("bash not available")
        result = subprocess.run(
            [bash, "-n"],
            input=script,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_status_command_builds_and_parses_shell_syntax(self) -> None:
        script = build_status_command(
            ["/", "/export/hdd", "/tmp/weird mount"],
            ["ssh", "docker"],
            "pwmfan",
            "eth0",
            "wlan0",
        )
        self.assertIn("hostname", script)
        self.assertIn("net_iface", script)
        self.assertIn("bt_available", script)
        self.assertIn("scheduled_shutdown_epoch", script)
        self.assertIn("for iface in eth0 wlan0;", script)
        self.assertIn("disk=%s", script)
        self.assertIn("'/tmp/weird mount'", script)
        self.assertIn("fanctl_state", script)
        self.assertIn("pwmfan", script)
        self._assert_bash_syntax(script)

    def test_status_command_quotes_untrusted_mount(self) -> None:
        script = build_status_command(["/; rm -rf /"], [], "pwmfan")
        self.assertIn("'/; rm -rf /'", script)
        self._assert_bash_syntax(script)

    def test_fan_state_command(self) -> None:
        script = build_fan_state_command("pwmfan")
        self.assertIn("temp_mc", script)
        self.assertIn("fan_hwmon", script)
        self.assertIn("pwmfan", script)
        self._assert_bash_syntax(script)

    def test_prepare_set_restore_commands(self) -> None:
        prepare = build_prepare_fan_command("pwmfan", False)
        self.assertIn("95000", prepare)
        self.assertIn("/run/os-manager-fan.thermal.orig", prepare)
        self.assertIn("/run/os-manager-fan.pwm_enable.orig", prepare)
        self._assert_bash_syntax(prepare)

        set_cmd = build_set_fan_command("pwmfan", 50, False)
        self.assertNotIn("@RAW@", set_cmd)
        self.assertIn("128", set_cmd)
        self._assert_bash_syntax(set_cmd)

        restore = build_restore_fan_command("pwmfan", False)
        self.assertIn("/run/os-manager-fan.thermal.orig", restore)
        self._assert_bash_syntax(restore)

        wrapped = build_set_fan_command("pwmfan", 100, True)
        self.assertTrue(wrapped.startswith("sudo -n sh -c "))
        self._assert_bash_syntax(wrapped)

    def test_service_command_allowlist(self) -> None:
        self.assertEqual(
            build_service_command("restart", "docker", False),
            "systemctl restart docker",
        )
        self.assertEqual(
            build_service_command("stop", "ssh", True),
            "sudo -n systemctl stop ssh",
        )
        with self.assertRaises(ValueError):
            build_service_command("reboot", "docker", False)
        with self.assertRaises(ValueError):
            build_service_command("restart", "docker; rm -rf /", False)
        with self.assertRaises(ValueError):
            build_service_command("restart", "", False)


    def test_power_and_shutdown_commands(self) -> None:
        poweroff = build_power_command("poweroff", True)
        self.assertTrue(poweroff.startswith("sudo -n sh -c "))
        self.assertIn("poweroff", poweroff)
        self._assert_bash_syntax(poweroff)
        reboot = build_power_command("reboot", False)
        self.assertIn("reboot", reboot)
        self.assertNotIn("sudo", reboot)
        self._assert_bash_syntax(reboot)
        with self.assertRaises(ValueError):
            build_power_command("halt", False)

        scheduled = build_schedule_shutdown_command(30, True)
        self.assertIn("systemd-run", scheduled)
        self.assertIn("--on-active=1800s", scheduled)
        self.assertIn("os-manager-shutdown", scheduled)
        self._assert_bash_syntax(scheduled)
        for bad in (0, -5, 10081, "abc"):
            with self.assertRaises(ValueError):
                build_schedule_shutdown_command(bad, False)

        cancel = build_cancel_shutdown_command(False)
        self.assertIn("systemctl stop os-manager-shutdown.timer", cancel)
        self._assert_bash_syntax(cancel)

    def test_link_command_validation(self) -> None:
        up = build_link_command("eth0", True, True)
        self.assertIn("ip link set dev eth0 up", up)
        self._assert_bash_syntax(up)
        down = build_link_command("wlan0", False, False)
        self.assertIn("ip link set dev wlan0 down", down)
        self.assertIn("sleep 1", down)
        self._assert_bash_syntax(down)
        with self.assertRaises(ValueError):
            build_link_command("eth0; rm -rf /", True, False)
        with self.assertRaises(ValueError):
            build_link_command("eth0", "yes", False)  # type: ignore[arg-type]

    def test_wifi_command_keeps_password_out_of_command(self) -> None:
        password = "test-secret-passphrase"
        command, payload = build_connect_wifi_command(
            "HomeNet", password, "wlan0", True
        )
        self.assertTrue(command.startswith("sudo -n sh -c "))
        self.assertNotIn(password, command)
        self.assertIn("netplan apply", command)
        self.assertIn("<<<NETPLAN>>>", payload)
        self.assertIn("<<<NM>>>", payload)
        self.assertIn("HomeNet", payload)
        self.assertIn(password, payload)
        self._assert_bash_syntax(command)

        open_cmd, open_payload = build_connect_wifi_command(
            "OpenNet", "", "wlan0", False
        )
        self.assertNotIn("key-management", open_payload)
        self.assertNotIn("psk", open_payload)
        self._assert_bash_syntax(open_cmd)

        with self.assertRaises(ValueError):
            build_connect_wifi_command("", "", "wlan0", False)
        with self.assertRaises(ValueError):
            build_connect_wifi_command("bad\nssid", "password123", "wlan0", False)
        with self.assertRaises(ValueError):
            build_connect_wifi_command("HomeNet", "short", "wlan0", False)
        with self.assertRaises(ValueError):
            build_connect_wifi_command("HomeNet", "password123", "wlan;x", False)

    def test_bluetooth_commands(self) -> None:
        power_on = build_bluetooth_power_command(True, False)
        self.assertIn("bluetoothctl power on", power_on)
        self.assertIn("bluetoothctl", power_on)
        self._assert_bash_syntax(power_on)
        power_off = build_bluetooth_power_command(False, True)
        self.assertIn("bluetoothctl power off", power_off)
        self._assert_bash_syntax(power_off)

        connect = build_bluetooth_connect_command("aa:bb:cc:dd:ee:ff", True)
        self.assertIn("AA:BB:CC:DD:EE:FF", connect)
        self.assertIn("pair", connect)
        self.assertIn("connect", connect)
        self._assert_bash_syntax(connect)
        disconnect = build_bluetooth_disconnect_command(
            "AA:BB:CC:DD:EE:FF", False
        )
        self.assertIn("bluetoothctl disconnect AA:BB:CC:DD:EE:FF", disconnect)
        self._assert_bash_syntax(disconnect)
        with self.assertRaises(ValueError):
            build_bluetooth_connect_command("not-a-mac", False)
        with self.assertRaises(ValueError):
            build_bluetooth_disconnect_command("AA:BB:CC:DD:EE:FF; reboot", False)

if __name__ == "__main__":
    unittest.main()