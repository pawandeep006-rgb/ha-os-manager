import unittest

from tests._loader import load

_parsers = load("parsers")
parse_fan_state = _parsers.parse_fan_state
parse_status = _parsers.parse_status

STATUS_OUTPUT = """hostname=raspi
os=Debian GNU/Linux 13 (trixie)
kernel=6.18.65+rpt-rpi-2712
uptime=12345
load1=0.42
load5=0.31
load15=0.25
mem_total_kb=8192000
mem_avail_kb=4096000
swap_total_kb=1024000
swap_free_kb=512000
cpu_ticks=123456 789012
temp_mc=44500
disk=/\t1000\t400\t600
service=ssh\tactive
fan_hwmon=/sys/class/hwmon/hwmon3
fan_pwm1=89
fan_pwm1_enable=1
fan_fan1_input=987
fanctl_state=inactive
net_iface=eth0	1	up	1	192.168.1.44/24\t
net_iface=wlan0	1	up	1	192.168.1.45/24	TestLan_5G
net_iface=usb0	missing
bt_available=no
bt_powered=unknown
bt_adapter=
scheduled_shutdown_epoch=1797495218
"""


class ParsersTest(unittest.TestCase):
    def test_parse_status(self) -> None:
        parsed = parse_status(STATUS_OUTPUT)
        self.assertEqual(parsed.hostname, "raspi")
        self.assertEqual(parsed.os_name, "Debian GNU/Linux 13 (trixie)")
        self.assertEqual(parsed.kernel, "6.18.65+rpt-rpi-2712")
        self.assertEqual(parsed.uptime, 12345)
        self.assertAlmostEqual(parsed.load1, 0.42)
        self.assertEqual(parsed.mem_total_bytes, 8192000 * 1024)
        self.assertEqual(parsed.mem_used_bytes, 4096000 * 1024)
        self.assertEqual(parsed.mem_percent, 50.0)
        self.assertEqual(parsed.swap_percent, 50.0)
        self.assertEqual(parsed.cpu_total_ticks, 123456)
        self.assertEqual(parsed.cpu_idle_ticks, 789012)
        self.assertEqual(parsed.temp_c, 44.5)
        self.assertIn("/", parsed.disks)
        disk = parsed.disks["/"]
        self.assertEqual(disk.total_bytes, 1000 * 1024)
        self.assertEqual(disk.used_bytes, 400 * 1024)
        self.assertEqual(disk.free_bytes, 600 * 1024)
        self.assertEqual(disk.percent, 40.0)
        self.assertEqual(parsed.services["ssh"], "active")
        self.assertEqual(parsed.fan.hwmon, "/sys/class/hwmon/hwmon3")
        self.assertEqual(parsed.fan.pwm_raw, 89)
        self.assertEqual(parsed.fan.pwm_enable, 1)
        self.assertEqual(parsed.fan.rpm, 987)
        self.assertEqual(parsed.fan.pwm_percent, 35)
        self.assertEqual(parsed.fanctl_state, "inactive")
        eth0 = parsed.interfaces["eth0"]
        self.assertTrue(eth0.exists)
        self.assertTrue(eth0.admin_up)
        self.assertEqual(eth0.operstate, "up")
        self.assertTrue(eth0.carrier)
        self.assertEqual(eth0.addresses, ("192.168.1.44/24",))
        self.assertIsNone(eth0.ssid)
        wlan0 = parsed.interfaces["wlan0"]
        self.assertEqual(wlan0.ssid, "TestLan_5G")
        self.assertEqual(wlan0.addresses, ("192.168.1.45/24",))
        self.assertFalse(parsed.interfaces["usb0"].exists)
        self.assertFalse(parsed.bluetooth.available)
        self.assertIsNone(parsed.bluetooth.powered)
        self.assertIsNone(parsed.bluetooth.adapter)
        self.assertEqual(parsed.scheduled_shutdown_epoch, 1797495218)

    def test_parse_bluetooth_available(self) -> None:
        parsed = parse_status(
            "\n".join(
                [
                    "bt_available=yes",
                    "bt_powered=yes",
                    "bt_adapter=AA:BB:CC:DD:EE:FF",
                    "net_iface=wlan0\t0\tdown\t0\t\t",
                ]
            )
        )
        self.assertTrue(parsed.bluetooth.available)
        self.assertTrue(parsed.bluetooth.powered)
        self.assertEqual(parsed.bluetooth.adapter, "AA:BB:CC:DD:EE:FF")
        self.assertFalse(parsed.interfaces["wlan0"].admin_up)
        self.assertFalse(parsed.interfaces["wlan0"].carrier)
        self.assertEqual(parsed.interfaces["wlan0"].addresses, ())

    def test_parse_status_malformed(self) -> None:
        output = "\n".join(
            [
                "garbage line without separator",
                "disk=/\tbad\tvalues",
                "service=empty\t",
                "temp_mc=not-a-number",
                "",
            ]
        )
        parsed = parse_status(output)
        self.assertEqual(parsed.disks, {})
        self.assertEqual(parsed.services, {"empty": "unknown"})
        self.assertIsNone(parsed.temp_mc)
        self.assertIsNone(parsed.hostname)

    def test_parse_fan_state(self) -> None:
        output = "\n".join(
            [
                "temp_mc=42125",
                "fan_hwmon=/sys/class/hwmon/hwmon3",
                "fan_pwm1=128",
                "fan_pwm1_enable=1",
                "fan_fan1_input=2200",
                "fanctl_state=active",
            ]
        )
        snap = parse_fan_state(output)
        self.assertEqual(snap.temp_c, 42.125)
        self.assertEqual(snap.pwm_raw, 128)
        self.assertEqual(snap.pwm_percent, 50)
        self.assertEqual(snap.pwm_enable, 1)
        self.assertEqual(snap.rpm, 2200)
        self.assertEqual(snap.fanctl_state, "active")


if __name__ == "__main__":
    unittest.main()
