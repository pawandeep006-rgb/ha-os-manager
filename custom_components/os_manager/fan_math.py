"""Pure fan-curve calculations shared by the integration and its tests."""

from __future__ import annotations

from .const import (
    FAN_INTERVAL_MAX,
    FAN_INTERVAL_MIN,
    SPEED_MAX,
    SPEED_MIN,
    TEMP_MAX,
    TEMP_MIN,
)

DEFAULT_STEP = 5


def clamp_percentage(value: float | int) -> int:
    """Return a whole percentage clamped to 0..100."""
    return max(0, min(100, int(round(float(value)))))


def pwm_raw(percentage: int) -> int:
    """Convert a percentage to the 0..255 PWM value used by the kernel."""
    pct = clamp_percentage(percentage)
    return (pct * 255 + 50) // 100


def raw_to_percentage(raw: int) -> int:
    """Convert a 0..255 PWM value back to a percentage."""
    return max(0, min(100, (int(raw) * 100 + 127) // 255))


def curve_percentage(
    temp_c: int,
    temp_low: int,
    temp_high: int,
    speed_low: int,
    speed_high: int,
) -> int:
    """Calculate the target speed for a temperature using the OMV fan curve."""
    if temp_high <= temp_low:
        return clamp_percentage(speed_high if temp_c >= temp_high else speed_low)
    if temp_c <= temp_low:
        return clamp_percentage(speed_low)
    if temp_c >= temp_high:
        return clamp_percentage(speed_high)
    speed = speed_low + (temp_c - temp_low) * (speed_high - speed_low) // (
        temp_high - temp_low
    )
    return clamp_percentage(speed)


def round_to_step(value: int, step: int = DEFAULT_STEP) -> int:
    """Round to the nearest step, matching fanctl's (pct + 2) / 5 * 5."""
    if step <= 1:
        return clamp_percentage(value)
    value = clamp_percentage(value)
    return min(100, ((value + step // 2) // step) * step)


def validate_curve(
    *,
    temp_low: int,
    temp_high: int,
    speed_low: int,
    speed_high: int,
    interval: int,
) -> None:
    """Validate fan-curve parameters, raising ValueError on bad input."""
    values = {
        "temp_low": temp_low,
        "temp_high": temp_high,
        "speed_low": speed_low,
        "speed_high": speed_high,
        "interval": interval,
    }
    for name, value in values.items():
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer")
    if not TEMP_MIN <= temp_low <= TEMP_MAX:
        raise ValueError(f"temp_low must be between {TEMP_MIN} and {TEMP_MAX} C")
    if not TEMP_MIN <= temp_high <= TEMP_MAX:
        raise ValueError(f"temp_high must be between {TEMP_MIN} and {TEMP_MAX} C")
    if temp_high <= temp_low:
        raise ValueError("temp_high must be greater than temp_low")
    if not SPEED_MIN <= speed_low <= SPEED_MAX:
        raise ValueError(f"speed_low must be between {SPEED_MIN} and {SPEED_MAX} %")
    if not SPEED_MIN <= speed_high <= SPEED_MAX:
        raise ValueError(f"speed_high must be between {SPEED_MIN} and {SPEED_MAX} %")
    if not FAN_INTERVAL_MIN <= interval <= FAN_INTERVAL_MAX:
        raise ValueError(
            f"interval must be between {FAN_INTERVAL_MIN} and {FAN_INTERVAL_MAX} s"
        )


def next_auto_percentage(
    temp_c: int | None,
    *,
    temp_low: int,
    temp_high: int,
    speed_low: int,
    speed_high: int,
    last_percentage: int,
    last_temp_c: int | None,
) -> tuple[int, int, int | None]:
    """Return (target, new_last_percentage, new_last_temp_c).

    Mirrors openmediavault-fanctl: raise speed immediately, but only lower it
    after the temperature has fallen by at least 2 C. A missing temperature
    falls back to 100 % for safety. If no previous temperature was recorded,
    lowering is allowed as soon as a valid reading arrives.
    """
    if temp_c is None:
        return 100, 100, last_temp_c

    raw = curve_percentage(temp_c, temp_low, temp_high, speed_low, speed_high)
    pct = round_to_step(raw)

    should_update = (
        last_percentage < 0
        or pct > last_percentage
        or (
            pct < last_percentage
            and (last_temp_c is None or last_temp_c - temp_c >= 2)
        )
    )
    if should_update and pct != last_percentage:
        return pct, pct, temp_c

    target = last_percentage if last_percentage >= 0 else pct
    return target, last_percentage, last_temp_c