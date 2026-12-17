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
        )
        self.assertIn("hostname", script)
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


if __name__ == "__main__":
    unittest.main()