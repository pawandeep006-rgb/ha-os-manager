import unittest

from tests._loader import load

_fm = load("fan_math")
clamp_percentage = _fm.clamp_percentage
curve_percentage = _fm.curve_percentage
next_auto_percentage = _fm.next_auto_percentage
pwm_raw = _fm.pwm_raw
raw_to_percentage = _fm.raw_to_percentage
round_to_step = _fm.round_to_step
validate_curve = _fm.validate_curve


class FanMathTest(unittest.TestCase):
    def test_pwm_conversions(self) -> None:
        self.assertEqual(pwm_raw(0), 0)
        self.assertEqual(pwm_raw(50), 128)
        self.assertEqual(pwm_raw(100), 255)
        self.assertEqual(raw_to_percentage(0), 0)
        self.assertEqual(raw_to_percentage(128), 50)
        self.assertEqual(raw_to_percentage(255), 100)
        self.assertEqual(clamp_percentage(150), 100)
        self.assertEqual(clamp_percentage(-5), 0)

    def test_curve_percentage(self) -> None:
        kwargs = {
            "temp_low": 40,
            "temp_high": 80,
            "speed_low": 30,
            "speed_high": 100,
        }
        self.assertEqual(curve_percentage(30, **kwargs), 30)
        self.assertEqual(curve_percentage(40, **kwargs), 30)
        self.assertEqual(curve_percentage(60, **kwargs), 65)
        self.assertEqual(curve_percentage(80, **kwargs), 100)
        self.assertEqual(curve_percentage(95, **kwargs), 100)

    def test_round_to_step_matches_fanctl(self) -> None:
        self.assertEqual(round_to_step(38), 40)
        self.assertEqual(round_to_step(47), 45)
        self.assertEqual(round_to_step(100), 100)
        self.assertEqual(round_to_step(0), 0)

    def test_auto_curve_hysteresis(self) -> None:
        kwargs = {
            "temp_low": 40,
            "temp_high": 80,
            "speed_low": 30,
            "speed_high": 100,
        }
        target, last_pct, last_temp = next_auto_percentage(
            50, last_percentage=-1, last_temp_c=None, **kwargs
        )
        self.assertEqual((target, last_pct, last_temp), (45, 45, 50))

        target, last_pct, last_temp = next_auto_percentage(
            51, last_percentage=last_pct, last_temp_c=last_temp, **kwargs
        )
        self.assertEqual((target, last_pct, last_temp), (50, 50, 51))

        target, last_pct, last_temp = next_auto_percentage(
            50, last_percentage=last_pct, last_temp_c=last_temp, **kwargs
        )
        self.assertEqual((target, last_pct, last_temp), (50, 50, 51))

        target, last_pct, last_temp = next_auto_percentage(
            48, last_percentage=last_pct, last_temp_c=last_temp, **kwargs
        )
        self.assertEqual((target, last_pct, last_temp), (45, 45, 48))

    def test_missing_temperature_falls_back_to_full_speed(self) -> None:
        target, last_pct, last_temp = next_auto_percentage(
            None,
            temp_low=40,
            temp_high=80,
            speed_low=30,
            speed_high=100,
            last_percentage=45,
            last_temp_c=50,
        )
        self.assertEqual((target, last_pct, last_temp), (100, 100, 50))

        target, last_pct, _ = next_auto_percentage(
            45,
            temp_low=40,
            temp_high=80,
            speed_low=30,
            speed_high=100,
            last_percentage=100,
            last_temp_c=None,
        )
        self.assertEqual((target, last_pct), (40, 40))

    def test_validate_curve(self) -> None:
        validate_curve(
            temp_low=40,
            temp_high=80,
            speed_low=30,
            speed_high=100,
            interval=5,
        )
        bad = [
            {"temp_low": 80, "temp_high": 80},
            {"temp_low": -1},
            {"speed_low": 101},
            {"interval": 0},
            {"interval": 3601},
        ]
        base = {
            "temp_low": 40,
            "temp_high": 80,
            "speed_low": 30,
            "speed_high": 100,
            "interval": 5,
        }
        for override in bad:
            with self.subTest(override=override):
                with self.assertRaises(ValueError):
                    validate_curve(**{**base, **override})


if __name__ == "__main__":
    unittest.main()