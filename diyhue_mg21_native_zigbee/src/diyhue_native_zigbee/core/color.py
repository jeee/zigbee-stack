"""Color conversion helpers for entertainment and bridge updates."""

from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(slots=True, frozen=True)
class XYBrightness:
    """An xy color coordinate plus Hue-style brightness."""

    x: float
    y: float
    bri: int


def _srgb_channel_to_linear(channel: float) -> float:
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def _linear_channel_to_srgb(channel: float) -> float:
    if channel <= 0.0031308:
        return channel * 12.92
    return 1.055 * (channel ** (1.0 / 2.4)) - 0.055


def apply_gamma(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Convert 8-bit sRGB values to linear-light floats in [0, 1]."""

    red, green, blue = rgb
    return (
        _srgb_channel_to_linear(max(0, min(255, red)) / 255.0),
        _srgb_channel_to_linear(max(0, min(255, green)) / 255.0),
        _srgb_channel_to_linear(max(0, min(255, blue)) / 255.0),
    )


def saturation_bias(rgb: tuple[int, int, int], *, factor: float = 1.18) -> tuple[int, int, int]:
    """Apply a mild saturation boost to reduce white drift.

    The transformation is deliberately conservative. It stretches the distance
    of each channel from the luminance estimate and clamps the result back into
    the 8-bit range.
    """

    red, green, blue = rgb
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue

    def _biased(channel: int) -> int:
        value = luminance + (channel - luminance) * factor
        return max(0, min(255, round(value)))

    return (_biased(red), _biased(green), _biased(blue))


def rgb_to_xy_brightness(rgb: tuple[int, int, int]) -> XYBrightness:
    """Convert 8-bit RGB to Hue-friendly xy plus brightness.

    The conversion uses a Wide RGB D65 matrix similar to the one used in many
    Hue client libraries. Input values are first gamma-expanded and then mapped
    into XYZ space. When the point is very dark, the function falls back to a
    sane warm-white default while keeping brightness near the minimum usable
    range so the caller can still turn the lamp on.
    """

    biased = saturation_bias(rgb)
    red, green, blue = apply_gamma(biased)

    x_val = red * 0.664511 + green * 0.154324 + blue * 0.162028
    y_val = red * 0.283881 + green * 0.668433 + blue * 0.047685
    z_val = red * 0.000088 + green * 0.072310 + blue * 0.986039

    total = x_val + y_val + z_val
    if total <= 1e-6:
        return XYBrightness(x=0.4596, y=0.4105, bri=1)

    x = x_val / total
    y = y_val / total

    max_linear = max(red, green, blue)
    perceptual = _linear_channel_to_srgb(max_linear)
    bri = max(1, min(254, round(perceptual * 254)))
    return XYBrightness(x=max(0.0, min(1.0, x)), y=max(0.0, min(1.0, y)), bri=bri)


def xy_to_uint16_pair(xy: tuple[float, float]) -> tuple[int, int]:
    """Convert normalized xy coordinates to Zigbee uint16 values."""

    x, y = xy
    return (
        max(0, min(65535, round(x * 65535))),
        max(0, min(65535, round(y * 65535))),
    )


def rgb_to_ct_mirek(rgb: tuple[int, int, int]) -> int:
    """Approximate RGB as a correlated color temperature in mirek.

    This fallback is only used for lamps that support color temperature but not
    xy color. The approximation intentionally favors stable, warm-to-cool
    mapping over physical precision.
    """

    red, green, blue = rgb
    brightness = max(red, green, blue)
    if brightness == 0:
        return 370

    # Normalize and compute a blue-vs-red ratio. Higher blue implies cooler.
    norm_red = red / brightness
    norm_blue = blue / brightness
    coolness = max(0.0, min(1.0, (norm_blue - norm_red + 1.0) / 2.0))
    kelvin = 2000 + coolness * 4500
    return max(153, min(500, round(1_000_000 / kelvin)))
