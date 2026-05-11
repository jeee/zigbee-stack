from diyhue_native_zigbee.core.color import rgb_to_xy_brightness, saturation_bias


def test_rgb_to_xy_brightness_returns_usable_values() -> None:
    converted = rgb_to_xy_brightness((255, 0, 0))
    assert 0.0 <= converted.x <= 1.0
    assert 0.0 <= converted.y <= 1.0
    assert 1 <= converted.bri <= 254


def test_saturation_bias_boosts_color_difference() -> None:
    red, green, blue = saturation_bias((100, 110, 120), factor=1.5)
    assert blue - red >= 20
